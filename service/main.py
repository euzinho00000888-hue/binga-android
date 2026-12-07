"""Servico da Binga (roda em segundo plano, com notificacao): cerebro + overlay.
Port do BingaService.java / binga/app.py da versao desktop, sem Qt."""
import datetime
import math
import os
import queue
import random
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from binga import commands, droid, llm                       # noqa: E402
from binga.app_paths import asset                            # noqa: E402
from binga.config import Config                              # noqa: E402
from binga.personality import CHATTER_LINES, DROP_LINES, PROMPT_BASE   # noqa: E402
from binga.text_utils import clean, for_speech               # noqa: E402

ST_IDLE, ST_LISTENING, ST_THINKING, ST_SPEAKING = 0, 1, 2, 3


class Brain:
    def __init__(self):
        self.cfg = Config()
        self.rnd = random.Random()
        self.q = queue.Queue()
        self.io = ThreadPoolExecutor(max_workers=1)
        self.d = droid.density()
        self.running = True
        self.tick_pending = False

        self.state = ST_IDLE
        self.continuous = bool(self.cfg.get("continuous", False))
        self.history = []
        self.req_gen = self.listen_gen = self.utt_counter = 0
        self.cur_utt = None
        self.tts_loading = False
        self.speak_err_notified = False
        self.battery_alerted = False
        self.last_said = ""

        self.px = self.py = self.tx = self.ty = 0.0
        self.speed = 40.0
        self.facing_right = True
        self.walking = False
        self.dragging = False
        self.drag_start = (0.0, 0.0)
        self.wait_until = self.last_tick = self.last_screen_read = 0.0
        self.next_blink = self.blink_until = 0.0
        self.sw, self.sh = droid.screen_size()

        self._timers = {}
        self._fns = {}
        self.user_timers = []

        commands.battery_provider = droid.battery
        self.tts = droid.Tts()
        self.stt = droid.Stt()
        self.ov = droid.Overlay(
            [asset("binga_idle.png"), asset("binga_talk.png"),
             asset("binga_idle_blink.png"), asset("binga_talk_blink.png")],
            {"pressed": lambda: self.post(self._on_pressed),
             "drag": lambda dx, dy: self.post(lambda: self._on_drag(dx, dy)),
             "released": lambda wd: self.post(lambda: self._on_released(wd)),
             "tapped": lambda: self.post(self.on_pet_tap),
             "long": lambda: self.post(self.open_settings)})

    # ==================================================================
    # utilidades
    # ==================================================================
    def post(self, fn):
        self.q.put(fn)

    def later(self, name, ms, fn):
        self.cancel(name)
        self._fns[name] = fn
        t = threading.Timer(ms / 1000.0, lambda: self.post(lambda: self._fire(name, t)))
        t.daemon = True
        self._timers[name] = t
        t.start()

    def cancel(self, name):
        t = self._timers.pop(name, None)
        if t is not None:
            t.cancel()
        self._fns.pop(name, None)

    def _fire(self, name, timer):
        if self._timers.get(name) is not timer:      # foi cancelado/reagendado
            return
        self._timers.pop(name, None)
        fn = self._fns.pop(name, None)
        if fn:
            fn()

    def user_name(self):
        return str(self.cfg.get("user_name", "") or "").strip()

    def system_prompt(self):
        sb = PROMPT_BASE
        name = self.user_name()
        if name:
            sb += " O usuario se chama " + name + ". Chame pelo nome de vez em quando, sem exagerar."
        g = self.cfg.get("user_gender", "n")
        if g == "m":
            sb += " Trate o usuario no masculino (amigo, parceiro)."
        elif g == "f":
            sb += " Trate o usuario no feminino (amiga, migas)."
        return sb

    def greeting(self):
        hr = datetime.datetime.now().hour
        p = "Boa madrugada" if hr < 5 else "Bom dia" if hr < 12 else "Boa tarde" if hr < 18 else "Boa noite"
        n = self.user_name()
        return p + (", " + n if n else "") + "! Eu sou a Binga, sua nova amiga. Toca em mim pra gente conversar!"

    def open_settings(self):
        droid.open_app()

    # ==================================================================
    # ciclo de vida
    # ==================================================================
    def run(self):
        self.start_pet()
        self.say(self.greeting())
        threading.Thread(target=self._ticker, daemon=True).start()
        while self.running:
            try:
                fn = self.q.get(timeout=1)
            except queue.Empty:
                continue
            try:
                fn()
            except Exception:
                traceback.print_exc()
        self._cleanup()

    def _ticker(self):
        while self.running:
            time.sleep(0.033)
            if not self.tick_pending:
                self.tick_pending = True
                self.post(self._tick_wrap)

    def _tick_wrap(self):
        try:
            self.tick()
        finally:
            self.tick_pending = False

    def shutdown(self):
        self.running = False

    def _cleanup(self):
        for n in list(self._timers):
            self.cancel(n)
        for t in self.user_timers:
            t.cancel()
        self.stt.cancel()
        self.tts.stop()
        self.ov.destroy()
        time.sleep(0.3)
        try:
            droid.ctx().stopSelf()
        except Exception:
            pass

    # ==================================================================
    # fala
    # ==================================================================
    def say(self, text):
        shown = clean(text) or "Hm..."
        self.last_said = shown
        self.state = ST_SPEAKING
        self.show_bubble(shown, 0)
        if not self.speak(text):
            self.state = ST_IDLE
            self.schedule_hide_bubble(min(9000, 2500 + len(shown) * 60))

    def speak(self, text):
        self.tts.ready.wait(0.01)
        if self.tts.ready.is_set() and not self.tts.ok:
            if not self.speak_err_notified:
                self.speak_err_notified = True
                droid.toast("Sem voz: " + (self.tts.error or "indisponível"))
            return False
        speech = (for_speech(text) or "Hm")[:3500]
        self.stop_speaking()
        self.utt_counter += 1
        utt = "binga%d" % self.utt_counter
        self.cur_utt = utt
        self.tts_loading = True
        self.tts.speak(utt, speech, self.cfg.get("rate_pct", 108), self.cfg.get("pitch_hz", 10),
                       lambda k, u, i: self.post(lambda: self._on_speaker_event(k, u, i)))
        return True

    def _on_speaker_event(self, kind, utt, info):
        if utt != self.cur_utt:
            return
        if kind == "playing":
            self.tts_loading = False
        elif kind == "done":
            self.cur_utt = None
            self.tts_loading = False
            self.state = ST_IDLE
            self.schedule_hide_bubble(1800)
            if self.continuous:
                self.later("startListen", 900, self._start_listen_r)
        elif kind == "error":
            self.tts_loading = False
            self.cur_utt = None
            if not self.speak_err_notified:
                self.speak_err_notified = True
                droid.toast("A voz falhou: %s" % (info,))
            self.state = ST_IDLE
            self.schedule_hide_bubble(min(9000, 2500 + len(self.last_said) * 60))
            if self.continuous:
                self.later("startListen", 900, self._start_listen_r)

    def stop_speaking(self):
        self.cur_utt = None
        self.tts_loading = False
        self.tts.stop()

    # ==================================================================
    # microfone
    # ==================================================================
    def _start_listen_r(self):
        if self.state == ST_IDLE:
            self.start_listening()

    def start_listening(self):
        self.stop_speaking()
        self.state = ST_LISTENING
        self.show_bubble("Tô ouvindo... fala aí!", 0)
        self.listen_gen += 1
        gen = self.listen_gen
        self.stt.listen(
            lambda st, tx: self.post(lambda: self._on_listen_result(gen, (st, tx))),
            lambda tx: self.post(lambda: self._on_partial(gen, tx)))

    def _on_partial(self, gen, text):
        if gen == self.listen_gen and self.state == ST_LISTENING:
            self.show_bubble(text, 0)

    def stop_listening_quiet(self):
        if self.state == ST_LISTENING:
            self.listen_gen += 1
            self.stt.cancel()
            self.state = ST_IDLE
            self.hide_bubble_now()

    def _on_listen_result(self, gen, res):
        if gen != self.listen_gen or self.state != ST_LISTENING:
            return
        status, text = res
        if status == "ok" and text:
            self.on_user_said(text)
        else:
            self.handle_listen_error(status, text)

    def handle_listen_error(self, status, detail=""):
        self.state = ST_IDLE
        if status in ("no_match", "timeout"):
            if self.continuous:
                self.hide_bubble_now()
                self.later("startListen", 400, self._start_listen_r)
            else:
                self.show_bubble("Hã? Não ouvi nada. Toca em mim e fala de novo!", 3000)
            return
        if status == "network":
            self.show_bubble("Sem internet pra te ouvir direito. Verifica aí!", 4000)
            return
        if status == "cancelled":
            return
        self.show_bubble("Deu ruim no microfone. Confere a permissão de microfone do app!", 5000)
        print("[binga] erro de microfone:", detail)

    # ==================================================================
    # conversa
    # ==================================================================
    def on_user_said(self, text):
        local = commands.local_command(text, self.schedule_user_timer)
        if local is not None:
            self.remember(text, local)
            self.say(local)
            return
        self.state = ST_THINKING
        self.show_bubble(text + "\n...", 0)
        provider = self.cfg.get("provider", llm.GEMINI)
        key, model = self.cfg.key(provider), self.cfg.model(provider)
        self.history.append(("user", text))
        self._trim_history()
        snapshot = list(self.history)
        self.req_gen += 1
        gen = self.req_gen
        system = self.system_prompt()

        def work():
            r, err = None, None
            try:
                r = llm.chat(provider, key, model, system, snapshot)
            except Exception as e:
                err = e
            self.post(lambda: self._chat_done(gen, r, err))
        self.io.submit(work)

    def _chat_done(self, gen, reply, error):
        if gen != self.req_gen:
            return
        if error is not None:
            if self.history:
                self.history.pop()
            self.say(llm.friendly(error))
            return
        if not reply or not reply.strip():
            if self.history:
                self.history.pop()
            self.say("Hã? Esqueci o que ia falar. Ha ha ha. Pergunta de novo!")
            return
        self.history.append(("assistant", reply))
        self.say(reply)

    def _trim_history(self):
        while len(self.history) > 12:
            self.history.pop(0)
        while self.history and self.history[0][0] != "user":
            self.history.pop(0)

    def remember(self, user, reply):
        self.history.append(("user", user))
        self.history.append(("assistant", reply))
        self._trim_history()

    # ==================================================================
    # extras: timer, bateria, reacoes, assunto sozinha
    # ==================================================================
    def schedule_user_timer(self, secs, label):
        def fire():
            nm = self.user_name()
            self.post(lambda: self.alert((nm + ", " if nm else "") + "deu o tempo! Já passaram " + label + "."))
        t = threading.Timer(secs, fire)
        t.daemon = True
        t.start()
        self.user_timers.append(t)

    def alert(self, msg):
        if self.state == ST_THINKING:
            self.later("alertRetry", 4000, lambda: self.alert(msg))
            return
        if self.state == ST_LISTENING:
            self.stop_listening_quiet()
        self.say(msg)

    def _check_battery(self):
        self.later("battery", 60000, self._check_battery)
        b = commands.battery()
        if b is None:
            return
        pct, plugged = b
        if plugged or pct > 25:
            self.battery_alerted = False
        elif pct <= 20 and not self.battery_alerted:
            self.battery_alerted = True
            self.alert("A sua bateria tá fraquinha! Vai carregar, senão eu desmaio. Ha ha ha.")

    def on_dropped(self):
        if self.state != ST_IDLE or self.rnd.randrange(100) >= 40:
            return
        self.say(self.rnd.choice(DROP_LINES))

    def schedule_chatter(self, ms):
        self.later("chatter", ms, self.try_chatter)

    def try_chatter(self):
        self.cfg.load()                              # pega mudancas feitas no app
        if not self.cfg.get("chatter", False):
            return self.schedule_chatter(3 * 60000)
        if self.state != ST_IDLE:
            return self.schedule_chatter(60000)
        self.schedule_chatter((4 + self.rnd.randrange(7)) * 60000)
        line = self.rnd.choice(CHATTER_LINES)
        nm = self.user_name()
        if nm and self.rnd.randrange(100) < 30:
            line = "Ei, " + nm + "! " + line
        self.say(line)

    # ==================================================================
    # a Binga flutuando
    # ==================================================================
    @property
    def pad(self):
        return self.ov.pad

    def start_pet(self):
        self.ov.set_height(int(self.cfg.get("pet_height", 130) * self.d))
        self.read_screen()
        self.px = 16 * self.d
        self.py = self.sh - self.ov.win_h - 140 * self.d
        self.ov.show_pet(self.px, self.py)
        self.pick_target()
        now = time.monotonic()
        self.wait_until = now + 2.5
        self.last_tick = now
        self.next_blink = now + 1.5
        self.schedule_chatter((3 + self.rnd.randrange(5)) * 60000)
        self.later("battery", 15000, self._check_battery)

    def read_screen(self):
        self.sw, self.sh = droid.screen_size()

    def _bottom_margin(self):
        return 48 * self.d        # deixa a barra de gestos/navegacao livre

    def clamp_pet(self):
        max_x = max(0, self.sw - self.ov.win_w)
        max_y = max(0, self.sh - self.ov.win_h - self._bottom_margin() * 0.5)
        self.px = max(0, min(max_x, self.px))
        self.py = max(0, min(max_y, self.py))

    def _on_pressed(self):
        self.drag_start = (self.px, self.py)

    def _on_drag(self, dx, dy):
        self.dragging = True
        self.px = self.drag_start[0] + dx
        self.py = self.drag_start[1] + dy
        self.clamp_pet()
        self.ov.move(self.px, self.py)

    def _on_released(self, was_drag):
        if was_drag:
            self.dragging = False
            self.read_screen()
            self.wait_until = time.monotonic() + 1.5
            self.pick_target()
            self.on_dropped()

    def on_pet_tap(self):
        if self.state == ST_THINKING:
            return
        self.cancel("startListen")
        if self.state == ST_LISTENING:
            self.stt.stop()            # "terminei de falar"
            return
        self.start_listening()

    def pick_target(self):
        win_w, win_h = self.ov.win_w, self.ov.win_h
        max_x = max(1, self.sw - win_w)
        min_y = self.sh * 0.2
        max_y = max(min_y + 1, self.sh - win_h - self._bottom_margin())
        self.tx = self.rnd.random() * max_x
        if self.cfg.get("bottom_only", False):
            self.ty = max_y
        else:
            self.ty = self.py + (self.rnd.random() - 0.5) * 1.4 * self.ov.pet_h
            self.ty = max(min_y, min(max_y, self.ty))
        self.speed = (30 + self.rnd.randrange(40)) * self.d

    def tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self.last_tick)
        self.last_tick = now
        if now - self.last_screen_read > 1.5:
            self.last_screen_read = now
            self.read_screen()
            self.clamp_pet()
            self.ov.move(self.px, self.py)

        moved = False
        self.walking = False
        if self.state == ST_IDLE and not self.dragging and now >= self.wait_until:
            dx, dy = self.tx - self.px, self.ty - self.py
            dist = math.hypot(dx, dy)
            step = self.speed * dt
            if dist <= step or dist < 1.0:
                self.px, self.py = self.tx, self.ty
                self.wait_until = now + 1.2 + self.rnd.random() * 3.5
                self.pick_target()
            else:
                self.px += dx / dist * step
                self.py += dy / dist * step
                self.walking = True
                if abs(dx) > 3 * self.d:
                    self.facing_right = dx > 0
            self.clamp_pet()
            moved = True
        if moved:
            self.ov.move(self.px, self.py)

        ms = now * 1000.0
        rot = 0.0
        if self.state == ST_SPEAKING:
            bob = math.sin(ms / 90.0) * 2.5
        elif self.walking:
            bob = math.sin(ms / 120.0) * 3
            rot = math.sin(ms / 240.0) * 5.0
        else:
            bob = math.sin(ms / 600.0) * 1.5
        if now >= self.next_blink:
            self.blink_until = now + 0.15
            self.next_blink = now + 2.2 + self.rnd.random() * 3.5
        blink = now < self.blink_until
        mouth = self.state == ST_SPEAKING and not self.tts_loading and (int(ms / 140) % 2 == 0)
        self.ov.pose((1 if mouth else 0) + (2 if blink else 0), bob, rot, self.facing_right)

    # ==================================================================
    # balao
    # ==================================================================
    def schedule_hide_bubble(self, ms):
        self.later("hideBubble", ms, self.hide_bubble_now)

    def show_bubble(self, text, hide_after_ms):
        self.cancel("hideBubble")
        self.ov.bubble(text, min(280 * self.d, self.sw - 24 * self.d))
        if hide_after_ms > 0:
            self.later("hideBubble", hide_after_ms, self.hide_bubble_now)

    def hide_bubble_now(self):
        self.cancel("hideBubble")
        self.ov.hide_bubble()


if __name__ == "__main__":
    try:
        Brain().run()
    except Exception:
        traceback.print_exc()
