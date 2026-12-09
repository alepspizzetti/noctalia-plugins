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
  local previstos = resultado.periodos_previstos
  if type(previstos) == "table" and #previstos > 0 then
    local horarios = {}
    for _, periodo in ipairs(previstos) do
      table.insert(horarios, periodo.entrada .. "–" .. periodo.saida)
    end
    table.insert(linhas, linha("previsto", table.concat(horarios, "  ")))
  end
  table.insert(linhas, linha("realizado", batidas))
  table.insert(linhas, linha("trabalhado_estimado", resultado.trabalhado))
  adicionarSe(linhas, "restante", resultado.restante)
  adicionarSe(linhas, "excedente", resultado.excedente)
  adicionarSe(linhas, "saida", resultado.saida_prevista)
  table.insert(linhas, linha("jornada", resultado.jornada))
  if resultado.jornada_origem == "configurada" then
    table.insert(linhas, linha("fallback_jornada", noctalia.tr("tooltip.fallback_aviso")))
  end
  table.insert(linhas, linha("banco_horas", resultado.banco_horas or noctalia.tr("tooltip.indisponivel")))
  local totais = resultado.totais_oficiais or { estado = "indisponivel" }
  if totais.estado == "oficial" then
    table.insert(linhas, linha("totais_oficiais", noctalia.tr("tooltip.disponiveis")))
    for _, chave in ipairs({ "regular", "extra", "faltante", "banco_dia" }) do
      table.insert(linhas, linha(chave, totais[chave] or noctalia.tr("tooltip.indisponivel")))
    end
  else
    table.insert(linhas, linha("totais_oficiais", noctalia.tr("tooltip." .. (totais.estado == "processando" and "processando" or "indisponivel"))))
  end
  for _, alerta in ipairs(resultado.alertas or {}) do
    table.insert(linhas, linha("alerta", noctalia.tr("alerta." .. alerta)))
  end
  if type(resultado.historico) == "table" then
    table.insert(linhas, linha("historico", noctalia.tr("tooltip.ultimos_dias")))
    for _, dia in ipairs(resultado.historico) do
      local resumo = #dia.batidas > 0 and table.concat(dia.batidas, " ") or noctalia.tr("tooltip.nenhuma")
      local t = dia.totais or {}
      if t.estado == "oficial" then
        resumo = resumo .. " · " .. noctalia.tr("tooltip.regular_curto") .. " " .. (t.regular or "–")
          .. " " .. noctalia.tr("tooltip.extra_curto") .. " " .. (t.extra or "–")
          .. " " .. noctalia.tr("tooltip.faltante_curto") .. " " .. (t.faltante or "–")
          .. " " .. noctalia.tr("tooltip.banco_curto") .. " " .. (t.banco_dia or "–")
      else
        resumo = resumo .. " · " .. noctalia.tr("tooltip." .. (t.estado == "processando" and "processando" or "indisponivel"))
      end
      table.insert(linhas, { dia.data:sub(9, 10) .. "/" .. dia.data:sub(6, 7), resumo })
    end
  else
    table.insert(linhas, linha("historico", noctalia.tr("tooltip.indisponivel")))
  end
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
