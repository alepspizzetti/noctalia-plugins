--!nonstrict
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local ID_PAINEL = "alepspizzetti/pontomais:credenciais"
local ID_RESUMO = "alepspizzetti/pontomais:resumo"
local jornada = noctalia.getConfig("jornada")
local preferencias = { sincronizacao_min = 5 }
local preferenciasCarregadas = false
local carregandoPreferencias = false

local busyLocal = false
local busySync = false
local tick
local ultimaTentativaMs = 0
local ultimoAviso = noctalia.state.get("atualizar")

local function comando(forcar, somenteCache)
  local argv = { "python3", SCRIPT, "--jornada", jornada }
  table.insert(argv, "--ttl=" .. tostring(preferencias.sincronizacao_min * 60))
  if somenteCache then table.insert(argv, "--somente-cache") end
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
  local restante = resultado.ate_saida_min or resultado.restante_min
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

local function atualizar(forcar, somenteCache, apos)
  if somenteCache and busyLocal or not somenteCache and busySync then
    return
  end
  if somenteCache then busyLocal = true else busySync = true end
  local aceito = noctalia.runAsync(comando(forcar, somenteCache), function(resposta)
    if somenteCache then busyLocal = false else busySync = false end
    local resultado = interpretar(resposta)
    mostrar(resultado)
    if apos then apos(resultado) end
    if not somenteCache then tick() end
  end, 60000)
  if not aceito then
    if somenteCache then busyLocal = false else busySync = false end
    mostrar(falhaDeExecucao({ stderr = noctalia.tr("erro.python") }))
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

local function carregarPreferencias()
  if carregandoPreferencias then return end
  carregandoPreferencias = true
  local aceito = noctalia.runAsync({ "python3", SCRIPT, "preferencias" }, function(resposta)
    carregandoPreferencias = false
    local saida = noctalia.json.decode(resposta.stdout or "")
    if type(saida) == "table" and type(saida.preferencias) == "table" then
      preferencias = saida.preferencias
    end
    preferenciasCarregadas = true
    tick()
  end)
  if not aceito then carregandoPreferencias = false end
end

noctalia.state.watch("atualizar", function(valor)
  if valor ~= ultimoAviso then
    ultimoAviso = valor
    sincronizar(true)
  end
end)
noctalia.state.watch("preferencias", function(valor)
  if type(valor) == "table" then
    preferencias = valor
    preferenciasCarregadas = true
    tick()
  end
end)
noctalia.state.watch("resultado_painel", function(resultado)
  if type(resultado) == "table" and resultado.estado then mostrar(resultado, false) end
end)
noctalia.state.set("jornada_widget", jornada)

noctalia.setUpdateInterval(60000)
barWidget.setText("...")

function update()
  if not preferenciasCarregadas then carregarPreferencias() else tick() end
end

function onClick()
  noctalia.togglePanel(ID_RESUMO)
end

function onRightClick()
  noctalia.togglePanel(ID_PAINEL)
end
