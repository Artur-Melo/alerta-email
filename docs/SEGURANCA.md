# Segurança e privacidade

Este projeto lê emails pessoais. Vale entender exatamente o que sai da máquina e como proteger as credenciais.

---

## O que o programa acessa

| Recurso | Direção | Conteúdo |
|---|---|---|
| Gmail (IMAP SSL, porta 993) | Leitura | Cabeçalhos e corpo dos emails da janela de busca |
| Google Gemini (HTTPS 443) | Envio | Remetente, assunto, data e até 6.000 caracteres do corpo |
| Telegram Bot API (HTTPS 443) | Envio | Resumo gerado, remetente, assunto e link do Gmail |
| SQLite local | Local | IDs, assuntos, remetentes, scores e resumos |
| Logs locais | Local | Contadores, remetentes, assuntos e erros |

### O que **não** acontece

- Nenhum email é marcado como lido, movido, apagado ou respondido (`readonly=True` + `BODY.PEEK[]`).
- Nenhum anexo é aberto ou enviado a terceiros.
- Nenhuma porta é aberta no computador; todo tráfego é de saída.
- O programa não acessa contatos, calendário ou outros serviços Google.

### Para não enviar conteúdo ao Google

No `config.json`:

```json
"ai": { "enabled": false }
```

Nesse modo, a classificação é feita apenas por regras locais. O conteúdo ainda chega ao Telegram (seu próprio bot), mas não passa pelo Gemini.

---

## Onde ficam os segredos

| Segredo | Local | Versionado? |
|---|---|---|
| Senha de app do Gmail | `.env` | Não (`.gitignore`) |
| Chave do Gemini | `.env` | Não |
| Token do bot Telegram | `.env` | Não |
| `chat_id` | `.env` | Não |
| Endereço do Gmail | `config.json` | Sim (não é segredo) |
| Banco e logs | `state/`, `logs/` | Não |

Regras:

- Nunca cole `.env` em issue, chat, print ou repositório.
- Em servidor Linux: `chmod 600 .env`.
- Não use a mesma senha de app em vários projetos.

---

## Rotação de credenciais

Se alguma credencial foi exposta (print, chat, commit, backup sem senha), troque imediatamente.

### Senha de app do Gmail

1. Acesse [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).
2. **Revogue** a senha antiga ("Alerta Email").
3. Crie uma nova e atualize `GMAIL_APP_PASSWORD` no `.env`.
4. Rode `py run.py --doctor` para confirmar.

### Token do bot Telegram

1. Abra o `@BotFather`.
2. `/mybots` → selecione o bot → **API Token** → **Revoke current token**.
3. Atualize `TELEGRAM_BOT_TOKEN` no `.env`.
4. Rode `py run.py --test-telegram`.

### Chave do Gemini

1. Acesse [Google AI Studio](https://aistudio.google.com/apikey).
2. Revogue a chave antiga e crie outra.
3. Atualize `GEMINI_API_KEY` no `.env`.
4. Rode `py run.py --doctor`.

### Se o `.env` vazou em um repositório

1. Troque **todas** as credenciais acima.
2. Remova o arquivo do histórico do Git (`git filter-repo` ou BFG) — remover só no commit mais recente não basta.
3. Considere o conteúdo vazado como comprometido mesmo que o repositório seja privado.

---

## Boas práticas no Git

O `.gitignore` já cobre:

```text
.env
state/
logs/
__pycache__/
*.pyc
```

Antes do primeiro push, confirme:

```powershell
git status --short
git grep -n -i -E "password|token|api[_-]?key|secret" -- . ":!.env.example"
```

Verifique também se `config.json` não contém nada sensível além do endereço de email.

---

## Acesso ao Gmail

- A senha de app concede acesso total à conta, não só leitura. O modo somente leitura é garantido pelo código (`client.select(..., readonly=True)` e `BODY.PEEK[]`), não por permissão do Google.
- Se quiser reduzir o escopo, crie uma conta secundária que receba os alertas de vaga por encaminhamento e monitore apenas essa conta.
- Mantenha a verificação em 2 etapas ativa; sem ela o Google não permite senhas de app.

---

## Dados no Gemini

- O conteúdo é enviado por HTTPS para `generativelanguage.googleapis.com`.
- O projeto usa a API gratuita do Google AI Studio; políticas de retenção e uso para treinamento seguem os termos do Google.
- Não envie dados sensíveis: o recorte é limitado a 6.000 caracteres e o objetivo é apenas classificar vagas.
- Em caso de dúvida ou exigência de LGPD, use `ai.enabled = false`.

---

## Dados no Telegram

- A mensagem vai para o seu próprio `chat_id`, via Bot API oficial.
- O link "Abrir no Gmail" contém apenas o `Message-ID` na URL, não o conteúdo do email.
- O histórico fica no aplicativo do Telegram conforme as configurações da sua conta.

---

## Banco e logs locais

- O SQLite guarda assuntos, remetentes e resumos. Em um computador compartilhado, proteja a pasta do projeto.
- Logs diários são mantidos por 14 dias e removidos automaticamente.
- Faça backup do banco com o programa parado (ver [DEPLOY.md](DEPLOY.md#backup)).
- Se for migrar para uma VPS, o banco contém histórico de emails; trate o arquivo como dado pessoal.

---

## Checklist de segurança

- [ ] Verificação em 2 etapas ativa no Gmail
- [ ] Senha de app exclusiva para este projeto
- [ ] `.env` fora do Git e com permissão restrita
- [ ] Token do bot e chave do Gemini exclusivos
- [ ] Repositório sem segredos no histórico
- [ ] Backup do banco em local protegido
- [ ] `ai.enabled = false` se não quiser conteúdo no Gemini
- [ ] Credenciais rotacionadas após qualquer exposição
