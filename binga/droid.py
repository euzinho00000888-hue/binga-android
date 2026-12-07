"""Ponte Python <-> Android (pyjnius): overlay, voz (TTS), microfone (STT), bateria.

So funciona dentro do servico no celular. Toda mexida em View roda na thread principal
do Android (via ui()); o resto do codigo pode chamar daqui de qualquer thread.
"""
from __future__ import annotations

import threading
import time
import traceback

from jnius import PythonJavaClass, autoclass, java_method

PythonService = autoclass("org.kivy.android.PythonService")
Handler = autoclass("android.os.Handler")
Looper = autoclass("android.os.Looper")
BuildVersion = autoclass("android.os.Build$VERSION")
Context = autoclass("android.content.Context")
Intent = autoclass("android.content.Intent")
IntentFilter = autoclass("android.content.IntentFilter")
Locale = autoclass("java.util.Locale")
Resources = autoclass("android.content.res.Resources")
Toast = autoclass("android.widget.Toast")

SPRITE_RATIO = 274.0 / 560.0   # largura / altura dos sprites
_handler = Handler(Looper.getMainLooper())
_keep = set()                   # evita o GC apagar um Runnable antes de ele rodar


def ctx():
    return PythonService.mService


# ----------------------------------------------------------------------
# thread principal
# ----------------------------------------------------------------------
class _Run(PythonJavaClass):
    __javainterfaces__ = ["java/lang/Runnable"]
    __javacontext__ = "app"

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    @java_method("()V")
    def run(self):
        try:
            self.fn()
        except Exception:
            traceback.print_exc()
        finally:
            _keep.discard(self)


def ui(fn):
    r = _Run(fn)
    _keep.add(r)
    _handler.post(r)


def toast(msg):
    ui(lambda: Toast.makeText(ctx(), str(msg), 1).show())


def density() -> float:
    return float(Resources.getSystem().getDisplayMetrics().density)


def screen_size():
    dm = Resources.getSystem().getDisplayMetrics()
    return int(dm.widthPixels), int(dm.heightPixels)


def open_app():
    """Abre a tela de configuracao (o app Kivy)."""
    c = ctx()
    it = c.getPackageManager().getLaunchIntentForPackage(c.getPackageName())
    if it is not None:
        it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP)
        c.startActivity(it)


def battery():
    """(porcentagem, carregando) ou None."""
    i = ctx().registerReceiver(None, IntentFilter("android.intent.action.BATTERY_CHANGED"))
    if i is None:
        return None
    level = i.getIntExtra("level", -1)
    scale = i.getIntExtra("scale", 100)
    if level < 0 or scale <= 0:
        return None
    return int(level * 100 / scale), i.getIntExtra("plugged", 0) != 0


# ----------------------------------------------------------------------
# overlay (a Binga flutuando por cima dos outros apps + balao)
# ----------------------------------------------------------------------
class _Touch(PythonJavaClass):
    __javainterfaces__ = ["android/view/View$OnTouchListener"]
    __javacontext__ = "app"

    def __init__(self, cb, slop):
        super().__init__()
        self.cb, self.slop = cb, slop
        self.down = None
        self.dragging = False
        self.long = False
        self.timer = None

    def _on_long(self):
        self.long = True
        self.cb["long"]()

    @java_method("(Landroid/view/View;Landroid/view/MotionEvent;)Z")
    def onTouch(self, v, e):
        a = e.getActionMasked()
        x, y = e.getRawX(), e.getRawY()
        if a == 0:                                   # DOWN
            self.down, self.dragging, self.long = (x, y), False, False
            self.cb["pressed"]()
            self.timer = threading.Timer(0.7, self._on_long)
            self.timer.daemon = True
            self.timer.start()
        elif a == 2 and self.down:                   # MOVE
            dx, dy = x - self.down[0], y - self.down[1]
            if not self.dragging and (abs(dx) > self.slop or abs(dy) > self.slop):
                self.dragging = True
                if self.timer:
                    self.timer.cancel()
            if self.dragging:
                self.cb["drag"](dx, dy)
        elif a in (1, 3) and self.down:              # UP / CANCEL
            if self.timer:
                self.timer.cancel()
            was_drag, was_long = self.dragging, self.long
            self.down, self.dragging = None, False
            self.cb["released"](was_drag)
            if a == 1 and not was_drag and not was_long:
                self.cb["tapped"]()
        return True


