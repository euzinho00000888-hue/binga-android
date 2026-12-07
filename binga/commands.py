"""Comandos que ela resolve sozinha, sem gastar IA (hora, data, bateria, timer)."""
from __future__ import annotations

import datetime
import re

from .text_utils import norm

WEEKDAYS = ["domingo", "segunda-feira", "terça-feira", "quarta-feira",
            "quinta-feira", "sexta-feira", "sábado"]
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho",
          "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]

_NUMS = [("vinte e cinco", "25"), ("quarenta e cinco", "45"), ("quinze", "15"), ("vinte", "20"),
         ("trinta", "30"), ("quarenta", "40"), ("cinquenta", "50"), ("sessenta", "60"), ("dez", "10"),
         ("nove", "9"), ("oito", "8"), ("sete", "7"), ("seis", "6"), ("cinco", "5"), ("quatro", "4"),
         ("tres", "3"), ("dois", "2"), ("duas", "2"), ("um", "1"), ("uma", "1")]

_TIMER_TRIGGERS = ("timer", "temporizador", "cronometro", "me avisa", "me avise", "me lembra",
                   "me lembre", "me chama", "me acorda", "daqui a", "alarme")
_TIMER_RE = re.compile(r"(\d+)\s*(horas?|minutos?|min|segundos?|seg)\b")


def num_words(t: str) -> str:
    for w, n in _NUMS:
        t = re.sub(r"\b" + w + r"\b", n, t)
    return t


battery_provider = None   # no Android o servico injeta uma funcao que le o BatteryManager


def battery():
    """(porcentagem, carregando) ou None (sem bateria / sem leitor)."""
    if battery_provider is not None:
        try:
            return battery_provider()
        except Exception:
            return None
    try:
        import psutil
        b = psutil.sensors_battery()
        if b is None:
            return None
        return int(b.percent), bool(b.power_plugged)
    except Exception:
        return None


def local_command(said: str, schedule, now: datetime.datetime | None = None):
    """Retorna a fala da Binga, ou None se nao for um comando local.

    schedule(secs, label): agenda o aviso do timer (quem chama decide como).
    """
    t = norm(said)
    now = now or datetime.datetime.now()

    if ("que horas" in t or "horas sao" in t or "me diz as horas" in t
            or "me fala as horas" in t or "hora certa" in t):
        hh, mm = now.hour, now.minute
        hs = "É meia-noite" if hh == 0 else "É 1 hora" if hh == 1 else "São %d horas" % hh
        ms = " em ponto" if mm == 0 else " e 1 minuto" if mm == 1 else " e %d minutos" % mm
        return hs + ms + "."

    if ("que dia e hoje" in t or "que dia que e hoje" in t or "data de hoje" in t
            or "dia da semana" in t or "qual a data" in t):
        wd = WEEKDAYS[(now.weekday() + 1) % 7]  # python: segunda=0 -> lista comeca no domingo
        return "Hoje é %s, dia %d de %s." % (wd, now.day, MONTHS[now.month - 1])

    if "bateria" in t and any(k in t for k in ("quanto", "quanta", "nivel", "porcentagem",
                                              "como esta", "como ta")):
        b = battery()
        if b is None:
            return "Não consegui olhar a bateria. Ha ha ha, tô sem óculos."
        r = "Sua bateria tá em %d por cento." % b[0]
        if b[1]:
            r += " E tá carregando, que delícia!"
        elif b[0] <= 20:
            r += " Tá baixinha, hein! Vai carregar."
        return r

    return timer_command(t, schedule)


def timer_command(t: str, schedule):
    if not any(k in t for k in _TIMER_TRIGGERS):
        return None
    x = num_words(t.replace("uma hora e meia", "90 minutos").replace("meia hora", "30 minutos"))
    m = _TIMER_RE.search(x)
    if not m:
        return None
    if len(m.group(1)) > 5:
        return "Esse tempo é grande demais pra mim. Tenta de novo!"
    n = int(m.group(1))
    u = m.group(2)
    secs = n * 3600 if u.startswith("h") else n * 60 if u.startswith("m") else n
    if secs < 5 or secs > 6 * 3600:
        return "Só consigo marcar de 5 segundos até 6 horas. Tenta de novo!"
    if u.startswith("h"):
        unit = "hora" if n == 1 else "horas"
    elif u.startswith("m"):
        unit = "minuto" if n == 1 else "minutos"
    else:
        unit = "segundo" if n == 1 else "segundos"
    label = "%d %s" % (n, unit)
    schedule(secs, label)
    return "Fechado! Eu te aviso daqui a %s." % label
