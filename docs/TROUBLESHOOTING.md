# Solução de problemas

Erros comuns e como diagnosticar.

---

## Primeiro passo: diagnóstico geral

```powershell
py run.py --doctor
```

Logs detalhados ficam em `logs/alerta-YYYY-MM-DD.log`. Para ver passo a passo no console:

```powershell
py run.py --now --dry-run --verbose
```

---

## IMAP / Gmail

### `Falha no login IMAP`

1. Confira se `GMAIL_APP_PASSWORD` tem 16 caracteres e pertence à conta em `gmail.address`.
2. Verifique se a **verificação em 2 etapas** está ativa na conta Google.
3. Confirme que **IMAP está ativado** em Configurações do Gmail → Encaminhamento e POP/IMAP.
4. Contas corporativas (Workspace) podem bloquear senhas de app por política do administrador.

### `Pasta 'ALL' ou '[Gmail]/All Mail' indisponível`

- O método `resolve_mailbox()` usa a flag `\All` do comando `LIST`.
- Em contas fora do padrão, altere `"mailbox": "INBOX"` no `config.json` para testar apenas a caixa de entrada.

### `Busca X-GM-RAW falhou / indisponível`

- `X-GM-RAW` é uma extensão do Gmail. Se falhar, o código cai automaticamente para `SINCE`, mantendo a checagem funcionando.
- Termos com aspas são limpos automaticamente; prefira palavras simples e sem acento em `search_terms`.

### Não encontrou um email que já chegou

Verifique na ordem:

1. **Ele já foi processado antes?** Rode:
   ```powershell
   py -c "import sqlite3; c=sqlite3.connect('state/alerta.db'); print(c.execute('SELECT status, score, subject FROM processed ORDER BY first_seen DESC LIMIT 20').fetchall())"
   ```
   Se já estiver em `processed`, não será reavaliado.
2. **Está arquivado sem termo correspondente?** Confira `gmail.search_terms` no `config.json` e `search_lookback_days`.
3. **Passou do limite `max_emails_per_run`?** Aumente `max_emails_per_run` no `config.json` (padrão atual `60`).
4. **Foi filtrado como ruído?** Rode `--dry-run --verbose` e procure `Ruído ignorado`.

---

## Gemini (IA)

### `HTTP 429` ou `HTTP 503` (alta demanda)

- O plano gratuito do Gemini tem limite por minuto (~15 req/min).
- O código faz **1 retry automático após 3s**. Se continuar falhando, usa automaticamente a **heurística local** (`source=heuristica`), sem interromper a execução.

### `GEMINI_API_KEY ausente` / erro de chave

- Gere ou valide a chave em [Google AI Studio](https://aistudio.google.com/apikey) e atualize `GEMINI_API_KEY` no `.env`.
- Confira se o modelo em `ai.model` (`gemini-3.5-flash-lite`) está disponível rodando `py run.py --doctor`.

### Vagas recebendo nota baixa ou alta demais

- Ajuste `ai.min_score` no `config.json` (padrão `7`).
- Adicione domínios/remetentes em `rules.priority_domains` ou `rules.priority_senders`.
- Adicione remetentes indesejados em `rules.noise_senders` ou `rules.noise_domains`.

---

## Telegram

### Erro de certificado TLS / SSL no Windows

Instale `truststore` no mesmo Python usado pelo `run.py`:

```powershell
py -m pip install truststore
```

O `run.py` chama `truststore.inject_into_ssl()` na inicialização.

### `--discover-chat` retorna "Nenhuma conversa encontrada"

1. Abra o bot no Telegram e envie `/start` (ou qualquer mensagem).
2. Rode `py run.py --discover-chat` logo em seguida.
3. Copie o número para `TELEGRAM_CHAT_ID` no `.env`.

### Mensagem não chegou, mas `runs` marcou ok

- Verifique `TELEGRAM_CHAT_ID` no `.env`.
- Confira se `message.notify_when_empty` é `true` (se for `false`, checagens sem vagas não enviam nada).
- Consulte os últimos registros:
  ```powershell
  py -c "import sqlite3; c=sqlite3.connect('state/alerta.db'); print(c.execute('SELECT started_at, fetched, important, notified, status, detail FROM runs ORDER BY id DESC LIMIT 10').fetchall())"
  ```

### Itens presos na fila `pending`

Quando o Telegram falha, os itens ficam em `pending` e são reenviados na próxima execução com sucesso. Para inspecionar:

```powershell
py -c "import sqlite3; c=sqlite3.connect('state/alerta.db'); print(c.execute('SELECT score, subject FROM pending').fetchall())"
```

---

## Agendador do Windows

### A tarefa não rodou no horário

- O PC estava desligado ou o usuário estava **deslogado** (`LogonType = Interactive`).
- Verifique o histórico da tarefa:
  ```powershell
  Get-ScheduledTask -TaskName 'AlertaEmail-*' | Get-ScheduledTaskInfo
  ```
- Teste manualmente:
  ```powershell
  Start-ScheduledTask -TaskName 'AlertaEmail-08h00'
  ```

### `py` funciona, mas a tarefa falha

- Confirme qual executável está registrado na tarefa:
  ```powershell
  (Get-ScheduledTask -TaskName 'AlertaEmail-08h00').Actions
  ```
- Reinstale as tarefas após mover a pasta do projeto:
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
  ```

---

## Reprocessar emails (reset)

Para reavaliar todos os emails da janela atual (por exemplo, após mudar muito os critérios):

1. Feche qualquer execução em andamento.
2. Remova ou renomeie `state/alerta.db`.
3. Rode `py run.py --now --dry-run` antes para conferir o que seria enviado.
4. Rode `py run.py --now`.