class Overlay:
    PAD_DP = 14

    def __init__(self, sprite_paths, cb):
        self.d = density()
        self.cb = cb
        self.pad = int(self.PAD_DP * self.d)
        self.wm = ctx().getSystemService(Context.WINDOW_SERVICE)
        BitmapFactory = autoclass("android.graphics.BitmapFactory")
        self.src = [BitmapFactory.decodeFile(p) for p in sprite_paths]
        self.frames = []
        self.pet_h = self.pet_w = 0
        self.frame = 0
        self.px = self.py = 0
        self.pet = self.bub = None
        self.pet_lp = self.bub_lp = None
        self.pet_on = self.bub_on = False
        self._touch = _Touch(cb, 8 * self.d)
        self.bub_maxw = int(280 * self.d)
        self.set_height(int(130 * self.d))

    # ---- tamanho
    @property
    def win_w(self):
        return self.pet_w + 2 * self.pad

    @property
    def win_h(self):
        return self.pet_h + 2 * self.pad

    def set_height(self, h_px):
        Bitmap = autoclass("android.graphics.Bitmap")
        self.pet_h = int(max(80 * self.d, h_px))
        self.pet_w = int(round(self.pet_h * SPRITE_RATIO))
        self.frames = [Bitmap.createScaledBitmap(s, self.pet_w, self.pet_h, True) for s in self.src]

        def apply():
            if self.pet is not None:
                self.pet.setImageBitmap(self.frames[self.frame])
                self.pet_lp.width, self.pet_lp.height = self.win_w, self.win_h
                self.wm.updateViewLayout(self.pet, self.pet_lp)
        ui(apply)

    # ---- janelas
    def _params(self, w, h, touchable):
        LP = autoclass("android.view.WindowManager$LayoutParams")
        PixelFormat = autoclass("android.graphics.PixelFormat")
        typ = LP.TYPE_APPLICATION_OVERLAY if BuildVersion.SDK_INT >= 26 else LP.TYPE_PHONE
        flags = LP.FLAG_NOT_FOCUSABLE | LP.FLAG_LAYOUT_NO_LIMITS | LP.FLAG_LAYOUT_IN_SCREEN
        flags |= LP.FLAG_NOT_TOUCH_MODAL if touchable else LP.FLAG_NOT_TOUCHABLE
        lp = LP(w, h, typ, flags, PixelFormat.TRANSLUCENT)
        lp.gravity = 51   # TOP | LEFT
        return lp

    def _build_pet(self):
        ImageView = autoclass("android.widget.ImageView")
        ScaleType = autoclass("android.widget.ImageView$ScaleType")
        iv = ImageView(ctx())
        iv.setScaleType(ScaleType.CENTER)
        iv.setImageBitmap(self.frames[self.frame])
        iv.setOnTouchListener(self._touch)
        self.pet = iv
        self.pet_lp = self._params(self.win_w, self.win_h, True)

    def _build_bubble(self):
        TextView = autoclass("android.widget.TextView")
        Color = autoclass("android.graphics.Color")
        Gradient = autoclass("android.graphics.drawable.GradientDrawable")
        Trunc = autoclass("android.text.TextUtils$TruncateAt")
        tv = TextView(ctx())
        bg = Gradient()
        bg.setColor(Color.WHITE)
        bg.setStroke(int(2.5 * self.d), Color.parseColor("#111111"))
        bg.setCornerRadius(18.0 * self.d)
        tv.setBackground(bg)
        tv.setTextColor(Color.parseColor("#111111"))
        tv.setTextSize(15.0)
        tv.setMaxLines(7)
        tv.setEllipsize(Trunc.END)
        px, py = int(14 * self.d), int(10 * self.d)
        tv.setPadding(px, py, px, py)
        self.bub = tv
        self.bub_lp = self._params(-2, -2, False)   # WRAP_CONTENT

    def show_pet(self, x, y):
        self.px, self.py = int(x), int(y)

        def go():
            if self.pet is None:
                self._build_pet()
            self.pet_lp.x, self.pet_lp.y = self.px, self.py
            if not self.pet_on:
                self.wm.addView(self.pet, self.pet_lp)
                self.pet_on = True
            else:
                self.wm.updateViewLayout(self.pet, self.pet_lp)
        ui(go)

    def move(self, x, y):
        self.px, self.py = int(x), int(y)

        def go():
            if self.pet_on:
                self.pet_lp.x, self.pet_lp.y = self.px, self.py
                self.wm.updateViewLayout(self.pet, self.pet_lp)
                self._place_bubble()
        ui(go)

    def pose(self, frame, bob, rot, facing_right):
        self.frame = frame

        def go():
            if self.pet_on:
                self.pet.setImageBitmap(self.frames[frame])
                self.pet.setTranslationY(float(bob * self.d))
                self.pet.setRotation(float(rot))
                self.pet.setScaleX(1.0 if facing_right else -1.0)
        ui(go)

    def bubble(self, text, max_w=None):
        if max_w:
            self.bub_maxw = int(max_w)

        def go():
            View = autoclass("android.view.View")
            MS = autoclass("android.view.View$MeasureSpec")
            if self.bub is None:
                self._build_bubble()
            self.bub.setMaxWidth(self.bub_maxw)
            self.bub.setText(text)
            self.bub.measure(MS.makeMeasureSpec(self.bub_maxw, MS.AT_MOST),
                             MS.makeMeasureSpec(0, MS.UNSPECIFIED))
            if not self.bub_on:
                self.bub_lp.x, self.bub_lp.y = 0, -10000
                self.wm.addView(self.bub, self.bub_lp)
                self.bub_on = True
            self._place_bubble()
        ui(go)

    def _place_bubble(self):               # so na thread principal
        if not self.bub_on:
            return
        sw, sh = screen_size()
        w, h = self.bub.getMeasuredWidth(), self.bub.getMeasuredHeight()
        x = int(self.px + self.pad + self.pet_w / 2.0 - w / 2.0)
        x = max(int(8 * self.d), min(sw - w - int(8 * self.d), x))
        y = int(self.py + self.pad) - h - int(2 * self.d)
        if y < int(24 * self.d):           # sem espaco em cima: vai embaixo
            y = int(self.py + self.pet_h + 2 * self.pad)
        self.bub_lp.x, self.bub_lp.y = x, y
        self.wm.updateViewLayout(self.bub, self.bub_lp)

    def hide_bubble(self):
        def go():
            if self.bub_on:
                self.wm.removeView(self.bub)
                self.bub_on = False
        ui(go)

    def destroy(self):
        def go():
            for v, on in ((self.bub, self.bub_on), (self.pet, self.pet_on)):
                if on and v is not None:
                    try:
                        self.wm.removeView(v)
                    except Exception:
                        pass
            self.bub_on = self.pet_on = False
        ui(go)


