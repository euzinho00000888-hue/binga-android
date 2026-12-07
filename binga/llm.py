"""Cliente minimo pra Gemini, OpenRouter e OpenAI (so chat; a voz e o edge-tts)."""
from __future__ import annotations

from urllib.parse import quote

import requests

GEMINI = "gemini"
OPENROUTER = "openrouter"
OPENAI = "openai"

PROVIDERS = [
    (GEMINI, "Gemini", "aistudio.google.com/apikey"),
    (OPENROUTER, "OpenRouter", "openrouter.ai/keys"),
    (OPENAI, "OpenAI", "platform.openai.com/api-keys"),
]


class LlmError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code


def default_model(provider: str) -> str:
    if provider == GEMINI:
        return "gemini-2.5-flash"
    if provider == OPENROUTER:
        return "openai/gpt-4o-mini"
    return "gpt-4o-mini"


def chat(provider: str, key: str, model: str, system: str, history) -> str:
    """history: lista de (\"user\"|\"assistant\", texto). Retorna o texto da resposta."""
    model = (model or "").strip() or default_model(provider)
    key = (key or "").strip()
    if provider == GEMINI:
        return _gemini(key, model, system, history)
    return _openai_style(provider, key, model, system, history)


def _gemini(key, model, system, history) -> str:
    if model.startswith("models/"):
        model = model[7:]
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [
            {"role": "model" if role == "assistant" else "user", "parts": [{"text": text}]}
            for role, text in history
        ],
        "generationConfig": {"temperature": 1.0},
    }
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           + quote(model, safe="") + ":generateContent")
    r = _post(url, body, {"x-goog-api-key": key})
    cands = r.get("candidates") or []
    if not cands:
        return ""
    parts = ((cands[0].get("content") or {}).get("parts")) or []
    out = []
    for p in parts:
        if p.get("thought"):
            continue
        out.append(p.get("text", ""))
    return "".join(out).strip()


def _openai_style(provider, key, model, system, history) -> str:
    msgs = [{"role": "system", "content": system}]
    msgs += [{"role": role, "content": text} for role, text in history]
    body = {"model": model, "messages": msgs}
    if provider == OPENROUTER:
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {"Authorization": "Bearer " + key,
                   "HTTP-Referer": "https://binga.app", "X-Title": "Binga"}
    else:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": "Bearer " + key}
    r = _post(url, body, headers)
    choices = r.get("choices") or []
    if not choices:
        return ""
    c = (choices[0].get("message") or {}).get("content")
    if c is None:
        return ""
    return str(c).strip()


def _post(url: str, body: dict, headers: dict) -> dict:
    h = {"Content-Type": "application/json; charset=utf-8"}
    h.update(headers)
    resp = requests.post(url, json=body, headers=h, timeout=(15, 45))
    if resp.status_code >= 400:
        raise LlmError(resp.status_code, _extract_error(resp.text))
    try:
        return resp.json()
    except ValueError:
        raise LlmError(502, "resposta invalida da IA")


def _extract_error(text: str) -> str:
    try:
        import json
        o = json.loads(text)
        e = o.get("error") if isinstance(o, dict) else None
        if isinstance(e, dict):
            return str(e.get("message", text))
    except Exception:
        pass
    return text


def friendly(e: Exception) -> str:
    """Mensagem (falada) pra cada tipo de erro."""
    if isinstance(e, LlmError):
        m = (str(e) or "").lower()
        if e.code in (401, 403) or "api key" in m or "api_key" in m:
            return ("Essa chave de API não tá funcionando. Confere ela nas configurações. "
                    "Clica e segura em mim pra abrir.")
        if e.code == 404:
            return "Não achei esse modelo de IA. Confere o nome do modelo nas configurações."
        if e.code == 429:
            return "Gastei toda a minha cota de pensar. Espera um pouquinho e tenta de novo."
        if e.code == 402:
            return "Acabou o crédito da sua conta de IA."
        return "A IA deu pau, erro %d. Tenta de novo daqui a pouco." % e.code
    return "Tô sem internet. Verifica a conexão aí."
