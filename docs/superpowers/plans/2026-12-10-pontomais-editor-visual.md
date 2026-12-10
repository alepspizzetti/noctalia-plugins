# Editor visual de alertas do Pontomais

- [x] Confirmar que o `plugin_api = 60` aceita `ui.select`, `ui.input`, `ui.toggle` e painel declarativo. O editor fica no topo do resumo, pois a engrenagem nativa não monta campos condicionais.
- [x] Fazer backup exato do `settings.toml` e de `preferencias.json` antes da migração. Regras antigas passam para `alertas.json`; item inválido fica preservado e desativado para revisão.
- [x] Testar CRUD, migração, gatilhos, duas ações, deduplicação, offline, erro e reinício antes de implementar. A ação de painel persiste um aviso dispensável no resumo; a outra envia notificação do desktop.
- [x] Validar suíte Python/Lua, `noctalia plugins lint`, JSON das traduções e `git diff --check`.
- [x] Publicar por fast-forward em `master`, atualizar a fonte `alepspizzetti-plugins` e conferir a cópia materializada.

Não houve inspeção da tela do owner. A validação visual fica pendente no ambiente dele.
