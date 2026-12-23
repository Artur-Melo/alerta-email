# Arquitetura

Documento técnico do fluxo interno do **Alerta de Email**. O objetivo é explicar o que acontece entre o disparo do Agendador de Tarefas e a mensagem recebida no Telegram.

## Visão geral

```text
Agendador do Windows (08:00 / 15:00)
        │
        ▼
run.py ──► load_config() + load_secrets() (config.json + .env)
        │
        ▼
pipeline.run_once()
   │
   ├─ 1. compute_since() ── last_run (SQLite) + lookback_days + sobreposição de 12h
   │
   ├─ 2. gmail_imap.fetch_recent()
   │        ├── INBOX  (SINCE <data>)
   │        └── [Gmail]/Todos os e-mails  (X-GM-RAW: termos de vaga newer_than:Nd -in:sent)
   │
   ├─ 3. store.is_processed(message_id)
   │        └── já visto? incrementa already_seen e segue
   │
   ├─ 4. rules.evaluate()
   │        └── ruído? marca "skipped" em processed e segue
   │
   ├─ 5. classifier.classify()
   │        ├── Gemini REST (JSON schema, retry 1x em 429/5xx/rede)
   │        └── fallback: heuristic_classify()
   │
   ├─ 6. score >= min_score?
   │        ├── sim → store.mark_processed("important") + store.add_pending()
   │        └── não → store.mark_processed("evaluated")
   │
   ├─ 7. pendências + novos itens → sort_items() → build_telegram_message()
   │        └── send_message() (chunking em 3.900 caracteres)
   │        └── store.clear_pending()
   │
   ├─ 8. sem itens e notify_when_empty → build_empty_message() + envio
   │
   └─ 9. store.set_meta("last_run") + store.log_run()
```

## Módulos

### `run.py`

- Ponto de entrada e CLI (`argparse`).
- Configura `stdout`/`stderr` em UTF-8 para acentos no Windows.
- Chama `truststore.inject_into_ssl()` quando disponível (corrige a cadeia de certificados do Windows no acesso HTTPS).
- Cria o logger de arquivo em `logs/alerta-YYYY-MM-DD.log`, espelha no console e remove logs com mais de **14 dias**.
- Comandos: `--doctor`, `--discover-chat`, `--test-telegram`, `--now`, `--dry-run`, `--fixtures`, `--offline`, `--max-emails`, `--config`, `--verbose`.

### `config.py`

- `DEFAULTS`: configuração interna completa. O `config.json` é aplicado por cima via `deep_merge`, então chaves ausentes continuam funcionando.
- `load_dotenv()`: parser simples de `.env` (aceita `export`, aspas e BOM) sem sobrescrever variáveis já presentes no ambiente.
- `Secrets`: dataclass com senha de app do Gmail, chave Gemini, token e chat do Telegram.

### `gmail_imap.py`

- Conexão `imaplib.IMAP4_SSL` com timeout de 45s e login por **senha de app**.
- `parse_email()` converte bytes MIME em `EmailMessage`:
  - decodifica cabeçalhos MIME (`=?UTF-8?...?=`), inclusive assuntos;
  - prefere `text/plain`; se não existir, converte `text/html` com um `HTMLParser` que ignora `script`/`style`;
  - ignora anexos por `Content-Disposition: attachment`;
  - normaliza CRLF, espaços e linhas em branco;
  - limita o corpo a `max_body_chars` (padrão 6.000);
  - gera `Message-ID` sintético (`<local-sha1@alerta-email>`) quando o email não traz um.
- `fetch_recent()`:
  - resolve a pasta especial `\All` pelo `LIST` (o nome muda com o idioma: `[Gmail]/All Mail`, `[Gmail]/Todos os e-mails` etc.);
  - busca a `INBOX` com `SINCE` e a pasta de arquivados com `X-GM-RAW`;
  - se `X-GM-RAW` não estiver disponível, cai para `SINCE` na pasta escolhida;
  - baixa com `BODY.PEEK[]` (não marca como lido), ignora emails enviados pelo próprio endereço e deduplica por `Message-ID`.
- `check_imap()`: valida login e seleção da pasta para o `--doctor`.
- `load_fixtures()`: carrega emails fictícios de um JSON para testes offline.

### `rules.py`

