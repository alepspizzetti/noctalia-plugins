--!nonstrict
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local ID_PAINEL = "alepspizzetti/pontomais:credenciais"
local jornada = noctalia.getConfig("jornada")
local intervalo = noctalia.getConfig("intervalo")

local busy = false
local ultimoAviso = noctalia.state.get("atualizar")

local function comando(forcar)
  local argv = { "python3", SCRIPT, "--jornada", jornada }
  if forcar then
    table.insert(argv, "--atualizar")
  end
  return argv
end

local function linha(chave, valor)
  return { noctalia.tr("tooltip." .. chave), valor }
end

local function adicionarSe(linhas, chave, valor)
  if valor then
    table.insert(linhas, linha(chave, valor))
  end
end

local function linhasDoDia(resultado)
  local linhas = { linha("situacao", noctalia.tr("estado." .. resultado.estado)) }
  local batidas = #resultado.batidas > 0 and table.concat(resultado.batidas, "  ") or noctalia.tr("tooltip.nenhuma")
  table.insert(linhas, linha("batidas", batidas))
  table.insert(linhas, linha("trabalhado", resultado.trabalhado))
  adicionarSe(linhas, "restante", resultado.restante)
  adicionarSe(linhas, "excedente", resultado.excedente)
  adicionarSe(linhas, "saida", resultado.saida_prevista)
  table.insert(linhas, linha("jornada", resultado.jornada))
  table.insert(linhas, linha("origem_jornada", noctalia.tr("jornada_origem." .. (resultado.jornada_origem or "configurada"))))
  table.insert(linhas, linha("banco_horas", resultado.banco_horas or noctalia.tr("tooltip.indisponivel")))
  return linhas
end

local function linhasDeErro(resultado)
  return { linha("erro", resultado.erro or noctalia.tr("erro.desconhecido")) }
end

local function linhasSemCredenciais()
  return {
    linha("situacao", noctalia.tr("estado.sem_credenciais")),
    linha("configurar", noctalia.tr("tooltip.configurar_dica")),
  }
end

local function tooltipDe(resultado)
  if resultado.estado == "erro" then
    return linhasDeErro(resultado)
  end
  if resultado.estado == "sem_credenciais" then
    return linhasSemCredenciais()
  end
  return linhasDoDia(resultado)
end

local function corDe(resultado)
  if resultado.estado == "erro" then
    return "error"
  end
  if resultado.estado == "sem_credenciais" then
    return "primary"
  end
  if (resultado.restante_min or 0) < 0 and resultado.barra:sub(1, 1) == "+" then
    return "#00ff9f"
  end
  return "on_surface"
end

local function mostrar(resultado)
  barWidget.setText(resultado.barra)
  barWidget.setColor(corDe(resultado))
  barWidget.setTooltip(tooltipDe(resultado))
end

local function falhaDeExecucao(resposta)
  local detalhe = string.sub(resposta.stderr or "", 1, 200)
  return { estado = "erro", barra = "!", erro = detalhe ~= "" and detalhe or noctalia.tr("erro.execucao") }
end

local function interpretar(resposta)
  local resultado = noctalia.json.decode(resposta.stdout or "")
  if type(resultado) ~= "table" or not resultado.estado then
    return falhaDeExecucao(resposta)
  end
  return resultado
end

local function atualizar(forcar)
  if busy then
    return
  end
  busy = true
  local aceito = noctalia.runAsync(comando(forcar), function(resposta)
    busy = false
    mostrar(interpretar(resposta))
  end)
  if not aceito then
    busy = false
    mostrar(falhaDeExecucao({ stderr = noctalia.tr("erro.python") }))
  end
end

noctalia.state.watch("atualizar", function(valor)
  if valor ~= ultimoAviso then
    ultimoAviso = valor
    atualizar(false)
  end
end)

noctalia.setUpdateInterval(intervalo * 1000)
barWidget.setText("...")

function update()
  atualizar(false)
end

function onClick()
  atualizar(true)
end

function onRightClick()
  noctalia.togglePanel(ID_PAINEL)
end
