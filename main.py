"""Binga Android - tela de configuracao (Kivy). A Binga em si roda no servico (service/main.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kivy.app import App
from kivy.core.window import Window
from kivy.metrics import dp, sp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.slider import Slider
from kivy.uix.spinner import Spinner
from kivy.uix.switch import Switch
from kivy.uix.textinput import TextInput

from binga import llm
from binga.config import Config

try:
    from jnius import autoclass
    from android import mActivity
    ANDROID = True
except Exception:                      # rodando no PC so pra ver a tela
    ANDROID = False

YELLOW = (1, 0.82, 0.25, 1)
BG = (0.12, 0.12, 0.17, 1)
PROVIDER_NAMES = {p[0]: p[1] for p in llm.PROVIDERS}
GENDERS = {"Neutro": "n", "Amigo (masculino)": "m", "Amiga (feminino)": "f"}


def lab(text, size=14, color=(0.87, 0.87, 0.93, 1), bold=False, h=None):
    l = Label(text=text, font_size=sp(size), color=color, bold=bold, halign="left", valign="middle",
              size_hint_y=None)
    l.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
    l.bind(texture_size=lambda w, ts: setattr(w, "height", max(dp(h or 0), ts[1] + dp(6))))
    return l


def btn(text, cb, bg=(0.2, 0.2, 0.29, 1), fg=(1, 1, 1, 1)):
    b = Button(text=text, size_hint_y=None, height=dp(52), background_normal="", background_color=bg,
               color=fg, bold=True, font_size=sp(15))
    b.bind(on_release=lambda *_: cb())
    return b


def row(label, widget):
    r = BoxLayout(size_hint_y=None, height=dp(48))
    r.add_widget(lab(label, h=40))
    r.add_widget(widget)
    return r


class BingaApp(App):
    title = "Binga"

    def build(self):
        Window.clearcolor = BG
        self.cfg = Config()
        c = self.cfg
        self.keys = {p[0]: c.key(p[0]) for p in llm.PROVIDERS}
        self.models = {p[0]: c.model(p[0]) for p in llm.PROVIDERS}
        self.cur = c.get("provider", llm.GEMINI)

        box = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(16), size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))

        box.add_widget(lab("Binga", 30, YELLOW, True, 44))
        box.add_widget(lab("Sua amiga virtual flutuante, zoeira e falante.", 13, (0.6, 0.6, 0.7, 1)))

        box.add_widget(lab("1) Permissões", 16, bold=True))
        self.st_overlay = lab("", 13)
        box.add_widget(self.st_overlay)
        box.add_widget(btn("Permitir sobreposição de tela", self.ask_overlay))
        box.add_widget(btn("Permitir microfone e notificações", self.ask_perms))
        box.add_widget(btn("Não deixar o Android matar a Binga (bateria)", self.ask_battery))

        box.add_widget(lab("2) Inteligência artificial", 16, bold=True))
        self.sp_provider = Spinner(text=PROVIDER_NAMES.get(self.cur, "Gemini"),
                                   values=list(PROVIDER_NAMES.values()), size_hint_y=None, height=dp(46))
        self.sp_provider.bind(text=self.on_provider)
        box.add_widget(self.sp_provider)
        self.hint = lab("", 12, (0.55, 0.55, 0.65, 1))
        box.add_widget(self.hint)
        self.ti_key = TextInput(hint_text="Cole a API key", password=True, multiline=False,
                                size_hint_y=None, height=dp(46))
        box.add_widget(self.ti_key)
        self.ti_model = TextInput(hint_text="Modelo (vazio = padrão)", multiline=False,
                                  size_hint_y=None, height=dp(46))
        box.add_widget(self.ti_model)

        box.add_widget(lab("3) Sobre você", 16, bold=True))
        self.ti_name = TextInput(text=c.get("user_name", ""), hint_text="Seu nome (opcional)",
                                 multiline=False, size_hint_y=None, height=dp(46))
        box.add_widget(self.ti_name)
        inv = {v: k for k, v in GENDERS.items()}
        self.sp_gender = Spinner(text=inv.get(c.get("user_gender", "n"), "Neutro"),
                                 values=list(GENDERS), size_hint_y=None, height=dp(46))
        box.add_widget(self.sp_gender)

        box.add_widget(lab("4) Jeitinho dela", 16, bold=True))
        self.sl_size = Slider(min=80, max=260, value=c.get("pet_height", 130), step=5)
        self.sl_rate = Slider(min=70, max=150, value=c.get("rate_pct", 108), step=1)
        self.sl_pitch = Slider(min=-50, max=50, value=c.get("pitch_hz", 10), step=1)
        self.lb_size, self.lb_rate, self.lb_pitch = lab("", 13), lab("", 13), lab("", 13)
        for lb, sl, fmt in ((self.lb_size, self.sl_size, "Tamanho: %d dp"),
                            (self.lb_rate, self.sl_rate, "Velocidade da voz: %d%%"),
                            (self.lb_pitch, self.sl_pitch, "Tom da voz: %+d")):
            sl.size_hint_y = None
            sl.height = dp(36)
            sl.bind(value=lambda _w, v, lb=lb, fmt=fmt: setattr(lb, "text", fmt % int(v)))
            lb.text = fmt % int(sl.value)
            box.add_widget(lb)
            box.add_widget(sl)
        self.sw_cont = Switch(active=bool(c.get("continuous", False)))
        self.sw_chat = Switch(active=bool(c.get("chatter", False)))
        self.sw_bot = Switch(active=bool(c.get("bottom_only", False)))
        box.add_widget(row("Escuta contínua", self.sw_cont))
        box.add_widget(row("Puxar assunto sozinha", self.sw_chat))
        box.add_widget(row("Passear só embaixo", self.sw_bot))

        self.status = lab("", 14, YELLOW)
        box.add_widget(self.status)
        box.add_widget(btn("ATIVAR BINGA", self.activate, YELLOW, (0.1, 0.1, 0.1, 1)))
        box.add_widget(btn("PARAR BINGA", self.stop_service, (0.23, 0.14, 0.19, 1), (1, 0.54, 0.54, 1)))
        box.add_widget(lab("Dica: segure o dedo na Binga por 0,7 s pra abrir esta tela.", 12,
                           (0.55, 0.55, 0.65, 1)))

        self._load_provider_fields()
        sv = ScrollView(do_scroll_x=False)
        sv.add_widget(box)
        return sv

    def on_start(self):
        self.refresh_overlay_status()

    def on_resume(self):
        self.refresh_overlay_status()

    # ---- provedor
    def _provider_id(self, name):
        for k, v in PROVIDER_NAMES.items():
            if v == name:
                return k
        return llm.GEMINI

    def _store_provider_fields(self):
        self.keys[self.cur] = self.ti_key.text.strip()
        self.models[self.cur] = self.ti_model.text.strip()

    def _load_provider_fields(self):
        self.ti_key.text = self.keys.get(self.cur, "")
        self.ti_model.text = self.models.get(self.cur, "")
        self.ti_model.hint_text = "Modelo (vazio = %s)" % llm.default_model(self.cur)
        site = [p[2] for p in llm.PROVIDERS if p[0] == self.cur][0]
        self.hint.text = "Chave grátis/paga em: " + site

    def on_provider(self, _sp, text):
        self._store_provider_fields()
        self.cur = self._provider_id(text)
        self._load_provider_fields()

    # ---- permissoes
    def has_overlay(self):
        if not ANDROID:
            return True
        return bool(autoclass("android.provider.Settings").canDrawOverlays(mActivity))

    def refresh_overlay_status(self):
        ok = self.has_overlay()
        self.st_overlay.text = ("Sobreposição de tela: liberada ✔" if ok
                                else "Sobreposição de tela: FALTA liberar ✖")

    def ask_overlay(self):
        if not ANDROID or self.has_overlay():
            return self.refresh_overlay_status()
        Intent = autoclass("android.content.Intent")
        Settings = autoclass("android.provider.Settings")
        Uri = autoclass("android.net.Uri")
        it = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + mActivity.getPackageName()))
        mActivity.startActivity(it)

    def ask_perms(self):
        if not ANDROID:
            return
        from android.permissions import request_permissions
        request_permissions(["android.permission.RECORD_AUDIO", "android.permission.POST_NOTIFICATIONS"])

    def ask_battery(self):
        if not ANDROID:
            return
        Intent = autoclass("android.content.Intent")
        Settings = autoclass("android.provider.Settings")
        Uri = autoclass("android.net.Uri")
        try:
            it = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + mActivity.getPackageName()))
            mActivity.startActivity(it)
        except Exception:
            mActivity.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))

    # ---- servico
    def _service_class(self):
        return autoclass(mActivity.getPackageName() + ".ServiceBinga")

    def save(self):
        self._store_provider_fields()
        data = {"provider": self.cur, "user_name": self.ti_name.text.strip(),
                "user_gender": GENDERS.get(self.sp_gender.text, "n"),
                "pet_height": int(self.sl_size.value), "rate_pct": int(self.sl_rate.value),
                "pitch_hz": int(self.sl_pitch.value), "continuous": self.sw_cont.active,
                "chatter": self.sw_chat.active, "bottom_only": self.sw_bot.active}
        for p in self.keys:
            data["key_" + p] = self.keys[p]
            data["model_" + p] = self.models[p]
        self.cfg.set(**data)

    def activate(self):
        self.save()
        if not self.cfg.key(self.cur):
            self.status.text = "Cola a API key primeiro!"
            return
        if not self.has_overlay():
            self.status.text = "Libere a sobreposição de tela (botão acima) e toque em ATIVAR de novo."
            return self.ask_overlay()
        if not ANDROID:
            self.status.text = "Config salva (no PC não inicia o serviço)."
            return
        try:
            svc = self._service_class()
            try:
                svc.stop(mActivity)
            except Exception:
                pass
            try:    # p4a novo: start(ctx, icone, titulo, texto, argumento)
                svc.start(mActivity, "icon", "Binga", "A Binga está ativa", "")
            except Exception:
                svc.start(mActivity, "")
            self.status.text = "Binga ativada! Pode sair do app."
        except Exception as e:
            self.status.text = "Erro ao iniciar: %s" % e

    def stop_service(self):
        if not ANDROID:
            return
        try:
            self._service_class().stop(mActivity)
            self.status.text = "Binga parada."
        except Exception as e:
            self.status.text = "Erro ao parar: %s" % e


if __name__ == "__main__":
    BingaApp().run()
