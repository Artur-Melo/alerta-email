# Setup do Alerta de Email

Guia do zero até a automação rodando. Leve cerca de 15 minutos.
Todos os comandos são executados na pasta `alerta-email`.

## 0. Pré-requisitos

- Windows com o Python já instalado (`py --version` deve funcionar).
- Acesso à sua conta do Gmail.
- Conta no Telegram no celular ou desktop.

Nenhuma biblioteca externa é necessária: o projeto usa só a biblioteca padrão.

## 1. Senha de app do Gmail

O Gmail não aceita a senha normal em scripts. Precisamos de uma "senha de app".

1. Ative a verificação em duas etapas:
   https://myaccount.google.com/security
2. Crie a senha de app:
   https://myaccount.google.com/apppasswords
   - Nome: `Alerta Email`
   - Clique em **Criar**.
3. Copie a senha de 16 caracteres (pode ignorar os espaços).
4. Confirme que o IMAP está ativo:
   https://mail.google.com/mail/u/0/#settings/fwdandpop
   - Em **Acesso IMAP**, marque **Ativar IMAP** e salve.

> Se você usa Gmail corporativo (Workspace), o administrador pode bloquear
> senhas de app. Nesse caso será preciso liberar ou usar outro método.

## 2. Chave do Gemini

1. Acesse https://aistudio.google.com/apikey
2. Clique em **Create API key** e copie a chave.

O plano gratuito é suficiente para duas execuções diárias. A automação tem
fallback: se a IA falhar ou a cota acabar, ela classifica por regras.

## 3. Bot do Telegram

1. No Telegram, procure **@BotFather**.
2. Envie `/newbot`.
3. Escolha um nome (ex.: `Meu Alerta de Email`) e um usuário terminado em `bot`
   (ex.: `meu_alerta_email_bot`).
4. Copie o **token** que o BotFather devolve.
5. Abra a conversa com o seu bot e envie `/start` (importante: sem isso o bot
   não pode te mandar mensagem).

## 4. Preencher o .env

O arquivo `.env` já foi criado com os campos vazios. Abra-o:

```powershell
notepad .env
```

Preencha:

```dotenv
GMAIL_APP_PASSWORD=abcdefghijklmnop
GEMINI_API_KEY=AIza...
TELEGRAM_BOT_TOKEN=123456789:AA...
TELEGRAM_CHAT_ID=
```

Deixe o `TELEGRAM_CHAT_ID` vazio por enquanto. Salve e feche.

## 5. Descobrir o chat_id

Com o token já no `.env`:

```powershell
py run.py --discover-chat
```

Saída esperada:

```
TELEGRAM_CHAT_ID=123456789   # Seu Nome
```

Copie o número para o `.env` e salve.

## 6. Ajustar o config.json

Abra `config.json` e preencha:

```json
"gmail": { "address": "seuemail@gmail.com" }
```

Opcional, mas recomendado — liste recrutadores e sites de vagas que sempre merecem atenção:

```json
"priority_senders": ["rh@escritorio.com.br", "recrutamento@empresa.com"],
"priority_domains": ["ciee.org.br", "nube.com.br", "gupy.io"]
```

- `priority_senders`: trechos do remetente (`@dominio.com` também funciona).
- `priority_domains`: domínios inteiros que sempre passam pelo filtro (já vêm com CIEE, Nube, Gupy, LinkedIn etc.).
- `priority_keywords`: palavras que sinalizam vaga/estágio em Direito (já vem preenchido).
- `mailbox`: `"ALL"` lê a caixa de entrada **e** os emails arquivados/etiquetados;
  `"INBOX"` lê somente a caixa de entrada.
- `search_terms`: palavras usadas para achar vagas nos emails arquivados.
- `notify_when_empty`: `true` envia um aviso curto quando não há vaga nova.
- `min_score`: nota mínima para virar alerta (padrão 7).
- `urgent_score`: nota para entrar como urgente (padrão 9).
- `max_items`: quantas oportunidades listar por mensagem (padrão 10).

## 7. Testar

Execute na ordem:

```powershell
py run.py --doctor
```

Esperado: `[OK]` em IMAP, Gemini e Telegram.

```powershell
py run.py --test-telegram
```