- `evaluate()` classifica o email em três grupos de sinais: prioridade (remetente/domínio/palavra-chave), ruído (remetente/domínio/palavra-chave) e lista/marketing (`List-Unsubscribe`, `Precedence`).
- Regra de precedência: **prioridade vence ruído**. Um email do LinkedIn com "promoção" no assunto não é descartado se também casar com `linkedin.com` ou `estagio`.
- `heuristic_classify()` calcula score local:
  - base `3`; `+3` remetente prioritário; `+3` palavra-chave prioritária; `+1` se não for lista/marketing; `+2` se houver palavra de urgência (`urgente`, `hoje`, `prazo final` etc.).
  - Resultado limitado a `0..10`.
  - A urgência usa `ai.urgent_score` e `ai.min_score` como cortes.
  - O resumo é um trecho limpo do corpo (sem saudações e sem citações `>`).
- `infer_category()`: fallback de categoria por palavras (`estágio` → `estagio`, `trainee/júnior` → …, `processo seletivo/entrevista` → …, `vaga/oportunidade` → `efetivo`).

### `classifier.py`

- Endpoint: `https://generativelanguage.googleapis.com/v1beta/models/<modelo>:generateContent`.
- `RESPONSE_SCHEMA` força JSON com `score`, `urgency`, `category` e `summary`; `temperature` = `0.2`.
- O prompt define a rubrica de score, o foco em Direito, o formato do resumo e a proteção contra prompt injection.
- Retry: uma nova tentativa após 3s para `HTTP 429`, `HTTP 5xx` e falhas de rede.
- `_parse_classification()` tolera JSON embrulhado em texto ou cercas de código, limita score a `0..10`, normaliza urgência e valida a categoria.
- `classify()` decide entre Gemini e heurística com base em `ai.enabled`, existência da chave e `offline`.

### `formatting.py`

- `sort_items()`: urgência (`alta` → `media` → `baixa`), depois score decrescente e data decrescente.
- `group_by_category()`: mantém a ordem fixa das seções com **Estágio sempre primeiro**.
- `build_telegram_message()`: HTML do Telegram com `<b>`, `<i>` e link `rfc822msgid:` para abrir o email no Gmail.
- `build_empty_message()`: aviso de "nenhuma vaga nova".
- `build_console_message()`: versão em texto para `--dry-run`, com contadores de execução.

### `telegram.py`

- `send_message()` usa `parse_mode=HTML` e `disable_web_page_preview`.
- `chunk_text()` divide mensagens longas em blocos de até 3.900 caracteres (margem sob o limite de 4.096 do Telegram), preservando linhas e tags.
- `get_me()` valida o token; `discover_chats()` lê `getUpdates` para descobrir o `chat_id`.

### `store.py`

- SQLite com `row_factory`, `PRAGMA journal_mode=WAL` e migração idempotente (`category` em `pending`).
- Todas as escritas fazem `commit()` imediato para sobreviver a interrupções.
- `:memory:` é usado em `--dry-run`, então a simulação **não altera** o banco real.

### `pipeline.py`

- `compute_since()`:
  - `--now` → `now - lookback_days`;
  - execução normal → `max(last_run - 12h, now - lookback_days)`;
  - primeira execução → `now - first_run_lookback_days`;
  - recua **1 dia extra** porque o IMAP filtra por dia (a deduplicação cobre a sobra).
- `run_once()` executa as etapas, junta pendências antigas com itens novos, envia e registra `runs`.
- Em erro, grava `status="error"` e `detail` com a mensagem (até 800 caracteres).

## Decisões de projeto

| Decisão | Motivo |
|---|---|
| IMAP + senha de app em vez de OAuth | OAuth em app de teste expira o refresh token em 7 dias; a senha de app é estável para uso pessoal. |
| Biblioteca padrão apenas | Sem dependências para instalar/atualizar; menor superfície de ataque. |
| Gemini com fallback heurístico | O alerta continua funcionando se a IA estiver indisponível ou sem cota. |
| SQLite local | Deduplicação e fila de pendências sem servidor; fácil de copiar/backup. |
| Fila `pending` antes do envio | Nenhuma vaga é perdida se o Telegram estiver fora do ar. |
| `BODY.PEEK[]` + `readonly=True` | Garante que a automação nunca altera a caixa. |
