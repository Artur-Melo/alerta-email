# Configuração

Referência completa das opções do projeto. O `config.json` é opcional: qualquer chave ausente usa o valor de `DEFAULTS` em `alerta_email/config.py`. Segredos ficam **somente** no `.env`.

## Ordem de precedência

1. `alerta_email/config.py` → `DEFAULTS` (base interna)
2. `config.json` → sobrescreve a base via `deep_merge`
3. `.env` / variáveis de ambiente → apenas credenciais

Caminhos relativos (banco e logs) são resolvidos a partir da pasta do projeto, não do diretório atual.

---

## `.env`

```ini
GMAIL_APP_PASSWORD=abcd efgh ijkl mnop
GEMINI_API_KEY=...
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=5959432253
```

| Variável | Obrigatória | Observação |
|---|---|---|
| `GMAIL_APP_PASSWORD` | Sim | Senha de app de 16 caracteres; espaços são removidos automaticamente |
| `GEMINI_API_KEY` | Não | Sem ela o projeto usa apenas a heurística local |
| `TELEGRAM_BOT_TOKEN` | Sim | Token gerado pelo `@BotFather` |
| `TELEGRAM_CHAT_ID` | Sim | Obtido com `py run.py --discover-chat` |

> O `.env` está no `.gitignore`. Nunca faça commit dele.

---

## `gmail`

```json
"gmail": {
  "address": "seuemail@gmail.com",
  "imap_host": "imap.gmail.com",
  "mailbox": "ALL",
  "search_terms": ["vaga", "estagio", "trainee", "juridico", "oab"],
  "search_lookback_days": 4,
  "first_run_lookback_days": 1,
  "lookback_days": 3,
  "max_emails_per_run": 60,
  "max_body_chars": 6000
}
```

| Chave | Padrão | Descrição |
|---|---|---|
| `address` | `""` | Conta Gmail monitorada (também usada para ignorar emails enviados por você) |
| `imap_host` | `"imap.gmail.com"` | Servidor IMAP |
| `mailbox` | `"INBOX"` (default interno) / `"ALL"` (config atual) | `"ALL"` lê `INBOX` **e** arquivados/etiquetados; `"INBOX"` lê só a entrada |
| `search_terms` | `[]` | Termos da busca `X-GM-RAW` aplicada à pasta de arquivados |
| `search_lookback_days` | `4` | Janela `newer_than:Nd` da busca no Gmail |
| `first_run_lookback_days` | `1` | Janela na primeira execução, antes de existir `last_run` |
| `lookback_days` | `3` | Piso da janela `SINCE` e do cálculo desde `last_run` |
| `max_emails_per_run` | `40` interno / `60` atual | Limite por fonte em cada execução |
| `max_body_chars` | `6000` | Corpo máximo analisado e enviado à IA |

### Como a busca funciona

- **INBOX:** `SINCE dd-Mon-yyyy` — pega tudo, inclusive newsletters (que depois são filtradas por regras).
- **Arquivados/etiquetados:** `X-GM-RAW` com `(<termo1> OR <termo2> ...) newer_than:Nd -in:sent`.
- `-in:sent` evita reler emails enviados por você.
- Se a conta não suportar `X-GM-RAW`, o código recua para `SINCE`, mantendo o funcionamento (porém sem o filtro por termos).

### Ajustes comuns

**Ler somente a caixa de entrada:**

```json
"mailbox": "INBOX"
```

**Aumentar a janela após alguns dias com o PC desligado:**

```json
"lookback_days": 7,
"search_lookback_days": 7
```

**Adicionar termos (sem acento, como o Gmail indexa):**

```json
"search_terms": [
  "vaga", "vagas", "estagio", "estagiario", "trainee", "aprendiz",
  "junior", "juridico", "advogado", "advocacia", "oab", "recrutamento",
  "recrutador", "selecao", "entrevista", "curriculo", "contratacao",
  "oportunidade", "processo seletivo", "concurso", "residencia juridica"
]
```

---

## `ai`

```json
"ai": {
  "enabled": true,
  "model": "gemini-3.5-flash-lite",
  "min_score": 7,
  "urgent_score": 9,
  "timeout_seconds": 40,
  "max_summary_chars": 220
}
```

