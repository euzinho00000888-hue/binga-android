"""Fumaca do cerebro do servico com o Android simulado (sem celular): python tests/smoke_service.py"""
import os, sys, threading, time, types
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["ANDROID_PRIVATE"] = __import__("tempfile").mkdtemp()

log = []
fake = types.ModuleType("binga.droid")
fake.density = lambda: 3.0
fake.screen_size = lambda: (1080, 2400)
fake.battery = lambda: (80, False)
fake.toast = lambda m: log.append(("toast", m))
fake.open_app = lambda: log.append(("open_app",))
fake.ctx = lambda: types.SimpleNamespace(stopSelf=lambda: log.append(("stopSelf",)))

class Overlay:
    def __init__(self, paths, cb):
        self.cb, self.pad, self.pet_h, self.pet_w = cb, 42, 390, 191
        self.win_w, self.win_h = 191 + 84, 390 + 84
        self.moves = 0
    def set_height(self, h): self.pet_h = h; self.pet_w = int(h * 274 / 560); self.win_w = self.pet_w + 84; self.win_h = h + 84
    def show_pet(self, x, y): log.append(("show", int(x), int(y)))
    def move(self, x, y): self.moves += 1
    def pose(self, *a): pass
    def bubble(self, t, w=None): log.append(("bubble", t))
    def hide_bubble(self): log.append(("hide",))
    def destroy(self): log.append(("destroy",))

class Tts:
    def __init__(self): self.ready = threading.Event(); self.ready.set(); self.ok = True; self.error = ""
    def speak(self, utt, text, rate, pitch, ev):
        log.append(("speak", text))
        def go(): time.sleep(0.2); ev("playing", utt, None); time.sleep(0.2); ev("done", utt, None)
        threading.Thread(target=go, daemon=True).start()
    def stop(self): pass

class Stt:
    def listen(self, on_result, on_partial=None):
        log.append(("listen",))
        def go():
            time.sleep(0.1); on_partial("que ho")
            time.sleep(0.1); on_result("ok", "que horas são")
        threading.Thread(target=go, daemon=True).start()
    def stop(self): log.append(("stt_stop",))
    def cancel(self): pass

fake.Overlay, fake.Tts, fake.Stt = Overlay, Tts, Stt
import binga
sys.modules["binga.droid"] = fake
binga.droid = fake

import importlib.util
spec = importlib.util.spec_from_file_location("svc", os.path.join(ROOT, "service", "main.py"))
svc = importlib.util.module_from_spec(spec); spec.loader.exec_module(svc)

b = svc.Brain()
t = threading.Thread(target=b.run, daemon=True); t.start()
time.sleep(1.0)
b.cb = None
b.ov.cb["tapped"]()              # toque -> escuta -> "que horas são" -> fala a hora (comando local)
time.sleep(1.5)
b.ov.cb["pressed"](); b.ov.cb["drag"](50, -80); b.ov.cb["released"](True)   # arrasta e solta
time.sleep(3.2)
b.ov.cb["long"]()                # segurar abre o app
time.sleep(0.3)
b.shutdown(); t.join(3)

kinds = [x[0] for x in log]
spoken = [x[1] for x in log if x[0] == "speak"]
print("eventos:", kinds)
assert "show" in kinds and "listen" in kinds, "nao iniciou/escutou"
assert any("São" in s for s in spoken), "nao respondeu a hora: %r" % spoken
assert any("Boa" in s or "Bom" in s for s in spoken), "sem saudacao"
assert "open_app" in kinds and "destroy" in kinds and "stopSelf" in kinds
assert b.ov.moves > 5, "nao andou"
print("FUMACA OK; falas:", spoken)