Confira a mensagem no Telegram.

```powershell
py run.py --dry-run --fixtures fixtures\sample_emails.json --offline
```

Isso mostra a demonstração offline: 5 emails, 2 descartados como ruído e
3 importantes (um urgente), sem usar internet nem credenciais.

```powershell
py run.py --now --dry-run
```

Agora com sua caixa real, mas sem enviar nada. Se não aparecer nada, pode ser
que não haja emails novos na janela configurada.

```powershell
py run.py --now
```

Execução real: o resumo chega no Telegram.

## 8. Agendar no Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
```

Cria duas tarefas: `AlertaEmail-08h00` e `AlertaEmail-15h00`.

Verifique:

```powershell
Get-ScheduledTask -TaskName "AlertaEmail-*" | Format-Table TaskName, State
```

Para testar uma tarefa imediatamente:

```powershell
Start-ScheduledTask -TaskName "AlertaEmail-08h00"
```

Para mudar os horários, rode o instalador com outros valores (e ajuste também
o `schedule.times` no `config.json`, que é usado nas mensagens):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -Times "07:00","16:00"
```

A tarefa roda quando você está logado (inclusive com a tela bloqueada). Se o PC
estiver desligado no horário, o Windows executa na próxima vez que ligar, desde
que você esteja logado.

## 9. Problemas comuns

| Sintoma | Causa provável | Solução |
|---|---|---|
| `Falha no login IMAP` | Senha normal em vez de senha de app, 2FA desligado ou IMAP desativado | Refazer os passos 1.1 a 1.4; usar a senha de 16 caracteres sem espaços |
| `Telegram HTTP 400 chat not found` | Chat_id errado ou bot nunca recebeu mensagem | Enviar `/start` ao bot e rodar `--discover-chat` de novo |
| `Telegram HTTP 403` | Bot bloqueado pelo usuário | Desbloquear o bot no Telegram |
| `HTTP 429` no Gemini | Cota gratuita atingida | Aguardar ou usar `"ai": { "enabled": false }` (regras locais) |
| `HTTP 404 model not found` | Modelo indisponível para a sua conta | Trocar `"model"` no `config.json` por outro modelo do AI Studio (ex.: `gemini-2.0-flash`) |
| Acesso negado ao criar a tarefa | Permissão do Windows | Abrir o PowerShell como administrador e rodar o instalador de novo |
| Tarefa não executa | PC desligado, usuário deslogado ou tarefa desabilitada | Verificar no Agendador de Tarefas e nos logs em `logs\` |
| Nenhum alerta | Nada pontuou >= 7 | Rodar `--now --dry-run` e ajustar palavras/remetentes prioritários |

Os logs ficam em `logs\alerta-AAAA-MM-DD.log`.

## 10. Pausar, remover ou resetar

Pausar temporariamente:

```powershell
Disable-ScheduledTask -TaskName "AlertaEmail-08h00"
Disable-ScheduledTask -TaskName "AlertaEmail-15h00"
```

Reativar: troque `Disable` por `Enable`.

Remover as tarefas:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall_task.ps1
```

Resetar o histórico (fará os emails dos últimos dias serem reavaliados):

```powershell
Remove-Item state\alerta.db
```

## 11. Segurança

- O `.env` contém uma senha de app com acesso à sua caixa. Não envie esse
  arquivo para ninguém nem suba para repositórios.
- Para revogar o acesso, apague a senha de app em
  https://myaccount.google.com/apppasswords.
- O corpo dos emails é enviado ao Gemini para classificação. Se isso não for
  aceitável, desligue a IA no `config.json`.
- O bot do Telegram só aceita mensagens do chat configurado; ninguém mais
  recebe seus alertas.

## 12. Documentação técnica

- [README.md](README.md) — visão geral e comandos
- [docs/ARQUITETURA.md](docs/ARQUITETURA.md) — como o código funciona por dentro
- [docs/CONFIGURACAO.md](docs/CONFIGURACAO.md) — todas as opções do `config.json`
- [docs/DEPLOY.md](docs/DEPLOY.md) — produção no Windows e migração para VPS
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — erros comuns
- [docs/SEGURANCA.md](docs/SEGURANCA.md) — privacidade e rotação de credenciais
