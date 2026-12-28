--!nonstrict
local i18n = require("./i18n.luau")
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local ID_PAINEL = "alepspizzetti/pontomais:credenciais"
local ID_RESUMO = "alepspizzetti/pontomais:resumo"
local jornada = noctalia.getConfig("jornada")
local preferencias = {
  lembretes = noctalia.getConfig("lembretes"),
  antecedencia = noctalia.getConfig("antecedencia"),
  atraso = noctalia.getConfig("atraso"),
  sincronizacao_min = noctalia.getConfig("sincronizacao_min"),
}

local busyLocal = false
local busySync = false
local tick
local ultimaTentativaMs = 0
local ultimoAviso = noctalia.state.get("atualizar")
local estadoIntegracao = nil

local function avisarIntegracao(resultado)
  local estado = nil
  if resultado.estado == "erro" or resultado.estado == "sem_credenciais" then
    estado = "falha"
  elseif resultado.desatualizado and type(resultado.buscado_em) == "number"
      and noctalia.nowMs() - resultado.buscado_em * 1000 >= 1800000 then
    estado = "desatualizado"
  end
  if estado and estado ~= estadoIntegracao then
    noctalia.runAsync({ "noctalia", "msg", "notification-show", "Pontomais", i18n.tr("integracao." .. estado) }, function() end)
  end
  estadoIntegracao = estado
end

local function comando(forcar, somenteCache)
  local argv = { "python3", SCRIPT, "--jornada", jornada }
  table.insert(argv, "--idioma=" .. i18n.backendIdioma)
  table.insert(argv, "--ttl=" .. tostring(preferencias.sincronizacao_min * 60))
  table.insert(argv, "--lembretes=" .. tostring(preferencias.lembretes))
  table.insert(argv, "--antecedencia=" .. tostring(preferencias.antecedencia))
  table.insert(argv, "--atraso=" .. tostring(preferencias.atraso))
  if somenteCache then table.insert(argv, "--somente-cache") end
  if forcar then
    table.insert(argv, "--atualizar")
  end
  return argv
end

local function linha(chave, valor)
  return { i18n.tr("tooltip." .. chave), valor }
end

local function linhasDoDia(resultado)
  local linhas = { linha("situacao", i18n.tr("estado." .. resultado.estado)) }
  if resultado.desatualizado then
    table.insert(linhas, linha("sincronizacao", i18n.tr("tooltip.desatualizado") .. " · " .. (resultado.ultima_sincronizacao or "?")))
  end
  local batidas = resultado.batidas or {}
  if #batidas > 0 then
    for indice = 1, #batidas, 2 do
      local par = { batidas[indice] }
      if batidas[indice + 1] then table.insert(par, batidas[indice + 1]) end
      table.insert(linhas, { indice == 1 and i18n.tr("tooltip.batidas_hoje") or "", table.concat(par, " · ") })
    end
  else
    table.insert(linhas, linha("batidas_hoje", i18n.tr("tooltip.nenhuma")))
  end
  local tempo = resultado.excedente or resultado.restante
  if tempo then table.insert(linhas, linha(resultado.excedente and "excedente" or "restante", tempo)) end
  if resultado.saida_prevista then table.insert(linhas, linha("saida", resultado.saida_prevista)) end
  table.insert(linhas, linha("banco_horas", resultado.banco_horas or i18n.tr("tooltip.indisponivel")))
  local quantidade = #(resultado.alertas or {}) + #(resultado.avisos_painel or {})
  table.insert(linhas, linha("notificacoes", quantidade > 0 and tostring(quantidade) or i18n.tr("tooltip.nenhuma")))
  return linhas
end

local function linhasDeErro(resultado)
  return { linha("erro", resultado.erro or i18n.tr("erro.desconhecido")) }
end

local function linhasSemCredenciais()
  return {
    linha("situacao", i18n.tr("estado.sem_credenciais")),
    linha("configurar", i18n.tr("tooltip.configurar_dica")),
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
  return { estado = "erro", barra = "!", erro = detalhe ~= "" and detalhe or i18n.tr("erro.execucao") }
end

local function interpretar(resposta)
  local resultado = noctalia.json.decode(resposta.stdout or "")
  if type(resultado) ~= "table" or not resultado.estado then
    return falhaDeExecucao(resposta)
  end
  return resultado
end

local function atualizar(forcar, somenteCache, apos)
  if somenteCache and busyLocal or not somenteCache and busySync then
    return
  end
  if somenteCache then busyLocal = true else busySync = true end
  local aceito = noctalia.runAsync(comando(forcar, somenteCache), function(resposta)
    if somenteCache then busyLocal = false else busySync = false end
    local resultado = interpretar(resposta)
    avisarIntegracao(resultado)
    mostrar(resultado)
    if apos then apos(resultado) end
    if not somenteCache then tick() end
  end, 60000)
  if not aceito then
    if somenteCache then busyLocal = false else busySync = false end
    mostrar(falhaDeExecucao({ stderr = i18n.tr("erro.python") }))
  end
end

local function sincronizar(forcar)
  ultimaTentativaMs = noctalia.nowMs()
  atualizar(forcar, false)
end

tick = function()
  atualizar(false, true, function(resultado)
    local agora = noctalia.nowMs()
    local intervaloMs = preferencias.sincronizacao_min * 60000
    local ultimaBuscaMs = (resultado.buscado_em or 0) * 1000
    if agora - ultimaTentativaMs >= intervaloMs and (resultado.estado == "erro" or agora - ultimaBuscaMs >= intervaloMs) then
      sincronizar(false)
    end
  end)
end

noctalia.state.watch("atualizar", function(valor)
  if valor ~= ultimoAviso then
    ultimoAviso = valor
    sincronizar(true)
  end
end)
noctalia.state.watch("resultado_painel", function(resultado)
  if type(resultado) == "table" and resultado.estado then mostrar(resultado, false) end
end)
noctalia.state.set("jornada_widget", jornada)

noctalia.setUpdateInterval(60000)
barWidget.setText("...")

function update()
  tick()
end

function onClick()
  noctalia.togglePanel(ID_RESUMO)
end

function onRightClick()
  noctalia.togglePanel(ID_PAINEL)
end
