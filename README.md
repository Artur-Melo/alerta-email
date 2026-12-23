# Alerta de Email — triagem do Gmail para o Telegram

Automação em Python (biblioteca padrão) que lê o **Gmail** via IMAP em modo somente leitura, descarta ruído com regras locais, classifica o que interessa com **Google Gemini** (com fallback heurístico offline) e envia um resumo agrupado no **Telegram**.

Foi feita para **triagem de qualquer tema** no seu email: vagas e oportunidades, licitações, chamados, alertas de compra, novidades de um nicho — o tema é definido pela configuração e pelo prompt de classificação. A configuração que acompanha o repositório é um **exemplo pronto para vagas e estágios em Direito** (meu uso atual), fácil de adaptar para outro assunto: veja [Usando para outro tema](#usando-para-outro-tema).

Em produção, roda **24/7 em um servidor Linux**, com o agendamento feito por `cron` (ou `systemd timer`) — no meu caso duas execuções por dia, às **08:00** e **15:00**. Também funciona no Windows pelo Agendador de Tarefas (scripts incluídos).

---

## Sumário

- [Como funciona](#como-funciona)
- [Usando para outro tema](#usando-para-outro-tema)
- [Arquitetura e arquivos](#arquitetura-e-arquivos)
- [Regras de triagem e pontuação](#regras-de-triagem-e-pontuação)
- [Formato da mensagem no Telegram](#formato-da-mensagem-no-telegram)
- [Persistência local (SQLite)](#persistência-local-sqlite)
- [Configuração (`config.json` e `.env`)](#configuração-configjson-e-env)
- [Comandos CLI](#comandos-cli)
- [Agendamento (Linux 24/7 e Windows)](#agendamento-linux-247-e-windows)
- [Testes](#testes)
- [Privacidade e segurança](#privacidade-e-segurança)
- [Limitações conhecidas](#limitações-conhecidas)
- [Documentação detalhada](#documentação-detalhada)

---

## Como funciona

1. **Disparo:** em produção, um `cron` (ou `systemd timer`) em um servidor Linux 24/7 executa `run.py` nos horários configurados (ex.: `08:00` e `15:00`). No Windows, os scripts `scripts/install_task.ps1` registram as mesmas tarefas no Agendador de Tarefas via `pyw.exe` (sem janela de console).
2. **Coleta (IMAP somente leitura):**
   - Calcula a janela de busca a partir de `last_run` no SQLite (com sobreposição de 12h e piso de `lookback_days`).
   - Quando `gmail.mailbox` é `"ALL"`, lê a **`INBOX`** completa **e** a pasta **`[Gmail]/Todos os e-mails`** (descoberta automaticamente via flag `\All`, independente do idioma da conta) filtrada por `X-GM-RAW` com os termos do tema em `gmail.search_terms` e `-in:sent`.
   - Emails enviados pelo próprio endereço configurado são ignorados; resultados são deduplicados por `Message-ID`.
3. **Pré-filtro local (`rules.py`):**
   - Descarta remetentes, domínios e palavras de ruído (`newsletter@`, `promoção`, `substack.com` etc.) e emails em massa (`List-Unsubscribe` / `Precedence: bulk`), **a menos** que contenham remetente, domínio ou palavra-chave prioritária configurados em `rules` (no exemplo atual: CIEE, Nube, Gupy, LinkedIn, `estágio`, `direito`, `oab` etc.).
4. **Classificação (`classifier.py`):**
   - Envia assunto, remetente, data e até 6.000 caracteres do corpo ao modelo configurado do Gemini (`gemini-3.5-flash-lite`) pedindo JSON estruturado (`score`, `urgency`, `category`, `summary`).
   - O prompt de classificação define o que conta como relevante; no exemplo atual, ele avalia vagas e estágios em Direito.
   - Em caso de HTTP 429/5xx ou falha de rede, tenta novamente após 3s. Se ainda falhar ou estiver em modo `--offline`, aplica a heurística local (`heuristic_classify`).
5. **Envio e fila de pendências (`pipeline.py` + `telegram.py`):**
   - Itens com `score >= min_score` (padrão `7`) são gravados na tabela `pending` antes do envio.
   - Se o envio ao Telegram falhar, eles permanecem na fila e são reenviados na próxima execução.
   - Se houver itens, envia um único resumo agrupado por categoria (com quebra automática abaixo de 3.900 caracteres).
   - Se não houver nenhum item e `message.notify_when_empty` for `true`, envia um aviso curto confirmando que a checagem rodou.

---

## Usando para outro tema

O tema não é fixo no fluxo: ele é definido pela configuração e pelo prompt de classificação.

**Só no `config.json` (sem mexer no código):**

- `gmail.search_terms`: termos usados na busca `X-GM-RAW` para emails arquivados/etiquetados (ex.: `["licitação", "pregão", "edital"]`).
- `rules.priority_senders`, `rules.priority_domains`, `rules.priority_keywords`: o que merece atenção mesmo em email de lista/marketing.
- `rules.noise_senders`, `rules.noise_domains`, `rules.noise_keywords`: o que deve ser descartado antes de chamar a IA.
- `message.title`: título do resumo no Telegram (ex.: `"Licitações do dia"`).
- `ai.min_score`, `ai.urgent_score`, `ai.model`: rigor e modelo da classificação.

**No código (para mudar o que a IA avalia e como o resumo aparece):**

- `alerta_email/classifier.py`: `_build_prompt` (critérios e rubrica do tema), `RESPONSE_SCHEMA` e validação de categorias em `_parse_classification`.
- `alerta_email/formatting.py`: `CATEGORY_SECTIONS` (títulos das seções) e `build_empty_message` (texto quando não há nada novo).
- `alerta_email/rules.py`: `CATEGORY_WORDS`, `infer_category` e `URGENT_WORDS` (usados pelo fallback offline).
- `fixtures/sample_emails.json`: emails fictícios usados no `--dry-run --offline`; vale trocar junto para testar o novo tema.
- `tests/`: os testes atuais usam exemplos de Direito; ajuste se mudar as categorias/textos.

O `config.json` versionado traz `gmail.address` como placeholder (`seuemail@gmail.com`); no seu clone local, troque pelo endereço real da conta monitorada. As credenciais ficam no `.env`.

---

## Arquitetura e arquivos

```text
alerta-email/
├── run.py                      # Ponto de entrada / CLI, logging (14 dias) e truststore SSL
├── config.json                 # Preferências não sensíveis (conta, regras, IA, horários)
├── .env.example                # Modelo das credenciais locais
├── .env                        # Segredos reais (fora do Git)
├── SETUP.md                    # Passo a passo para obter senha de app, API key e bot token
├── README.md                   # Documentação completa do projeto
├── alerta_email/
│   ├── __init__.py
│   ├── config.py               # DEFAULTS, deep_merge, load_config, load_dotenv, Secrets
│   ├── models.py               # Dataclasses: EmailMessage, Verdict, Classification, AlertItem, RunStats
│   ├── gmail_imap.py           # IMAP SSL, parser MIME/HTML, X-GM-RAW e fixtures JSON
│   ├── rules.py                # Pré-filtro de ruído, sinais de prioridade e heurística de reserva
│   ├── classifier.py           # Integração Gemini REST (v1beta) + retry + fallback
│   ├── formatting.py           # Agrupamento por categoria, HTML do Telegram e saída console
│   ├── telegram.py             # Bot API (sendMessage, getMe, getUpdates, chunking)
│   ├── store.py                # SQLite (processed, pending, meta, runs) + migração de schema
│   └── pipeline.py             # Orquestração da execução (run_once, compute_since)
├── fixtures/
│   └── sample_emails.json        # 5 emails fictícios para testes offline
├── scripts/
│   ├── install_task.ps1        # Registra tarefas AlertaEmail-08h00 e AlertaEmail-15h00 (Windows)
│   └── uninstall_task.ps1      # Remove tarefas do Agendador do Windows
├── tests/
│   ├── test_formatting.py
│   ├── test_gmail.py
│   ├── test_pipeline.py
│   └── test_rules.py
├── state/                      # Banco SQLite local (alerta.db) — fora do Git
└── logs/                       # Logs diários rotacionados (14 dias) — fora do Git
```

### Dependências

- **Python 3.11+** (testado em Python 3.15 no Windows via `py`).
- **Apenas biblioteca padrão** (`imaplib`, `email`, `urllib.request`, `sqlite3`, `html.parser`, `json`, `argparse`, `unittest`).
- **Opcional no Windows:** `truststore` (quando instalado, `run.py` injeta os certificados do sistema no `ssl` para evitar erros de cadeia TLS ao acessar `api.telegram.org`).

---

## Regras de triagem e pontuação

A nota vai de `0` a `10` para qualquer tema; o que muda de um tema para outro é a rubrica do prompt (e a heurística de reserva). Com a configuração de exemplo (vagas e estágios em Direito):

| Score | Significado no prompt do Gemini | Ação |
|---|---|---|
| `9–10` | Vaga de **estágio em Direito** com inscrições abertas ou contato direto | Entra no alerta com marcador 🔥 (`alta`) |
| `8–9` | Vaga efetiva, júnior, trainee ou aprendiz na área jurídica | Entra no alerta |
| `7` | Processo seletivo em andamento, entrevista, retorno de recrutador | Entra no alerta |
| `3–5` | Conteúdo de carreira, curso, feira ou vaga de outra área | Ignorado (registrado como avaliado) |
| `0–2` | Outros assuntos (finanças, promoções, notificações) | Ignorado |

Categorias do exemplo atual: `estagio`, `trainee_aprendiz_junior`, `efetivo`, `processo_seletivo`, `carreira`, `ruido`, `outro`. Para outro tema, ajuste o conjunto de categorias em `classifier.py` e os rótulos em `formatting.py`.

---

## Formato da mensagem no Telegram

Quando há itens (`score >= min_score`), eles são ordenados por urgência (`alta` → `media` → `baixa`), score decrescente e data decrescente, e agrupados conforme a configuração. No exemplo atual, a ordem é:

1. `🎓 Estágio`
2. `💼 Trainee / Aprendiz / Júnior`
3. `⚖️ Vagas efetivas em Direito`
4. `📋 Processos seletivos`
5. `📚 Carreira`
6. `🔎 Outros`

Cada item traz remetente, assunto, resumo objetivo e link direto **"Abrir no Gmail"** (`rfc822msgid:...`).

Quando não há itens e `notify_when_empty` está ativo, o exemplo atual envia:

```text
✅ Vagas e Estágios (Direito) · DD/MM HH:MM

Nenhuma vaga ou estágio novo desde a última checagem.
```

O título vem de `message.title`; as seções e o texto de "nada novo" ficam em `alerta_email/formatting.py`.

---

## Persistência local (SQLite)

O banco `state/alerta.db` (modo WAL) mantém 4 tabelas:

- `processed`: `message_id`, `first_seen`, `status` (`skipped` | `evaluated` | `important`), `score`, `urgency`, `subject`, `sender`, `detail`. Evita reprocessar emails já vistos.
- `pending`: fila de `AlertItem` aguardando confirmação de envio ao Telegram (com migração automática da coluna `category`).
- `meta`: chave-valor (`last_run`).
- `runs`: histórico de execuções (`started_at`, `finished_at`, `fetched`, `skipped`, `evaluated`, `important`, `notified`, `status`, `detail`).

---

## Configuração (`config.json` e `.env`)

### Variáveis no `.env` (não versionado)

Copie `.env.example` para `.env`:

```ini
GMAIL_APP_PASSWORD=...
GEMINI_API_KEY=...
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

### Principais chaves do `config.json`

| Seção | Chave | Valor no exemplo atual | Descrição |
|---|---|---|---|
| `gmail` | `address` | `"seuemail@gmail.com"` (placeholder) | Conta Gmail monitorada; troque pelo seu e-mail real no clone local |
| `gmail` | `mailbox` | `"ALL"` | `"ALL"` varre `INBOX` + `Todos os e-mails` com filtro; `"INBOX"` lê só a entrada |
| `gmail` | `search_terms` | lista de termos | Termos da busca `X-GM-RAW` para emails arquivados/etiquetados (defina conforme o tema) |
| `gmail` | `search_lookback_days` | `4` | Janela da busca `newer_than:Nd` no Gmail |
| `gmail` | `lookback_days` | `3` | Piso da janela `SINCE` no IMAP |
| `gmail` | `max_emails_per_run` | `60` | Limite de mensagens por fonte em cada execução |
| `ai` | `enabled` | `true` | `false` desativa chamadas externas e usa só a heurística local |
| `ai` | `model` | `"gemini-3.5-flash-lite"` | Modelo usado na API REST do Gemini |
| `ai` | `min_score` | `7` | Nota mínima para entrar no resumo |
| `ai` | `urgent_score` | `9` | Nota para marcador 🔥 (`alta`) |
| `message` | `title` | `"Vagas e Estágios (Direito)"` | Título exibido no topo da mensagem do Telegram |
| `message` | `max_items` | `10` | Máximo de itens listados por mensagem |
| `message` | `notify_when_empty` | `true` | Envia aviso curto quando não houver novos itens |

Consulte o guia completo de setup em [SETUP.md](SETUP.md).

---

## Comandos CLI

```powershell
# Diagnóstico completo (config, IMAP, Gemini e Telegram)
py run.py --doctor

# Descobrir chat_id após enviar /start ao bot
py run.py --discover-chat

# Enviar mensagem de teste no Telegram
py run.py --test-telegram

# Simulação offline com emails fictícios (sem tocar em Gmail/Gemini/Telegram)
py run.py --dry-run --fixtures fixtures\sample_emails.json --offline

# Simulação real no Gmail sem enviar ao Telegram nem gravar em alerta.db
py run.py --now --dry-run

# Execução real imediata varrendo os últimos lookback_days
py run.py --now

# Limitar quantidade de emails na execução manual
py run.py --now --max-emails 20
```

Flags adicionais: `--config <caminho>`, `--offline`, `--verbose`. No Linux, troque `py` por `python` (ou `.venv/bin/python`) e use barras normais nos caminhos.

---

## Agendamento (Linux 24/7 e Windows)

### Linux 24/7 (produção)

Em produção o projeto roda em um **servidor Linux ligado 24/7**, sem depender de interface gráfica ou sessão aberta. Use `cron` ou `systemd timer` (modelo de unit em [docs/DEPLOY.md](docs/DEPLOY.md)). Exemplo de crontab executando às `08:00` e `15:00`:

```cron
0 8,15 * * * cd /home/usuario/alerta-email && TZ=America/Sao_Paulo .venv/bin/python run.py >> logs/cron.log 2>&1
```

### Windows (alternativa local)

Registrar as tarefas diárias (`08:00` e `15:00`):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
```

Horários personalizados:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -Times "07:00","16:00"
```

Verificar e testar manualmente:

```powershell
Get-ScheduledTask -TaskName 'AlertaEmail-*'
Start-ScheduledTask -TaskName 'AlertaEmail-08h00'
```

Remover as tarefas:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_task.ps1
```

> **Nota:** no Windows, as tarefas rodam com o computador ligado e a sessão do usuário aberta (`LogonType = Interactive`, `StartWhenAvailable = True`).

---

## Testes

```powershell
py -m unittest discover -s tests -v
```

A suíte cobre regras de ruído/prioridade (`test_rules.py`), montagem da query `X-GM-RAW` (`test_gmail.py`), agrupamento e formatação HTML/console (`test_formatting.py`) e fluxo completo com deduplicação e fila de pendências (`test_pipeline.py`).

---

## Privacidade e segurança

- Credenciais (`.env`), banco local (`state/`) e logs (`logs/`) estão listados no `.gitignore` e nunca são versionados.
- O acesso IMAP usa `client.select(..., readonly=True)` e `BODY.PEEK[]` — nenhum email é marcado como lido, movido ou apagado.
- O prompt enviado ao Gemini isola o conteúdo do email entre marcadores `<<<EMAIL>>>` e `<<<FIM>>>` com instrução explícita contra *prompt injection*.
- Com `"ai": { "enabled": false }`, nenhum conteúdo de email sai da máquina além do resumo enviado ao seu próprio bot no Telegram.

---

## Limitações conhecidas

- No Windows, depende do PC ligado e da sessão do usuário aberta; no servidor Linux 24/7 com `cron`/`systemd`, roda sem interface gráfica.
- Suporta uma conta Gmail por instância.
- Analisa apenas texto (`text/plain` e `text/html`); anexos (PDF/DOCX) não são lidos.
- O prompt de classificação e as categorias vêm configurados para o exemplo de Direito; para outro tema é preciso ajustar o prompt/categorias no código (veja [Usando para outro tema](#usando-para-outro-tema)).
- O plano gratuito do Gemini possui limite de requisições por minuto; picos acionam retry automático e fallback heurístico.

---

## Documentação detalhada

| Documento | Conteúdo |
|---|---|
| [SETUP.md](SETUP.md) | Passo a passo das credenciais (Gmail, Gemini e Telegram) |
| [docs/ARQUITETURA.md](docs/ARQUITETURA.md) | Fluxo interno, responsabilidade de cada módulo e decisões de projeto |
| [docs/CONFIGURACAO.md](docs/CONFIGURACAO.md) | Referência de todas as chaves do `config.json` e do `.env` |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Produção no Windows, Linux (systemd, cron) e Docker |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Erros comuns, diagnóstico e como reprocessar emails |
| [docs/SEGURANCA.md](docs/SEGURANCA.md) | Privacidade, rotação de credenciais e checklist de segurança |
| [CHANGELOG.md](CHANGELOG.md) | Histórico de versões |

---

## Licença

Projeto pessoal, sem licença definida.
