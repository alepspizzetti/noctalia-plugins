# Pontomais: barra e engrenagem

- Conferir `git status`, `origin/master`, API 60 e preferências efetivas; guardar cópia exata dos arquivos persistentes antes da migração.
- Reproduzir com fixtures sintéticas a barra alterada antes e durante o almoço, mantendo casos de pausa curta, longa, sem períodos e offline.
- Manter a barra em `jornada - trabalhado`; somar a pausa planejada restante somente à saída prevista.
- Declarar lembretes, antecedência, atraso, sincronização e idioma em `[[setting]]`, pois a engrenagem do Noctalia lê esse escopo.
- Remover os controles de preferências do painel de credenciais; passar os valores nativos ao cálculo e traduzir widget e painéis conforme a opção de idioma.
- Rodar a suíte e `noctalia plugins lint`, migrar os quatro valores efetivos para `settings.toml` e conferir a materialização após publicar por fast-forward.
- Alertas personalizados ficam para outro item, após o esclarecimento do owner.
