# Alertas personalizados do Pontomais

> Plano curto para implementar após d9bd1ab.

- [x] Declarar `alertas` como `string_list` na engrenagem, vazio por padrão, com exemplos `banco <= -02:00`, `banco >= +03:00`, `entrada +5m`, `saida +10m` em pt-BR/en. Enviar a lista ao Python em JSON, sem executar texto.
- [x] Criar testes que falhem para gramática, limites, lista vazia, duplicatas, edição/remoção, limiares e igualdade, latch persistente e rearme, batidas presentes, agenda ausente/offline e coexistência com os lembretes padrão.
- [x] Validar e normalizar no backend. Avaliar banco somente após consulta nova que retornou saldo oficial; manter latch no cache privado. Para batidas, reutilizar o marcador por evento/dia dos lembretes padrão.
- [ ] Rodar unittest e `noctalia plugins lint pontomais`, conferir a cópia materializada, publicar por fast-forward em master e atualizar a fonte do Noctalia.