# ----------------------------------------------------------------------
# voz: TextToSpeech do Android (pt-BR)
# ----------------------------------------------------------------------
class Tts(PythonJavaClass):
    __javainterfaces__ = ["android/speech/tts/TextToSpeech$OnInitListener"]
    __javacontext__ = "app"

    def __init__(self):
        super().__init__()
        self.tts = None
        self.ready = threading.Event()
        self.ok = False
        self.error = ""
        self.cur = None
        ui(self._create)

    def _create(self):
        TextToSpeech = autoclass("android.speech.tts.TextToSpeech")
        self.tts = TextToSpeech(ctx(), self)

    @java_method("(I)V")
    def onInit(self, status):
        try:
            if status != 0:
                self.error = "o Android não conseguiu iniciar a voz"
            else:
                r = self.tts.setLanguage(Locale("pt", "BR"))
                if r < 0:
                    self.error = "falta a voz em português do Brasil (Ajustes > Conversão de texto em voz)"
                else:
                    self.ok = True
        finally:
            self.ready.set()

    def speak(self, utt, text, rate_pct, pitch_hz, on_event):
        self.cur = utt
        threading.Thread(target=self._run, args=(utt, text, rate_pct, pitch_hz, on_event),
                         daemon=True).start()

    def stop(self):
        self.cur = None
        try:
            if self.tts is not None:
                self.tts.stop()
        except Exception:
            pass

    def _run(self, utt, text, rate_pct, pitch_hz, on_event):
        try:
            self.ready.wait(6)
            if not self.ok:
                raise RuntimeError(self.error or "voz indisponível")
            if utt != self.cur:
                return
            self.tts.setSpeechRate(max(0.5, min(2.0, float(rate_pct) / 100.0)))
            self.tts.setPitch(max(0.5, min(2.0, 1.0 + float(pitch_hz) / 100.0)))
            if self.tts.speak(text, 0, None, utt) != 0:
                raise RuntimeError("falha ao falar")
            t0 = time.monotonic()
            while utt == self.cur and not self.tts.isSpeaking():
                if time.monotonic() - t0 > 8:
                    raise RuntimeError("a voz não começou")
                time.sleep(0.05)
            if utt != self.cur:
                return
            on_event("playing", utt, None)
            while utt == self.cur and self.tts.isSpeaking():
                time.sleep(0.05)
            if utt == self.cur:
                on_event("done", utt, None)
        except Exception as e:
            if utt == self.cur:
                on_event("error", utt, e)


