# MousePulse

Plugin do Noctalia que faz o Logitech MX Master 4 vibrar quando uma notificação corresponde a uma regra. O monitor roda como parte do plugin; as regras são configuradas em um painel do Noctalia.

## O que faz

- Lista aplicativos identificados nas notificações e permite filtrar por aplicativo e, opcionalmente, por texto do título ou da mensagem.
- Oferece quatro padrões de vibração, com teste, repetições e intervalo configuráveis.
- Permite criar, editar, pausar e excluir regras. Nenhuma regra é criada por padrão.
- Mantém as regras locais e não salva o conteúdo das notificações recebidas.

A primeira regra ativa correspondente determina a vibração. O monitor observa notificações enviadas por `org.freedesktop.Notifications.Notify`: notificações internas do Noctalia e outros mecanismos podem não ser capturados. O modo Não Perturbe não impede a vibração.

## Requisitos

- Noctalia 5.7 com plugin API 60.
- Logitech MX Master 4 conectado por Bluetooth e acesso de leitura e escrita ao dispositivo `hidraw`.
- Python 3, PyGObject (`gi` / Gio) e D-Bus de sessão.

O receptor Bolt não foi implementado. A intensidade global do mouse não é alterada. O uso simultâneo com OpenLogi funcionou em testes pontuais; a convivência prolongada ainda precisa ser validada.

## Instalação

Adicione a fonte se ela ainda não estiver no Noctalia e habilite o plugin:

```sh
noctalia msg plugins source add alepspizzetti-plugins git https://github.com/alepspizzetti/noctalia-plugins
noctalia msg plugins enable alepspizzetti/mousepulse
```

Se a fonte já estiver cadastrada, atualize-a com `noctalia msg plugins update alepspizzetti-plugins` antes de habilitar.

## Instalação para desenvolvimento

Na raiz do projeto, use o caminho absoluto da sua cópia:

```sh
noctalia msg plugins source add mousepulse-dev path "$PWD"
noctalia msg plugins enable alepspizzetti/mousepulse
```

Para abrir a configuração:

```sh
noctalia msg panel-open alepspizzetti/mousepulse:regras
```

Também é possível adicionar o widget MousePulse à barra e abrir o painel por ele. Em **Nova regra**, selecione um aplicativo detectado e use **Testar vibração** antes de salvar. Se o aplicativo ainda não aparecer, receba uma notificação dele e clique em **Atualizar lista**.

## Desenvolvimento

Na raiz do repositório:

```sh
noctalia plugins lint ./mousepulse
python3 -m py_compile mousepulse/mousepulse.py
python3 -m unittest discover -s mousepulse/tests -v
```

Consulte [uso e diagnóstico](.docs/USO.md), [arquitetura](.docs/ARQUITETURA.md) e [desenvolvimento e validação](.docs/DESENVOLVIMENTO.md). As orientações para agentes estão em [AGENTS.md](AGENTS.md).
