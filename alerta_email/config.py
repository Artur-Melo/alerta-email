"""Carregamento de configuração e credenciais.

As credenciais ficam em `.env` (nunca no config.json, que pode ser
compartilhado sem segredos).
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULTS: dict[str, Any] = {
    "gmail": {
        "address": "",
        "imap_host": "imap.gmail.com",
        "mailbox": "INBOX",
        "search_terms": [],
        "search_lookback_days": 4,
        "first_run_lookback_days": 1,
        "lookback_days": 3,
        "max_emails_per_run": 40,
        "max_body_chars": 6000,
    },
    "ai": {
        "enabled": True,
        "model": "gemini-3.5-flash-lite",
        "min_score": 7,
        "urgent_score": 9,
        "timeout_seconds": 40,
        "max_summary_chars": 220,
    },
    "telegram": {
        "chat_id": "",
        "disable_preview": True,
    },
    "rules": {
        "noise_senders": [
            "newsletter@",
            "marketing@",
            "promo@",
            "mailer-daemon@",
        ],
        "noise_domains": [
            "substack.com",
            "medium.com",
            "shopifyemail.com",
            "facebookmail.com",
            "instagram.com",
        ],
        "noise_keywords": [
            "promoção",
            "promocao",
            "desconto",
            "% off",
            "cupom",
            "liquidação",
            "liquidacao",
            "black friday",
        ],
        "priority_senders": [],
        "priority_domains": [
            "ciee.org.br",
            "nube.com.br",
            "gupy.io",
            "vagas.com.br",
            "linkedin.com",
            "indeed.com",
            "catho.com.br",
            "infojobs.com.br",
            "iel.org.br",
        ],
        "priority_keywords": [
            "estágio",
            "estagio",
            "estagiário",
            "estagiario",
            "direito",
            "jurídico",
            "juridico",
            "advocacia",
            "escritório",
            "escritorio",
            "processo seletivo",
            "entrevista",
            "vaga",
            "vagas",
            "trainee",
            "júnior",
            "junior",
            "aprendiz",
            "oab",
            "tribunal",
            "procuradoria",
            "defensoria",
            "ministério público",
            "ministerio publico",
            "currículo",
            "curriculo",
        ],
    },
    "message": {
        "title": "Vagas e Estágios (Direito)",
        "max_items": 10,
        "notify_when_empty": False,
    },
    "schedule": {
        "times": ["08:00", "15:00"],
    },
    "paths": {
        "state_db": "state/alerta.db",
        "logs_dir": "logs",
    },
}


@dataclass
class Secrets:
    gmail_app_password: str = ""
    gemini_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Combina dicionários recursivamente sem alterar os originais."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Lê config.json (se existir) por cima dos padrões internos."""
    config_path = Path(path) if path else BASE_DIR / "config.json"
    config = copy.deepcopy(DEFAULTS)

    if config_path.exists():
        with config_path.open(encoding="utf-8-sig") as handle:
            user_config = json.load(handle)
        if not isinstance(user_config, dict):
            raise ValueError(f"Configuração inválida em {config_path}: esperado um objeto JSON.")
        config = deep_merge(config, user_config)

    config["_base_dir"] = str(BASE_DIR)
    config["_config_path"] = str(config_path)
    return config


def resolve_path(config: dict[str, Any], value: str | Path) -> Path:
    """Resolve caminhos relativos à pasta do projeto."""
    path = Path(value)
    if not path.is_absolute():
        path = Path(config.get("_base_dir", BASE_DIR)) / path
    return path


def load_dotenv(path: str | Path | None = None) -> None:
    """Carrega variáveis de um .env simples, sem sobrescrever o ambiente."""
    env_path = Path(path) if path else BASE_DIR / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def load_secrets(config: dict[str, Any]) -> Secrets:
    """Lê segredos do ambiente (depois de carregar o .env)."""
    load_dotenv()
    telegram_config = config.get("telegram", {})
    return Secrets(
        gmail_app_password=os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip(),
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        telegram_bot_token=os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=(
            os.environ.get("TELEGRAM_CHAT_ID", "").strip()
            or str(telegram_config.get("chat_id", "")).strip()
        ),
    )


def missing_for_email_run(config: dict[str, Any], secrets: Secrets) -> list[str]:
    """Lista o que falta para uma execução real (coleta + envio)."""
    missing: list[str] = []
    if not str(config.get("gmail", {}).get("address", "")).strip():
        missing.append("gmail.address no config.json")
    if not secrets.gmail_app_password:
        missing.append("GMAIL_APP_PASSWORD no .env")
    if not secrets.telegram_bot_token:
        missing.append("TELEGRAM_BOT_TOKEN no .env")
    if not secrets.telegram_chat_id:
        missing.append("TELEGRAM_CHAT_ID no .env")
    return missing


def missing_for_telegram(secrets: Secrets) -> list[str]:
    """Lista o que falta apenas para enviar mensagem de teste."""
    missing: list[str] = []
    if not secrets.telegram_bot_token:
        missing.append("TELEGRAM_BOT_TOKEN no .env")
    if not secrets.telegram_chat_id:
        missing.append("TELEGRAM_CHAT_ID no .env")
    return missing
