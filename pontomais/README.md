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

Depois de trocar por aqui, clique no widget com o botão esquerdo para ignorar o cache e o bloqueio de 5 minutos depois de um login recusado.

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

- **Barra:** tempo que falta para fechar a jornada, como `2h14`. Depois de bater a jornada, mostra o excedente, como `+0h12`.
- **`--`:** nenhuma batida hoje.
- **`!` em cor de destaque:** credenciais não cadastradas. O tooltip pede o clique direito para configurar.
- **`!` em vermelho:** erro de login ou rede. A mensagem aparece no tooltip.
- **Tooltip:** situação, batidas de hoje, tempo trabalhado, restante ou excedente, saída prevista e jornada.
- **Clique esquerdo:** ignora o cache e consulta o Pontomais na hora.
- **Clique direito:** abre o painel de credenciais.

A barra atualiza a cada 60 segundos (configurável). A API só é consultada a cada 5 minutos ou no clique. Entre uma consulta e outra o script recalcula com as batidas guardadas, então o tempo muda minuto a minuto sem rede.

## Cálculo

- **Trabalhado:** soma dos pares entrada/saída. Se o último par estiver aberto, conta até agora.
- **Restante:** jornada menos trabalhado. Se der negativo, vira excedente (`+`).
- **Saída prevista:** agora mais o restante. O almoço **não** é somado antes de ser batido: o intervalo só entra no cálculo quando já está nas batidas. Em intervalo (último par fechado), a saída prevista assume que você volta agora.
- Depois de cumprir a jornada, a saída prevista deixa de ser exibida.

Não existe configuração de almoço: como ele não entra no cálculo, o campo só confundiria.

## Configurações

Configurações do widget, editadas onde o widget é configurado:

| Configuração | Tipo | Padrão | Descrição |
| --- | --- | --- | --- |
| `jornada` | `string` | `8:48` | Jornada diária no formato `H:MM`. |
| `intervalo` | `int` | `60` | Segundos entre atualizações da barra (15 a 600). Não muda o intervalo de 5 minutos da API. |

Exemplo no `config.toml`:

```toml
[widget.pontomais]
type = "alepspizzetti/pontomais:pontomais"
jornada = "8:00"
intervalo = 60
```

## Depuração

O script roda sozinho no terminal e imprime o JSON que o widget consome:

```sh
python3 pontomais/pontomais.py
python3 pontomais/pontomais.py --jornada 8:00 --atualizar
python3 pontomais/pontomais.py status
```

| Opção | Descrição |
| --- | --- |
| `--jornada H:MM` | Jornada diária (padrão `8:48`). |
| `--atualizar` | Ignora o cache e consulta a API. |
| `--ttl SEGUNDOS` | Validade das batidas em cache (padrão `300`). |

Ações (primeiro argumento, padrão `calcular`):

| Ação | Descrição |
| --- | --- |
| `calcular` | Imprime o resultado do dia. |
| `status` | Diz se CPF e senha existem no keyring, sem mostrar os valores. |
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
- Considera apenas as batidas do dia atual no horário local.
