# Deploy e operação

Guia para colocar o projeto em produção no **Windows** (modo atual) e para migrar para uma **VPS Linux** no futuro.

---

## Requisitos

| Item | Mínimo | Observação |
|---|---|---|
| Python | 3.11+ | Apenas biblioteca padrão; `truststore` é opcional |
| Sistema | Windows 10/11 ou Linux | Testado em Windows com Python 3.15 |
| Rede | saída 993 (IMAP), 443 (HTTPS), DNS | Nenhuma porta de entrada é necessária |
| Memória | ~100 MB | Roda junto com outros serviços pequenos |
| Disco | ~50 MB + banco | O banco cresce poucos KB por execução |

---

## Windows (modo atual)

### 1. Preparar o ambiente

```powershell
cd "D:\OPEN CODE PROJETOS\IA USO GERAL\alerta-email"
py --version
py -m pip install truststore   # opcional, recomendado para TLS
```

### 2. Configurar credenciais

Siga o [SETUP.md](../SETUP.md) para criar a senha de app do Gmail, a chave do Gemini e o bot do Telegram. Depois valide:

```powershell
py run.py --doctor
```

Saída esperada:

```text
[OK]    IMAP: conta • pasta [Gmail]/Todos os e-mails • N mensagens
[OK]    Gemini: chave válida • N modelos disponíveis
[OK]    Telegram: bot @seu_bot
```

### 3. Testar sem enviar

```powershell
py run.py --dry-run --fixtures fixtures\sample_emails.json --offline
py run.py --now --dry-run
```

### 4. Testar o envio

```powershell
py run.py --test-telegram
```

### 5. Registrar as tarefas

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
```

Cria `AlertaEmail-08h00` e `AlertaEmail-15h00` com:

- execução via `pyw.exe` (sem janela);
- `StartWhenAvailable` (roda atrasado se o PC estava desligado);
- `AllowStartIfOnBatteries` e `DontStopIfGoingOnBatteries`;
- limite de 20 minutos e `MultipleInstances = IgnoreNew`.

Verificar:

```powershell
Get-ScheduledTask -TaskName 'AlertaEmail-*'
Start-ScheduledTask -TaskName 'AlertaEmail-08h00'
```

### Comportamento do Agendador

| Situação | O que acontece |
|---|---|
| PC ligado e usuário logado | Roda no horário |
| Tela bloqueada | Roda normalmente |
| Usuário deslogado | **Não roda** (`LogonType = Interactive`) |
| PC desligado no horário | Roda ao ligar/logar (`StartWhenAvailable`) |
| PC dormindo | Roda ao acordar (não há `WakeToRun`) |
| Vários dias desligado | Só alcança emails dentro de `lookback_days` |

---

## VPS Linux

O projeto é independente da plataforma: não usa nada específico do Windows. A única diferença é o agendador (`systemd timer` ou `cron`).

### Dimensionamento

Um servidor de **1 vCPU / 1 GB RAM / 10 GB** já é suficiente. O consumo real fica em torno de 100 MB durante a execução e quase zero em repouso.

### 1. Preparar o servidor (Ubuntu/Debian)

```bash
sudo apt update
sudo apt install -y python3 python3-venv rsync
sudo timedatectl set-timezone America/Sao_Paulo
```

### 2. Copiar o projeto

Do seu PC Windows:

```powershell
scp -r "D:\OPEN CODE PROJETOS\IA USO GERAL\alerta-email" usuario@IP:/home/usuario/
```

Ou, se o código já estiver num repositório Git:

```bash
git clone <url-do-repositorio> ~/alerta-email
```

### 3. Recriar o `.env`

```bash
cd ~/alerta-email
cp .env.example .env
nano .env
chmod 600 .env
```

### 4. Configurar o modelo e a conta

Edite `config.json` com o endereço do Gmail. Se for outra conta, ajuste `gmail.address`.

### 5. Validar

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install truststore   # opcional
python run.py --doctor
python run.py --now --dry-run
python run.py --test-telegram
```

