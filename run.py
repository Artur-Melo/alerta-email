"""Ponto de entrada do Alerta de Email.

Exemplos:
    py run.py --dry-run --fixtures fixtures\\sample_emails.json --offline
    py run.py --doctor
    py run.py --discover-chat
    py run.py --test-telegram
    py run.py --now
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from alerta_email.classifier import check_gemini_key  # noqa: E402
from alerta_email.config import (  # noqa: E402
    load_config,
    load_secrets,
    missing_for_email_run,
    missing_for_telegram,
    resolve_path,
)
from alerta_email.gmail_imap import check_imap  # noqa: E402
from alerta_email.pipeline import run_once  # noqa: E402
from alerta_email.telegram import discover_chats, get_me, send_message  # noqa: E402

logger = logging.getLogger("alerta_email")


def force_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def enable_system_certs() -> None:
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:
        pass


def setup_logging(config: dict, verbose: bool = False) -> Path:
    logs_dir = resolve_path(config, config["paths"]["logs_dir"])
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / f"alerta-{datetime.now():%Y-%m-%d}.log"

    root = logging.getLogger()
    if root.handlers:
        return log_file

    level = logging.DEBUG if verbose else logging.INFO
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(logging.Formatter("%(message)s"))
    console_handler.setLevel(level)

    root.setLevel(level)
    root.addHandler(file_handler)
    root.addHandler(console_handler)

    # Limpa logs com mais de 14 dias.
    cutoff = datetime.now() - timedelta(days=14)
    for old_file in logs_dir.glob("alerta-*.log"):
        try:
            if datetime.fromtimestamp(old_file.stat().st_mtime) < cutoff:
                old_file.unlink()
        except OSError:
            pass

    return log_file


def print_missing(missing: list[str]) -> None:
    print("\nConfiguração incompleta. Falta:")
    for item in missing:
        print(f"  - {item}")
    print("\nConsulte o SETUP.md para o passo a passo.")


def cmd_doctor(config: dict, secrets) -> int:  # noqa: ANN001
    print("Diagnóstico do Alerta de Email\n")

    gmail_address = str(config["gmail"].get("address", "")).strip()
    print(f"config.json ........ {config.get('_config_path')}")
    print(f"Conta Gmail ........ {gmail_address or '(não configurada)'}")
    print(f"Modelo de IA ....... {config['ai'].get('model')} (enabled={config['ai'].get('enabled')})")
    print(f"Horários ........... {', '.join(config['schedule'].get('times', []))}")
    print()

    problems = 0

    if gmail_address and secrets.gmail_app_password:
        try:
            info = check_imap(config, secrets.gmail_app_password)
            print(f"[OK]    IMAP: {info}")
        except Exception as exc:
            problems += 1
            print(f"[ERRO]  IMAP: {exc}")
    else:
        problems += 1
        print("[FALTA] Gmail: informe gmail.address e GMAIL_APP_PASSWORD.")

    if secrets.gemini_api_key:
        try:
            info = check_gemini_key(secrets.gemini_api_key)
            print(f"[OK]    Gemini: {info}")
        except Exception as exc:
            problems += 1
            print(f"[ERRO]  Gemini: {exc}")
    else:
        problems += 1
        print("[FALTA] GEMINI_API_KEY (a automação usaria apenas regras).")

    if secrets.telegram_bot_token:
        try:
            bot = get_me(secrets.telegram_bot_token)
            username = bot.get("username", "?")
            print(f"[OK]    Telegram: bot @{username}")
            if not secrets.telegram_chat_id:
                problems += 1
                print("[FALTA] TELEGRAM_CHAT_ID: rode `py run.py --discover-chat`.")
        except Exception as exc:
            problems += 1
            print(f"[ERRO]  Telegram: {exc}")
    else:
        problems += 1
        print("[FALTA] TELEGRAM_BOT_TOKEN.")

    print()
    if problems:
        print(f"{problems} pendência(s) encontrada(s).")
        return 2
    print("Tudo pronto. Rode `py run.py --test-telegram` e depois `py run.py --now`.")
    return 0


def cmd_discover(config: dict, secrets) -> int:  # noqa: ANN001
    if not secrets.telegram_bot_token:
        print("Falta TELEGRAM_BOT_TOKEN no .env.")
        return 2
    try:
        chats = discover_chats(secrets.telegram_bot_token)
    except Exception as exc:
        print(f"Erro: {exc}")
        return 3

    if not chats:
        print("Nenhuma conversa encontrada.")
        print("Abra o Telegram, procure seu bot, envie /start e rode este comando de novo.")
        return 2

    print("Chats encontrados (copie o ID para o .env):\n")
    for chat_id, name in chats.items():
        print(f"TELEGRAM_CHAT_ID={chat_id}   # {name}")
    return 0


def cmd_test_telegram(config: dict, secrets) -> int:  # noqa: ANN001
    missing = missing_for_telegram(secrets)
    if missing:
        print_missing(missing)
        return 2
    message = (
        "✅ <b>Teste do Alerta de Email</b>\n\n"
        "Se você recebeu esta mensagem, o Telegram está configurado corretamente.\n"
        f"Horários programados: {', '.join(config['schedule'].get('times', []))}."
    )
    try:
        send_message(
            secrets.telegram_bot_token,
            secrets.telegram_chat_id,
            message,
            disable_preview=True,
        )
    except Exception as exc:
        print(f"Erro ao enviar: {exc}")
        return 3
    print("Mensagem de teste enviada. Confira o Telegram.")
    return 0


def cmd_run(config: dict, secrets, args) -> int:  # noqa: ANN001
    only_fixtures = bool(args.fixtures)
    if not only_fixtures:
        missing = [item for item in missing_for_email_run(config, secrets)]
        if args.dry_run:
            # Simulação real ainda precisa do Gmail; Telegram não é necessário.
            missing = [item for item in missing if "TELEGRAM" not in item]
        if missing:
            print_missing(missing)
            return 2

    try:
        stats, _ = run_once(
            config,
            secrets,
            dry_run=args.dry_run,
            fixtures_path=args.fixtures,
            offline=args.offline or only_fixtures,
            force_now=args.now,
            max_emails=args.max_emails,
        )
    except Exception as exc:
        logger.error("Falha na execução: %s", exc)
        print(f"\nErro: {exc}", file=sys.stderr)
        return 3

    if not args.dry_run:
        print(
            f"Concluído: {stats.fetched} verificados, {stats.skipped} ruído, "
            f"{stats.important} importantes, {stats.notified} enviados."
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lê o Gmail e envia ao Telegram apenas os emails importantes.",
    )
    parser.add_argument("--config", help="Caminho do config.json (padrão: ./config.json)")
    parser.add_argument("--dry-run", action="store_true", help="Não envia; mostra no console.")
    parser.add_argument(
        "--fixtures",
        help="Usa um JSON de emails de exemplo em vez de conectar no Gmail.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Não chama a IA; usa a classificação por regras.",
    )
    parser.add_argument(
        "--now",
        action="store_true",
        help="Ignora a última execução e varre os últimos lookback_days.",
    )
    parser.add_argument("--max-emails", type=int, help="Limite de emails por execução.")
    parser.add_argument("--discover-chat", action="store_true", help="Descobre o chat_id do Telegram.")
    parser.add_argument("--test-telegram", action="store_true", help="Envia uma mensagem de teste.")
    parser.add_argument("--doctor", action="store_true", help="Valida configuração e conexões.")
    parser.add_argument("--verbose", action="store_true", help="Log detalhado.")
    return parser


def main(argv: list[str] | None = None) -> int:
    force_utf8()
    enable_system_certs()
    args = build_parser().parse_args(argv)
    try:
        config = load_config(Path(args.config) if args.config else BASE_DIR / "config.json")
    except Exception as exc:
        print(f"Erro ao ler a configuração: {exc}", file=sys.stderr)
        return 2
    log_file = setup_logging(config, args.verbose)
    secrets = load_secrets(config)

    logger.debug("Config carregada de %s", config.get("_config_path"))

    try:
        if args.doctor:
            return cmd_doctor(config, secrets)
        if args.discover_chat:
            return cmd_discover(config, secrets)
        if args.test_telegram:
            return cmd_test_telegram(config, secrets)
        return cmd_run(config, secrets, args)
    finally:
        logger.debug("Log da execução: %s", log_file)


if __name__ == "__main__":
    raise SystemExit(main())
