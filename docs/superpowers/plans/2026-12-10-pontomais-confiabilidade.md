# Pontomais: confiabilidade e acompanhamento

Plano curto para as quatro melhorias já aprovadas pelo owner. Implementação no plugin Python/Luau existente; sem mudar a identidade visual nem a estrutura de rolagem do painel.

1. **Offline:** testar falha de rede com snapshot de hoje e de ontem; conservar apenas o snapshot completo de hoje, mostrar sincronização e dados desatualizados, manter histórico salvo, atualizar ao reconectar e avançar estimativa local apenas com batida aberta. Em par fechado, `~` só quando a saída final for confirmada pela agenda de hoje.
2. **Resumo do período:** testar mistura de dias oficiais, pendentes e dados parciais; somar cada campo apenas de totais processados válidos, exibir contagens e contribuição somente quando semanticamente segura. Usar os GETs já feitos e o cache de intervalo.
3. **Evolução do banco:** testar retenção, permissão e pontos espaçados; persistir apenas snapshots oficiais com data/hora e saldo acumulado, limitar tamanho, mostrar pontos reais com lacunas, sem interpolação.
4. **Lembretes:** testar horários confirmados, batidas reais, dia sem escala, fim de semana e reinício; configurar habilitação e antecedência/atraso, deduplicar em disco por dia/evento e enviar notificação desktop via infraestrutura nativa do Noctalia somente após evidência suficiente.
5. Rodar suíte Python/Luau e `noctalia plugins lint`; validar sem expor dados pessoais; revisar diff; publicar por fast-forward e conferir fonte e materialização.
