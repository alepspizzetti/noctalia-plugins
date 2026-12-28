# Pontomais

Widget de barra que mostra quanto falta para fechar a jornada de hoje no Pontomais. A API usada é a do app web, não a oficial, então pode mudar sem aviso.

## Plugin

| Campo | Valor |
| --- | --- |
| ID | `alepspizzetti/pontomais` |
| Widget de barra | `alepspizzetti/pontomais:pontomais` |
| Painel | `alepspizzetti/pontomais:credenciais` (clique direito no widget) |
| Plugin API | `60` (Noctalia 5.7.0 ou superior) |

## Requisitos

- `python3` (só biblioteca padrão).
- `libsecret` (comando `secret-tool`) e um keyring ativo, como o gnome-keyring.
- CPF e senha do Pontomais guardados no keyring (pelo painel do plugin ou por `secret-tool`, abaixo).

## Credenciais

CPF e senha ficam só no keyring (esquema `service pontomais attribute cpf` e `attribute password`). Nunca em arquivo de configuração, log ou notificação.

### Pelo painel (fluxo principal)

1. Clique com o **botão direito** no widget.
2. Digite o CPF e a senha e clique em **Salvar**.
3. O plugin grava no keyring, descarta a sessão e o cache de login, força uma atualização e mostra no painel se o login deu certo ou o erro.

Se já existir credencial, o painel mostra **Cadastrado**, sem exibir o valor. Digitar um novo valor troca a credencial, e **Apagar** remove CPF, senha e a sessão guardada. Os campos são limpos depois de salvar e ao fechar o painel.

O valor passa pela linha de comando do `pontomais.py` por um instante (o `runAsync` não tem stdin), então fica visível em `ps` por esse tempo. O script grava no keyring por stdin, nunca por argumento do `secret-tool`.

### Pelo terminal (alternativa)

Cada comando pede o valor no terminal:

```sh
secret-tool store --label="Pontomais CPF" service pontomais attribute cpf
secret-tool store --label="Pontomais senha" service pontomais attribute password
```

Depois de trocar por aqui, abra o resumo pelo botão esquerdo e clique em **Atualizar** para ignorar o cache e o bloqueio de 5 minutos depois de um login recusado.

O script também guarda a sessão (token) em `$XDG_CACHE_HOME/noctalia-pontomais/estado.json` (`~/.cache/...` se a variável não existir), com permissão `0600`, junto com as batidas de hoje. Apagar a pasta é seguro: o próximo ciclo faz login de novo.

## Instalação

Duas opções. Em ambas, rode a partir da raiz deste repositório.

**Fonte `path`** (todos os plugins do repositório):

```sh
noctalia msg plugins source add pontomais-dev path "$PWD"
```

**Link simbólico** (só este plugin):

```sh
mkdir -p "${XDG_DATA_HOME:-$HOME/.local/share}/noctalia/plugins"
ln -s "$PWD/pontomais" "${XDG_DATA_HOME:-$HOME/.local/share}/noctalia/plugins/pontomais"
```

## Ativação

```sh
noctalia msg plugins enable alepspizzetti/pontomais
```

Depois adicione o widget à barra pelo seletor de widgets das configurações do Noctalia, ou à mão no `config.toml`:

```toml
[widget.pontomais]
type = "alepspizzetti/pontomais:pontomais"
```

E inclua `pontomais` na lista de widgets da barra (`start`, `center` ou `end`).

## Uso