| Chave | Padrão | Descrição |
|---|---|---|
| `enabled` | `true` | `false` desliga o Gemini e usa só regras locais (nada de conteúdo sai da máquina) |
| `model` | `"gemini-3.5-flash-lite"` | Qualquer modelo compatível com `generateContent` da API v1beta |
| `min_score` | `7` | Nota mínima para entrar no alerta |
| `urgent_score` | `9` | Nota usada pela heurística local para classificar urgência `alta` |
| `timeout_seconds` | `40` | Timeout de cada requisição ao Gemini |
| `max_summary_chars` | `220` | Limite do resumo retornado/exibido |

### Ajustes comuns

**Mais rigoroso (só estágio e vagas muito claras):**

```json
"min_score": 8
```

**Mais abrangente (inclui conteúdos de carreira):**

```json
"min_score": 6
```

**Modo 100% local e privado:**

```json
"ai": { "enabled": false }
```

Nesse modo a classificação é feita por `rules.heuristic_classify()`, usando remetente, palavras-chave e urgência.

---

## `rules`

```json
"rules": {
  "noise_senders": ["newsletter@", "marketing@", "promo@", "mailer-daemon@"],
  "noise_domains": ["substack.com", "medium.com", "shopifyemail.com", "facebookmail.com", "instagram.com"],
  "noise_keywords": ["promoção", "promocao", "desconto", "% off", "cupom", "liquidação", "liquidacao", "black friday"],
  "priority_senders": [],
  "priority_domains": ["ciee.org.br", "nube.com.br", "gupy.io", "vagas.com.br", "linkedin.com", "indeed.com", "catho.com.br", "infojobs.com.br", "iel.org.br"],
  "priority_keywords": ["estágio", "estagio", "estagiário", "estagiario", "direito", "jurídico", "juridico", "advocacia", "escritório", "escritorio", "processo seletivo", "entrevista", "vaga", "vagas", "trainee", "júnior", "junior", "aprendiz", "oab", "tribunal", "procuradoria", "defensoria", "ministério público", "ministerio publico", "currículo", "curriculo"]
}
```

### Semântica dos filtros

| Campo | Como casa |
|---|---|
| `noise_senders` / `priority_senders` | Trecho em minúsculas no endereço; se começar com `@`, precisa terminar com ele |
| `noise_domains` / `priority_domains` | Domínio exato ou subdomínio (`gupy.io` casa `empresa.gupy.io`) |
| `noise_keywords` | Procurado **no assunto** (mínimo 3 caracteres) |
| `priority_keywords` | Procurado no assunto **e** nos primeiros 2.000 caracteres do corpo |

### Regra de precedência

```text
ruído OU lista/marketing  +  prioridade  →  NÃO é descartado
ruído OU lista/marketing  sem prioridade →  descartado sem gastar IA
```

### Ajustes comuns

**Adicionar um escritório ou banca que sempre contrata:**

```json
"priority_domains": [..., "meu escritorio.com.br"]
```

**Silenciar uma newsletter específica:**

```json
"noise_senders": [..., "contato@promocoes.com"]
```

**Adicionar palavras da sua região/área:**

```json
"priority_keywords": [..., "direito tributário", "direito trabalhista", "controladoria", "compliance"]
```

---

## `telegram`

```json
"telegram": {
  "chat_id": "",
  "disable_preview": true
}
```

| Chave | Descrição |
|---|---|
| `chat_id` | Alternativa ao `TELEGRAM_CHAT_ID`; o `.env` tem prioridade |
| `disable_preview` | Desativa a prévia de links nas mensagens |

---

## `message`

```json
"message": {
  "title": "Vagas e Estágios (Direito)",
  "max_items": 10,
  "notify_when_empty": true
}
```

| Chave | Descrição |
|---|---|
| `title` | Título exibido no topo da mensagem |
| `max_items` | Máximo de itens listados; o restante aparece como "+ N oportunidade(s) não listada(s)" |
| `notify_when_empty` | `true` envia o aviso "Nenhuma vaga ou estágio novo" quando a checagem não encontra nada |

---

## `schedule`

```json
"schedule": { "times": ["08:00", "15:00"] }
```

Usado apenas para exibição no `--doctor` e na mensagem de teste. O horário real é definido pelas tarefas do Windows (`scripts/install_task.ps1`) ou pelo `systemd timer`/`cron` no Linux.

---

## `paths`

```json
"paths": {
  "state_db": "state/alerta.db",
  "logs_dir": "logs"
}
```

Caminhos relativos à pasta do projeto. Podem ser absolutos se necessário.

---

## Exemplo de `config.json` mínimo

```json
{
  "gmail": {
    "address": "seuemail@gmail.com",
    "mailbox": "ALL"
  },
  "message": {
    "notify_when_empty": true
  }
}
```

Tudo o mais vem dos defaults internos.
