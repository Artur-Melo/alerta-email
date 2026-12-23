# Changelog

Todas as mudanças relevantes deste projeto. Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [1.0.0] — 2026-12-07

### Adicionado

- Triagem automática de emails do Gmail via IMAP (somente leitura) com senha de app.
- Pré-filtro local de ruído e prioridade por remetente, domínio e palavra-chave.
- Classificação com Google Gemini (`gemini-3.5-flash-lite`) usando JSON Schema e rubrica focada em estágio/vagas de Direito.
- Fallback heurístico local quando a IA está desligada, sem chave, em `--offline` ou indisponível (429/5xx/rede).
- Resumo diário no Telegram agrupado por categoria, com **Estágio primeiro**, marcador 🔥 para urgente e link "Abrir no Gmail".
- Leitura da caixa de entrada **e** de emails arquivados/etiquetados via `X-GM-RAW` na pasta `\All`, com descoberta automática do nome da pasta.
- Aviso opcional "Nenhuma vaga ou estágio novo" quando a checagem não encontra nada.
- Deduplicação por `Message-ID`, fila de pendências e histórico de execuções em SQLite local.
- Fila de reenvio: itens que falham no Telegram são enviados na próxima execução.
- CLI com `--doctor`, `--discover-chat`, `--test-telegram`, `--now`, `--dry-run`, `--fixtures`, `--offline`, `--max-emails` e `--verbose`.
- Instalador e removedor de tarefas do Agendador do Windows (`08:00` e `15:00`).
- Suporte a `truststore` para a cadeia de certificados TLS do Windows.
- Logs diários com rotação automática de 14 dias.
- Suíte de testes com `unittest` cobrindo regras, configuração, busca IMAP, formatação e pipeline.
- Documentação completa: README, SETUP, arquitetura, configuração, deploy, troubleshooting e segurança.