- **Barra:** tempo que falta para fechar a jornada, como `2h14`. A cor fica amarela quando a estimativa local está entre 10 minutos restantes e 10 minutos excedentes, incluindo `+0h00`. Acima de 10 minutos excedentes fica verde, como `+0h11`; com mais de 10 minutos restantes mantém a cor normal. A cor não indica que o Pontomais já processou hora extra ou falta.
- **`--`:** nenhuma batida hoje.
- **`!` em cor de destaque:** credenciais não cadastradas. O tooltip pede o clique direito para configurar.
- **`!` em vermelho:** erro de login ou rede. A mensagem aparece no tooltip.
- **Tooltip:** situação, restante ou excedente, saída prevista, saldo acumulado do banco e, no máximo, um alerta. Fica compacto mesmo quando há muitos períodos e batidas.
- **Clique esquerdo:** abre o painel de resumo perto do widget. O botão **Atualizar** nesse painel ignora o cache e consulta o Pontomais na hora.
- **Clique direito:** abre o painel de credenciais.
- **Abrir Pontomais:** abre o site oficial no navegador, sem registrar ponto pelo plugin.
- **Simulador:** com entrada aberta e dados atualizados, estima o saldo do dia para uma saída informada ou a saída para uma meta de minutos extras. A estimativa considera toda a pausa restante prevista, inclusive se a saída informada for anterior à pausa, e não é um valor oficial.
- **Previsão de compensação:** divide o saldo oficial negativo pela meta de minutos extras por dia e arredonda para cima. O resultado em dias úteis não considera feriados, ausências nem alterações futuras do saldo.
- **Saúde da integração:** o widget notifica ao detectar erro ou dados offline por pelo menos 30 minutos. O aviso é repetido somente quando a condição muda ou o widget é reiniciado.

A barra recalcula a cada 60 segundos com as batidas em cache. As batidas, a jornada de hoje, os totais e o banco de horas são consultados a cada 5 a 60 minutos, conforme a opção na engrenagem do plugin, ou ao usar **Atualizar**. O histórico de 7 dias é consultado a cada 30 minutos, pois usa um GET para as batidas e até 6 GETs para os dados de cada data anterior. Entre consultas, a estimativa da barra continua mudando minuto a minuto sem rede.

O painel tem rolagem e mostra o resumo de hoje, cada período previsto e todas as batidas reais em ordem, cada uma identificada como entrada ou saída. A estimativa local fica separada dos totais oficiais, saldo acumulado do banco e alertas. O gráfico e o histórico usam o mesmo seletor: 7 dias por padrão, últimos 30 dias ou intervalo personalizado com início e fim no formato `AAAA-MM-DD`. O personalizado aceita de 1 a 30 dias e termina, no máximo, hoje. Sábado e domingo são marcados como fim de semana, mesmo sem batidas; quando houve trabalho nesses dias, as batidas e os totais continuam visíveis.

O gráfico usa duas barras por data, **Trabalhado oficial** e **Previsto**, com escala comum indicada no topo. O trabalhado só entra quando o Pontomais processou o dia e informou horas regulares e extras válidas; o previsto só entra quando a jornada do próprio dia foi validada. Ausência de dados ou processamento pendente aparece como **sem dados**, sem barra. As batidas continuam visíveis mesmo nesses dias. A consulta de batidas aceita um intervalo, mas os totais e a jornada usam um endpoint por dia. Por isso, 30 dias ou um intervalo personalizado são carregados somente ao selecionar o período, com cache de 30 minutos por intervalo (até três intervalos). **Atualizar** força os dados de hoje, mas respeita esse cache para o histórico, pois uma consulta de 30 dias pode exigir até 29 GETs diários.

## Cálculo

