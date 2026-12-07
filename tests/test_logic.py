"""Testes da logica pura (sem Qt, sem internet): python tests/test_logic.py"""
import sys, datetime, tempfile, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from binga import commands, text_utils, llm
from binga.config import Config

fails = 0
def check(name, got, want):
    global fails
    ok = got == want
    if not ok: fails += 1
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"\n   got : {got!r}\n   want: {want!r}"))

sched = []
sc = lambda s, l: sched.append((s, l))
now = datetime.datetime(2026, 12, 6, 14, 1)   # domingo
check("hora", commands.local_command("Que horas são?", sc, now), "São 14 horas e 1 minuto.")
check("hora ponto", commands.local_command("me diz as horas", sc, now.replace(minute=0)), "São 14 horas em ponto.")
check("meia-noite", commands.local_command("que horas sao", sc, now.replace(hour=0, minute=0)), "É meia-noite em ponto.")
check("data domingo", commands.local_command("que dia é hoje", sc, now), "Hoje é domingo, dia 6 de dezembro.")
check("data segunda", commands.local_command("qual a data", sc, now + datetime.timedelta(days=1)), "Hoje é segunda-feira, dia 7 de dezembro.")
check("data sabado", commands.local_command("qual a data", sc, now - datetime.timedelta(days=1)), "Hoje é sábado, dia 5 de dezembro.")
r = commands.local_command("quanto tá a bateria", sc, now)
check("bateria (sem bateria/psutil)", isinstance(r, str) and r != "", True)
check("timer 5 min", commands.local_command("me avisa em 5 minutos", sc, now), "Fechado! Eu te aviso daqui a 5 minutos.")
check("timer agendado", sched[-1], (300, "5 minutos"))
check("timer extenso", commands.local_command("timer de dez segundos", sc, now), "Fechado! Eu te aviso daqui a 10 segundos.")
check("timer meia hora", commands.local_command("me lembra daqui a meia hora", sc, now), "Fechado! Eu te aviso daqui a 30 minutos.")
check("timer 1h30", sched[-1], (1800, "30 minutos"))
commands.local_command("me avisa daqui a uma hora e meia", sc, now)
check("timer 1h e meia", sched[-1], (5400, "90 minutos"))
check("timer 1 hora", commands.local_command("me avisa em 1 hora", sc, now), "Fechado! Eu te aviso daqui a 1 hora.")
check("timer muito curto", commands.local_command("timer de 2 segundos", sc, now), "Só consigo marcar de 5 segundos até 6 horas. Tenta de novo!")
check("timer muito longo", commands.local_command("timer de 7 horas", sc, now), "Só consigo marcar de 5 segundos até 6 horas. Tenta de novo!")
check("timer enorme", commands.local_command("timer de 9999999 minutos", sc, now), "Esse tempo é grande demais pra mim. Tenta de novo!")
check("sem numero", commands.local_command("me avisa depois", sc, now), None)
check("papo normal", commands.local_command("conta uma piada", sc, now), None)

check("clean md/url", text_utils.clean("**Oi** veja https://x.com/a _tchau_ #1"), "Oi veja tchau 1")
check("for_speech emoji", text_utils.for_speech("Oi 😀 tudo ❤️ bem ✨?"), "Oi tudo bem ?")
check("norm", text_utils.norm("Que HORAS são?"), "que horas sao?")

# ---- LLM com requests simulado
import requests
calls = []
class R:
    def __init__(s, code, js, text=""): s.status_code, s._js, s.text = code, js, text or json.dumps(js)
    def json(s): return s._js
def fake_post(url, json=None, headers=None, timeout=None):
    calls.append((url, json, headers))
    if "generativelanguage" in url:
        if headers.get("x-goog-api-key") == "ruim":
            return R(400, {"error": {"message": "API key not valid"}})
        return R(200, {"candidates": [{"content": {"parts": [{"text": "pensando", "thought": True}, {"text": " Oi, amiga! "}]}}]})
    if "openrouter" in url:
        return R(200, {"choices": [{"message": {"content": "resposta OR"}}]})
    return R(429, {"error": {"message": "rate"}})
requests.post = fake_post
hist = [("user", "oi"), ("assistant", "e aí"), ("user", "tudo bem?")]
check("gemini texto", llm.chat("gemini", " k ", "", "SYS", hist), "Oi, amiga!")
u, body, h = calls[-1]
check("gemini url", u, "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent")
check("gemini roles", [c["role"] for c in body["contents"]], ["user", "model", "user"])
check("gemini key hdr", h["x-goog-api-key"], "k")
check("gemini system", body["system_instruction"]["parts"][0]["text"], "SYS")
check("openrouter", llm.chat("openrouter", "k", "", "SYS", hist), "resposta OR")
u, body, h = calls[-1]
check("openrouter modelo padrao", body["model"], "openai/gpt-4o-mini")
check("openrouter msgs", [m["role"] for m in body["messages"]], ["system", "user", "assistant", "user"])
try: llm.chat("gemini", "ruim", "models/gemini-x", "S", hist); check("erro 400", "sem erro", "LlmError")
except llm.LlmError as e:
    check("erro 400 code", e.code, 400); check("friendly chave", "chave de API" in llm.friendly(e), True)
try: llm.chat("openai", "k", "", "S", hist)
except llm.LlmError as e: check("friendly 429", "cota" in llm.friendly(e), True)
check("friendly rede", llm.friendly(requests.ConnectionError()), "Tô sem internet. Verifica a conexão aí.")

# ---- config
d = tempfile.mkdtemp(); p = os.path.join(d, "sub", "c.json")
c = Config(p); check("cfg default", c.get("pitch_hz"), 10)
c.set(provider="openai", key_openai="  sk-1 "); c2 = Config(p)
check("cfg persiste", (c2.get("provider"), c2.key("openai"), c2.model("openai")), ("openai", "sk-1", ""))
open(p, "w").write("{lixo"); check("cfg corrompido", Config(p).get("provider"), "gemini")

# ---- extras do port Android
commands.battery_provider = lambda: (15, False)
check("bateria injetada", commands.local_command("quanto tá a bateria", sc, now),
      "Sua bateria tá em 15 por cento. Tá baixinha, hein! Vai carregar.")
commands.battery_provider = None
os.environ["ANDROID_PRIVATE"] = "/data/x"
from binga import config as _cfgmod
check("config dir android", str(_cfgmod.config_dir()).replace("\\", "/"), "/data/x/Binga")
del os.environ["ANDROID_PRIVATE"]
print("\n%d falha(s)" % fails)
sys.exit(1 if fails else 0)