### 6. Agendar com systemd

Crie o serviço `alerta-email.service`:

```ini
[Unit]
Description=Alerta de Email - triagem de vagas em Direito
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=usuario
WorkingDirectory=/home/usuario/alerta-email
EnvironmentFile=/home/usuario/alerta-email/.env
Environment=TZ=America/Sao_Paulo
ExecStart=/home/usuario/alerta-email/.venv/bin/python /home/usuario/alerta-email/run.py
TimeoutStartSec=20min
```

Crie o timer `alerta-email.timer`:

```ini
[Unit]
Description=Executa o Alerta de Email as 08:00 e 15:00

[Timer]
OnCalendar=*-*-* 08:00:00
OnCalendar=*-*-* 15:00:00
Persistent=true
Unit=alerta-email.service

[Install]
WantedBy=timers.target
```

Instale e ative:

```bash
sudo cp alerta-email.service /etc/systemd/system/
sudo cp alerta-email.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now alerta-email.timer
systemctl list-timers | grep alerta
```

Teste manualmente:

```bash
sudo systemctl start alerta-email.service
journalctl -u alerta-email.service -n 50 --no-pager
```

`Persistent=true` cobre o caso de servidor desligado no horário, equivalente ao `StartWhenAvailable` do Windows.

### Alternativa com cron

```cron
0 8,15 * * * cd /home/usuario/alerta-email && TZ=America/Sao_Paulo .venv/bin/python run.py >> logs/cron.log 2>&1
```

---

## Migrar o histórico do Windows para a VPS

O banco guarda deduplicação, fila e `last_run`. Copiá-lo evita reenviar vagas antigas.

```powershell
# No Windows — copie com o programa parado
scp "D:\OPEN CODE PROJETOS\IA USO GERAL\alerta-email\state\alerta.db" usuario@IP:/home/usuario/alerta-email/state/
```

Se o banco estiver em modo WAL, copie também `alerta.db-wal` e `alerta.db-shm`, ou gere um backup consistente:

```powershell
py -c "import sqlite3; s=sqlite3.connect(r'state/alerta.db'); d=sqlite3.connect(r'state/alerta-backup.db'); s.backup(d); d.close(); s.close()"
```

Na VPS, mantenha `state/` e `logs/` com permissão do usuário do serviço.

---

## Docker (opcional)

Se preferir isolar o processo:

```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir truststore
CMD ["python", "run.py"]
```

`docker-compose.yml`:

```yaml
services:
  alerta:
    build: .
    env_file: .env
    volumes:
      - ./state:/app/state
      - ./logs:/app/logs
      - ./config.json:/app/config.json:ro
    restart: "no"
```

Agende com o cron do host:

```cron
0 8,15 * * * cd /opt/alerta-email && TZ=America/Sao_Paulo docker compose run --rm alerta
```

---

## Atualizar o projeto

1. Pare o agendador (ou desative o timer).
2. Faça backup de `config.json`, `.env` e `state/alerta.db`.
3. Atualize o código.
4. Rode `py -m unittest discover -s tests -v`.
5. Rode `py run.py --doctor` e `py run.py --now --dry-run`.
6. Reative o agendador.

## Backup

Itens que valem backup:

| Item | Contém segredo? | Frequência |
|---|---|---|
| `config.json` | Não | A cada alteração |
| `.env` | **Sim** | A cada alteração, em local seguro |
| `state/alerta.db` | Histórico de assuntos/remetentes | Semanal |
| `logs/` | Assuntos de emails | Opcional |

---

## Checklist de produção

- [ ] `py run.py --doctor` sem pendências
- [ ] `py run.py --test-telegram` recebido no celular
- [ ] `py run.py --now --dry-run` mostra resultados coerentes
- [ ] Tarefas/timer ativos e com horário correto
- [ ] `.env` fora do Git e com permissão restrita
- [ ] Backup do banco e das configurações
- [ ] Alerta de orçamento configurado no provedor de nuvem (se VPS)