- **Trabalhado:** soma dos pares entrada/saída. Se o último par estiver aberto, conta até agora.
- **Jornada:** consulta o dia atual em `GET /api/time_card_control/current/work_days/AAAA-MM-DD`. Usa `work_day.shift_time` em segundos, conferido com a soma de `shift_day.periods` quando presente. Se o dia ou a duração não vierem de forma confiável, usa a configuração `jornada` e mostra `configurada (fallback)` como origem. A jornada em cache só vale para a mesma data.
- **Restante:** jornada menos trabalhado. Se der negativo, vira excedente (`+`).
- **Banco de horas:** lê `employee.time_balance` em `GET /api/employees/current`, em segundos, com sinal positivo ou negativo. É o saldo acumulado informado pelo Pontomais, separado do excedente de hoje. Se não vier um valor válido ou a consulta falhar, o tooltip e o painel mostram `indisponível`.
- **Offline:** se a consulta falhar, o último snapshot completo de hoje mantém as batidas e a estimativa local. O painel e o hover mostram que os dados estão desatualizados e a hora da última sincronização. A estimativa avança enquanto há entrada sem saída; o saldo acumulado e os totais oficiais ficam indisponíveis até reconectar. O histórico salvo continua visível, identificado como desatualizado. Snapshot de outro dia não é usado. O prefixo `~` aparece somente quando a última batida fechou o último período confirmado e a jornada foi cumprida; uma pausa de almoço não encerra o expediente.
- **Resumo do período:** soma os campos oficiais dos dias com status `Processada` no período selecionado. Mostra dias processados e pendentes/sem dados. Se algum dia processado não tiver um campo válido, a soma desse campo fica indisponível. O banco do dia é contribuição, não saldo acumulado. Usa os mesmos GETs diários e o cache de 30 minutos do histórico.
- **Evolução do banco:** guarda somente saldos oficiais obtidos de `/api/employees/current`, com data e hora locais. Mantém o último snapshot de cada dia, até 30 pontos e 90 dias, no cache privado (`0700` no diretório, `0600` no arquivo). O painel mostra até oito pontos recentes e indica lacunas entre datas; não reconstrói o saldo anterior ao primeiro snapshot.
- **Lembretes:** a engrenagem do plugin pode habilitar notificações internas do Noctalia. A entrada é lembrada até 15 minutos antes do horário confirmado (5 por padrão); a saída, até 30 minutos depois (10 por padrão), somente quando a batida correspondente não chegou. Não há lembrete sem períodos válidos de hoje, inclusive fim de semana ou dia sem escala. Cada evento é enviado uma vez por dia, mesmo após reiniciar o plugin; offline não gera aviso.
- **Regras de alerta:** abra **Regras de alerta** no topo do painel de resumo. Cada regra permite escolher o gatilho (saldo oficial do banco abaixo/igual ou acima/igual a um limite; entrada ou saída ausente após o horário planejado), o valor e a ação (notificação do desktop ou aviso persistente no resumo). É possível criar, editar, ativar, desativar e remover até 12 regras. O banco só dispara com saldo oficial recém-consultado e rearma quando a condição deixa de valer. Batidas exigem escala confirmada e não disparam offline. Notificações de batida compartilham a deduplicação diária com os lembretes padrão. Avisos persistentes podem ser dispensados no resumo. Nenhuma ação registra ponto. As regras textuais antigas são migradas sem descartar itens; as inválidas ficam desativadas para revisão. Os avisos não incluem saldo nem horário pessoal.
- **Previsto x realizado:** mostra os períodos de `work_day.shift_day.periods` somente quando a data e todos os horários são válidos. Se `work_day` ou `periods` vier nulo, mostra somente as batidas reais, sem inventar período.
- **Totais oficiais:** mostra `regular_time`, `extra_time`, `missing_time` e `time_balance` do `work_day` somente quando `process_status.name` é `Processada`. Enquanto o dia não está processado, mostra `aguardando processamento`; se a consulta ou o campo falhar, mostra `indisponível`. A contribuição ao banco do dia é diferente do saldo acumulado em `employee.time_balance` e da estimativa de excedente da barra.
- **Alertas:** uma batida de saída ainda aberta gera aviso de possível esquecimento somente 90 minutos após a última saída planejada. Ocorrências e espelhos pendentes são avisados somente quando `GET /api/employees/statuses/{id}` retorna `occurrences` ou `unsigned_closing_mirrors_count` como inteiros positivos; a ausência de campo ou erro de consulta não gera aviso.
- **Histórico:** `GET /api/time_cards/work_days/current` com recorte do período selecionado fornece batidas por data; os totais e a jornada vêm do `GET /api/time_card_control/current/work_days/AAAA-MM-DD` de cada dia anterior. Um dia sem processamento não recebe totais estimados nem barra de trabalho no gráfico.
- **Saída prevista:** soma o trabalho restante e somente a pausa futura ou restante dos períodos confirmados pelo Pontomais. Depois da batida de retorno, a pausa real já está refletida nas horas trabalhadas e não é somada novamente. Sem períodos confiáveis, assume que o trabalho restante começa agora.
- Depois de cumprir a jornada, a saída prevista deixa de ser exibida.

