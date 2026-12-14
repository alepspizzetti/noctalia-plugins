# Arquitetura

## Componentes

- `catalog.toml` na raiz do repositório: catálogo da fonte Noctalia que distribui o plugin.
- `mousepulse/plugin.toml`: identidade, dependências e entradas do plugin.
- `mousepulse/service.luau`: inicia o monitor Python por `noctalia.runStream`; o ciclo de vida do processo é controlado pelo Noctalia.
- `mousepulse/widget.luau`: acesso ao painel pela barra, quando o widget é adicionado.
- `mousepulse/panel.luau`: editor de regras e teste de vibração; chama o Python com argumentos separados.
- `mousepulse/mousepulse.py`: persistência, validação, monitor de notificações e comunicação HID++.

## Fluxo de uma notificação

1. A entrada de serviço abre um processo Python associado ao plugin.
2. O processo usa Gio e `BecomeMonitor` no D-Bus da sessão para observar chamadas `org.freedesktop.Notifications.Notify`.
3. Aplicativo, título e corpo entram em uma fila limitada a 20 eventos. Eventos que chegam com a fila cheia são descartados.
4. Uma thread registra o nome do aplicativo detectado e percorre as regras em ordem. Uma regra nova compara o nome completo; uma regra antiga mantém a busca por trecho até que um aplicativo seja escolhido na lista. Quando há texto adicional, o título ou o corpo deve contê-lo. As comparações ignoram maiúsculas e minúsculas.
5. A primeira regra ativa correspondente seleciona o padrão. Após uma reprodução bem-sucedida, chamadas seguintes são limitadas por um intervalo mínimo global de um segundo.
6. O serviço localiza o MX Master 4 Bluetooth no sysfs, abre o `hidraw`, consulta a feature HID++ `0x19B0` e envia o comando. O arquivo é fechado após a sequência.

O filtro consome a cópia de `Notify` entregue ao monitor para impedir que o Gio tente respondê-la. O aplicativo que exibe as notificações continua recebendo a chamada original.

O reconhecimento da chamada D-Bus não comprova que uma notificação foi exibida: o monitor não consulta filtros de visualização nem o estado Não Perturbe. A captura não inclui necessariamente notificações internas do Noctalia ou aquelas que não usam essa interface.

## Persistência e privacidade

As regras ficam em `$XDG_DATA_HOME/mousepulse/rules.json`, ou `~/.local/share/mousepulse/rules.json` quando a variável não está definida. A gravação usa um arquivo temporário e substituição. O conteúdo das notificações é processado em memória e não é salvo pelo MousePulse; os erros do serviço não devem incluir título ou corpo.

O arquivo `apps.json`, no mesmo diretório, guarda até 200 nomes distintos observados pelo serviço. O painel lê essa lista ao abrir o editor de uma regra e ao clicar em **Atualizar lista**.

## Dispositivo

A identificação atual usa o HID Bluetooth `0005:0000046D:0000B042`; não há implementação de descoberta por receptor Bolt. Os padrões apresentados são IDs 2, 3, 4 e 5. A intensidade é uma configuração global do dispositivo e o plugin não a modifica. O comando de teste Bluetooth foi confirmado no mouse e um teste pontual com OpenLogi ativo teve sucesso; isso não comprova ausência de conflitos em uso prolongado.
