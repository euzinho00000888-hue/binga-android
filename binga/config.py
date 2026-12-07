"""Configuracoes salvas em JSON (equivalente ao SharedPreferences do Android)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def config_dir() -> Path:
    priv = os.environ.get("ANDROID_PRIVATE")      # pasta privada do app no Android (app e servico dividem)
    if priv:
        return Path(priv) / "Binga"
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home())
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "Binga"


DEFAULTS = {
    "provider": "gemini",          # gemini | openrouter | openai
    "user_name": "",
    "user_gender": "n",            # n | m | f
    "voice": "pt-BR-FranciscaNeural",
    "pitch_hz": 10,                # -50..+50 Hz  (tom da voz do edge-tts)
    "rate_pct": 108,               # 70..150 %    (velocidade)
    "continuous": False,           # escuta continua
    "chatter": False,              # puxar assunto sozinha
    "comment": False,              # comentar a janela ativa
    "pet_height": 130,             # altura da Binga na tela (dp)
    "bottom_only": False,          # passear so na parte de baixo da tela
    }


class Config:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_dir() / "config.json"
        self.data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                self.data.update(saved)
        except FileNotFoundError:
            pass
        except Exception as e:  # arquivo corrompido: segue com o padrao
            print("[binga] config ilegivel, usando padrao:", e)

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            try:
                os.chmod(tmp, 0o600)  # tem API key ali dentro
            except Exception:
                pass
            os.replace(tmp, self.path)
        except Exception as e:
            print("[binga] nao consegui salvar a config:", e)

    def get(self, key, default=None):
        return self.data.get(key, DEFAULTS.get(key, default) if default is None else default)

    def set(self, **kw) -> None:
        self.data.update(kw)
        self.save()

    # atalhos
    def key(self, provider: str) -> str:
        return str(self.data.get("key_" + provider, "") or "").strip()

    def model(self, provider: str) -> str:
        return str(self.data.get("model_" + provider, "") or "").strip()