Não existe almoço fixo configurado: o cálculo usa somente os períodos confirmados para hoje.

## Configurações

A jornada de fallback continua nas configurações do widget. Em **Configurações → Plugins → Pontomais → Configure**, ficam os lembretes, a antecedência da entrada (0 a 15 minutos), o atraso da saída (0 a 30 minutos), a sincronização com a API (5 a 60 minutos) e o idioma (Sistema, Português ou Inglês). A engrenagem usa o idioma global do Noctalia. A opção Sistema usa o idioma efetivo do Noctalia; se ele não tiver tradução do plugin, usa Inglês. O widget passa esse idioma ao Python, então erros e notificações seguem a mesma escolha. O Noctalia salva as opções em `settings.toml`; o arquivo antigo `~/.config/noctalia-pontomais/preferencias.json` deixa de ser lido. Os padrões são lembretes desligados, regras vazias, 5 minutos de antecedência, 10 minutos de atraso e 5 minutos de sincronização. O clique direito continua exclusivo para credenciais.

## Depuração

O script roda sozinho no terminal e imprime o JSON que o widget consome:

```sh
python3 pontomais/pontomais.py
python3 pontomais/pontomais.py --jornada 8:00 --atualizar
python3 pontomais/pontomais.py status
```

| Opção | Descrição |
| --- | --- |
| `--jornada H:MM` | Fallback da jornada diária (padrão `8:48`). |
| `--atualizar` | Ignora o cache dos dados de hoje; o histórico mantém o TTL de 30 minutos. |
| `--dias 7` ou `--dias 30` | Período do histórico, com 7 dias como padrão. |
| `--inicio AAAA-MM-DD --fim AAAA-MM-DD` | Período personalizado de 1 a 30 dias, sem data futura. |
| `--ttl SEGUNDOS` | Validade das batidas em cache (padrão `300`). |
| `--idioma pt-BR` ou `--idioma en` | Idioma resolvido pelo Noctalia (padrão `pt-BR` ao executar o script sozinho). |
| `--somente-cache` | Recalcula sem consultar a rede. |

Ações (primeiro argumento, padrão `calcular`):

| Ação | Descrição |
| --- | --- |
| `calcular` | Imprime o resultado do dia. |
| `status` | Diz se CPF e senha existem no keyring, sem mostrar as credenciais. |
| `salvar --cpf=VALOR --senha=VALOR` | Grava no keyring, limpa sessão e cache e força uma atualização. Use `=` para valores que começam com `-`. |
| `apagar` | Remove CPF e senha do keyring e limpa a sessão e o cache. |

Em erro, o JSON vem com `"estado": "erro"` (ou `"sem_credenciais"`) e a mensagem em `erro`, e o código de saída é `1`. A senha nunca aparece na saída.

Testes do cálculo (sem rede):

```sh
python3 -I -m unittest discover -s pontomais -p 'test_*.py'
```

Validação do manifesto:

```sh
noctalia plugins lint pontomais
```

## Limitações

- API não oficial: se o Pontomais mudar o app web, o plugin pode quebrar.
- Login recusado não é repetido por 5 minutos (ou até um clique), para não bloquear a conta por tentativas seguidas.
- A barra considera as batidas do dia atual no horário local; o painel mostra também os últimos 7 dias.
- O aviso de batida esquecida é uma possibilidade, não uma inconsistência confirmada; jornadas flexíveis ou horas extras podem manter a batida aberta após a saída planejada.
- A jornada de uma data futura, como o dia 16, só pode ser confirmada quando o Pontomais materializar o `work_day` dessa data.