# ----------------------------------------------------------------------
# microfone: SpeechRecognizer do Android (pt-BR, com texto parcial)
# ----------------------------------------------------------------------
class Stt(PythonJavaClass):
    __javainterfaces__ = ["android/speech/RecognitionListener"]
    __javacontext__ = "app"

    def __init__(self):
        super().__init__()
        self.rec = None
        self.on_result = None     # (status, texto)
        self.on_partial = None    # texto parcial
        self.active = False

    # ---- API
    def listen(self, on_result, on_partial=None):
        self.on_result, self.on_partial, self.active = on_result, on_partial, True
        ui(self._start)

    def stop(self):                # "terminei de falar"
        ui(lambda: self.rec is not None and self.rec.stopListening())

    def cancel(self):
        self.active = False

        def go():
            if self.rec is not None:
                try:
                    self.rec.cancel()
                except Exception:
                    pass
        ui(go)

    def _finish(self, status, text=""):
        if not self.active:
            return
        self.active = False
        cb = self.on_result
        if cb:
            cb(status, text)

    def _start(self):
        try:
            SR = autoclass("android.speech.SpeechRecognizer")
            RI = autoclass("android.speech.RecognizerIntent")
            if self.rec is None:
                if not SR.isRecognitionAvailable(ctx()):
                    return self._finish("mic_error", "sem reconhecedor de voz no aparelho (instale o app Google)")
                self.rec = SR.createSpeechRecognizer(ctx())
                self.rec.setRecognitionListener(self)
            it = Intent(RI.ACTION_RECOGNIZE_SPEECH)
            it.putExtra(RI.EXTRA_LANGUAGE_MODEL, RI.LANGUAGE_MODEL_FREE_FORM)
            it.putExtra(RI.EXTRA_LANGUAGE, "pt-BR")
            it.putExtra(RI.EXTRA_PARTIAL_RESULTS, True)
            it.putExtra(RI.EXTRA_CALLING_PACKAGE, ctx().getPackageName())
            self.rec.startListening(it)
        except Exception as e:
            traceback.print_exc()
            self._finish("mic_error", str(e))

    @staticmethod
    def _first(bundle, key):
        if bundle is None:
            return ""
        lst = bundle.getStringArrayList(key)
        if lst is None or lst.size() == 0:
            return ""
        return str(lst.get(0)).strip()

    # ---- RecognitionListener
    @java_method("(Landroid/os/Bundle;)V")
    def onReadyForSpeech(self, b):
        pass

    @java_method("()V")
    def onBeginningOfSpeech(self):
        pass

    @java_method("(F)V")
    def onRmsChanged(self, v):
        pass

    @java_method("([B)V")
    def onBufferReceived(self, b):
        pass

    @java_method("()V")
    def onEndOfSpeech(self):
        pass

    @java_method("(I)V")
    def onError(self, code):
        # 1 net timeout, 2 rede, 3 audio, 4 servidor, 5 cliente(cancelado), 6 sem fala,
        # 7 sem resultado, 8 ocupado, 9 sem permissao
        status = {1: "network", 2: "network", 4: "network", 5: "cancelled", 6: "timeout",
                  7: "no_match"}.get(int(code), "mic_error")
        self._finish(status, "erro %d" % int(code))

    @java_method("(Landroid/os/Bundle;)V")
    def onResults(self, b):
        text = self._first(b, "results_recognition")
        self._finish("ok" if text else "no_match", text)

    @java_method("(Landroid/os/Bundle;)V")
    def onPartialResults(self, b):
        text = self._first(b, "results_recognition")
        if text and self.active and self.on_partial:
            self.on_partial(text)

    @java_method("(ILandroid/os/Bundle;)V")
    def onEvent(self, t, b):
        pass
