--!nonstrict
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local ID_PAINEL = "alepspizzetti/pontomais:credenciais"
local ID_RESUMO = "alepspizzetti/pontomais:resumo"
local jornada = noctalia.getConfig("jornada")
local intervalo = noctalia.getConfig("intervalo")
local lembretes = noctalia.getConfig("lembretes")
local antecedencia = noctalia.getConfig("antecedencia")
local atraso = noctalia.getConfig("atraso")

local busy = false
local ultimoAviso = noctalia.state.get("atualizar")

local function comando(forcar)
  local argv = { "python3", SCRIPT, "--jornada", jornada }
  if lembretes == true then
    table.insert(argv, "--lembretes")
    table.insert(argv, "--antecedencia=" .. tostring(antecedencia))
    table.insert(argv, "--atraso=" .. tostring(atraso))
  end
  if forcar then
    table.insert(argv, "--atualizar")
  end
  return argv
end

local function linha(chave, valor)
  return { noctalia.tr("tooltip." .. chave), valor }
end

local function linhasDoDia(resultado)
  local linhas = { linha("situacao", noctalia.tr("estado." .. resultado.estado)) }
  if resultado.desatualizado then
    table.insert(linhas, linha("sincronizacao", noctalia.tr("tooltip.desatualizado") .. " · " .. (resultado.ultima_sincronizacao or "?")))
  end
  if resultado.restante then table.insert(linhas, linha("restante", resultado.restante)) end
  if resultado.excedente then table.insert(linhas, linha("excedente", resultado.excedente)) end
  if resultado.saida_prevista then table.insert(linhas, linha("saida", resultado.saida_prevista)) end
  table.insert(linhas, linha("banco_horas", resultado.banco_horas or noctalia.tr("tooltip.indisponivel")))
  local alerta = (resultado.alertas or {})[1]
  if alerta then table.insert(linhas, linha("alerta", noctalia.tr("alerta." .. alerta))) end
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
  if resultado.estado == "sem_batidas" then
    return "on_surface"
  end
  local restante = resultado.restante_min
  if type(restante) == "number" and restante >= -10 and restante <= 10 then
    return "#ffff00"
  end
  if type(restante) == "number" and restante < -10 and resultado.barra:sub(1, 1) == "+" then
    return "#00ff9f"
  end
  return "on_surface"
end

local function mostrar(resultado, publicar)
  barWidget.setText(resultado.barra)
  barWidget.setColor(corDe(resultado))
  barWidget.setTooltip(tooltipDe(resultado))
  if publicar ~= false then noctalia.state.set("resultado", resultado) end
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
  end, 60000)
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
noctalia.state.watch("resultado_painel", function(resultado)
  if type(resultado) == "table" and resultado.estado then mostrar(resultado, false) end
end)
noctalia.state.set("jornada_widget", jornada)

noctalia.setUpdateInterval(intervalo * 1000)
barWidget.setText("...")

function update()
  atualizar(false)
end

function onClick()
  noctalia.togglePanel(ID_RESUMO)
end

function onRightClick()
  noctalia.togglePanel(ID_PAINEL)
end
