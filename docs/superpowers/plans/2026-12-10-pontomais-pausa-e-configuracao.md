# Pontomais: pausa e configuração no painel

- Confirmar `origin/master`, worktree, materialização e configuração efetiva antes de alterar dados do usuário.
- Reproduzir com dados sintéticos a saída errada antes, durante e depois da pausa, inclusive pausas reais curtas e longas.
- Calcular trabalho restante pelas batidas e tempo até a saída somando somente lacunas planejadas ainda não cumpridas.
- Rodar o cálculo local por minuto com cache; consultar a API conforme intervalo de 5 a 60 minutos, com retry limitado.
- Expor lembretes e sincronização no painel nativo, persistir preferências validadas com escrita atômica e permissões 0700/0600.
- Cobrir offline, ausência de períodos, reinício, limites e deduplicação; rodar suíte e `noctalia plugins lint`.
- Fazer backup da configuração real, migrar somente preferências não sensíveis, publicar fast-forward e atualizar a fonte.
