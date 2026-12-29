--!nonstrict
local i18n = require("./i18n.luau")
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local ID_ALERTAS = "alepspizzetti/pontomais:alertas"
local resultado = nil
local ocupado = false
local periodo = "7"
local inicioDigitado = ""
local fimDigitado = ""
local erroPeriodo = nil
local detalhesAbertos = false
local simulacoesAbertas = false
local historicoAberto = false
local historicoPronto = true
local metaDiaria = ""
local horarioSimulado = ""
local extraSimulado = ""
local render

local function tr(chave)
  return i18n.tr("resumo." .. chave)
end

local function texto(valor)
  return valor or i18n.tr("tooltip.indisponivel")
end

local function rotulo(chave, valor)
  return ui.row({ gap = 12, align = "center" }, {
    ui.label({ text = tr(chave), color = "on_surface_variant", width = 190 }),
    ui.label({ text = texto(valor), color = "on_surface", flexGrow = 1 }),
  })
end

local function titulo(chave)
  return ui.label({ text = tr(chave), fontSize = 14, fontWeight = "bold", color = "primary" })
end

local function horarios(result)
  local linhas = {}
  if type(result.batidas) == "table" and #result.batidas > 0 then
    for i, horario in ipairs(result.batidas) do
      local tipo = i % 2 == 1 and "entrada" or "saida_batida"
      table.insert(linhas, tr(tipo) .. " " .. horario)
    end
  else
    table.insert(linhas, i18n.tr("tooltip.nenhuma"))
  end
  return { titulo("batidas_hoje"), ui.label({ text = table.concat(linhas, "  ·  "), color = "on_surface" }) }
end

local function periodosPrevistos(result)
  local linhas = { titulo("periodos") }
  local previstos = result.periodos_previstos
  if type(previstos) == "table" and #previstos > 0 then
    for i, periodo in ipairs(previstos) do
      table.insert(linhas, rotulo("previsto", tostring(i) .. ". " .. periodo.entrada .. "–" .. periodo.saida))
    end
  else
    table.insert(linhas, rotulo("previsto", nil))
  end
  return linhas
end

local function totais(result)
  local linhas = { titulo("totais") }
  local dados = result.totais_oficiais or { estado = "indisponivel" }
  if dados.estado == "oficial" then
    for _, chave in ipairs({ "regular", "extra", "faltante", "banco_dia" }) do
      table.insert(linhas, rotulo(chave, dados[chave]))
    end
  else
    table.insert(linhas, rotulo("estado_totais", i18n.tr("tooltip." .. (dados.estado == "processando" and "processando" or "indisponivel"))))
  end
  return linhas
end

local function resumoPeriodo(result)
  local dados = result.resumo_periodo
  local linhas = { titulo("resumo_periodo") }
  if type(dados) ~= "table" then
    table.insert(linhas, rotulo("pendentes", nil))
    return linhas
  end
  table.insert(linhas, rotulo("processados", tostring(dados.processados or 0)))
  table.insert(linhas, rotulo("pendentes", tostring(dados.pendentes or 0)))
  for _, chave in ipairs({ "regular", "extra", "faltante", "banco_dia" }) do
    table.insert(linhas, rotulo(chave, dados[chave]))
  end
  return linhas
end

local function evolucaoBanco(result)
  local linhas = { titulo("evolucao_banco") }
  local pontos = result.evolucao_banco
  if type(pontos) ~= "table" or #pontos == 0 then
    table.insert(linhas, ui.label({ text = tr("sem_snapshots"), color = "on_surface_variant" }))
    return linhas
  end
  for _, ponto in ipairs(pontos) do
    if type(ponto.lacuna_dias) == "number" and ponto.lacuna_dias > 0 then
      table.insert(linhas, ui.label({ text = tr("lacuna") .. ": " .. tostring(ponto.lacuna_dias), color = "on_surface_variant" }))
    end
    table.insert(linhas, ui.label({ text = ponto.em .. " · " .. ponto.saldo, color = "on_surface" }))
  end
  return linhas
end

local function dataCurta(data)
  if type(data) ~= "string" or #data < 10 then return "?" end
  return data:sub(9, 10) .. "/" .. data:sub(6, 7)
end

local function duracao(minutos)
  return math.floor(minutos / 60) .. "h" .. string.format("%02d", minutos % 60)
end

local function historico(result)
  local linhas = {}
  local dias = result.historico
  if type(dias) ~= "table" then
    table.insert(linhas, ui.label({ text = i18n.tr("tooltip.indisponivel") }))
    return linhas
  end
  for _, dia in ipairs(dias) do
    local status = (dia.totais or {}).estado
    local trabalhado = type(dia.trabalhado_min) == "number" and duracao(dia.trabalhado_min) or tr("sem_dados")
    local previsto = type(dia.previsto_min) == "number" and duracao(dia.previsto_min) or tr("sem_dados")
    local conteudo = {
      ui.label({ text = dataCurta(dia.data) .. (dia.dia_semana == 5 and " · " .. tr("sabado") or dia.dia_semana == 6 and " · " .. tr("domingo") or ""), fontWeight = "medium" }),
      ui.label({ text = tr("trabalhado") .. ": " .. trabalhado .. "  ·  " .. tr("previsto") .. ": " .. previsto, color = "on_surface" }),
      ui.label({ text = tr("batidas") .. ": " .. (#(dia.batidas or {}) > 0 and table.concat(dia.batidas, " · ") or i18n.tr("tooltip.nenhuma")), color = "on_surface_variant", maxLines = 3 }),
      ui.label({ text = tr("estado_totais") .. ": " .. i18n.tr("tooltip." .. (status == "oficial" and "disponiveis" or status == "processando" and "processando" or "indisponivel")), color = "on_surface_variant" }),
    }
    table.insert(linhas, ui.column({ gap = 4, paddingV = 6 }, conteudo))
    table.insert(linhas, ui.separator({}))
  end
  return linhas
end

local function card(conteudo)
  return ui.column({ gap = 9, padding = 14, fill = "surface_container", radius = 12 }, conteudo)
end

local function destaque(chave, valor)
  return ui.column({ gap = 3, flexGrow = 1 }, {
    ui.label({ text = tr(chave), color = "on_surface_variant" }),
    ui.label({ text = texto(valor), fontSize = 21, fontWeight = "bold", color = "on_surface" }),
  })
end

local function insights(result, compacto)
  local dados = result.insights or { dias = 0 }
  local linhas = { titulo("insights") }
  if not dados.dias or dados.dias == 0 then
    table.insert(linhas, ui.label({ text = tr("insights_sem_dados"), color = "on_surface_variant" }))
  else
    table.insert(linhas, ui.label({ text = tr("insights_amostra") .. " " .. tostring(dados.dias) .. " · " .. tr("insights_criterio"), color = "on_surface_variant", maxLines = 2 }))
    local metricas = {
      destaque("media_entrada", dados.entrada), destaque("media_saida", dados.saida), destaque("media_horas", dados.horas),
    }
    table.insert(linhas, compacto and ui.column({ gap = 10 }, metricas) or ui.row({ gap = 18 }, metricas))
  end
  return card(linhas)
end

local function previsaoCompensacao(result)
  local linhas = { titulo("compensacao") }
  table.insert(linhas, ui.label({ text = tr("compensacao_descricao"), color = "on_surface_variant", maxLines = 3 }))
  table.insert(linhas, ui.input({ key = "metaDiaria", placeholder = tr("meta_diaria"), onChange = "onMetaDiaria" }))
  local saldo = result.banco_min
  local meta = tonumber(metaDiaria)
  if type(saldo) ~= "number" then
    table.insert(linhas, ui.label({ text = tr("compensacao_indisponivel"), color = "on_surface_variant" }))
  elseif saldo >= 0 then
    table.insert(linhas, ui.label({ text = tr("compensacao_sem_debito"), color = "on_surface_variant" }))
  elseif meta and meta > 0 and meta == math.floor(meta) then
    table.insert(linhas, ui.label({ text = tr("compensacao_estimativa") .. " " .. tostring(math.ceil(-saldo / meta)) .. " " .. tr("dias_uteis") }))
  elseif metaDiaria ~= "" then
    table.insert(linhas, ui.label({ text = tr("meta_invalida"), color = "error" }))
  end
  return card(linhas)
end

local function simulador(result)
  local linhas = { titulo("simulador"), ui.label({ text = tr("simulador_descricao"), color = "on_surface_variant", maxLines = 3 }) }
  table.insert(linhas, ui.input({ key = "horarioSimulado", placeholder = tr("horario_simulado"), onChange = "onHorarioSimulado" }))
  table.insert(linhas, ui.input({ key = "extraSimulado", placeholder = tr("extra_simulado"), onChange = "onExtraSimulado" }))
  local batidas = result.batidas or {}
  if #batidas % 2 == 0 or result.desatualizado or type(result.agora_min) ~= "number" then
    table.insert(linhas, ui.label({ text = tr("simulador_indisponivel"), color = "on_surface_variant", maxLines = 3 }))
    return card(linhas)
  end
  local agora = result.agora_min
  local pausa = result.pausa_restante_min or 0
  local restante = result.restante_min
  local hora, minuto = horarioSimulado:match("^(%d%d?):(%d%d)$")
  hora, minuto = tonumber(hora), tonumber(minuto)
  if hora and minuto and hora < 24 and minuto < 60 and hora * 60 + minuto >= agora then
    local saldo = hora * 60 + minuto - agora - pausa - restante
    table.insert(linhas, ui.label({ text = tr("saldo_simulado") .. " " .. (saldo < 0 and "-" or "+") .. duracao(math.abs(saldo)) }))
  elseif horarioSimulado ~= "" then
    table.insert(linhas, ui.label({ text = tr("horario_invalido"), color = "error" }))
  end
  local extra = tonumber(extraSimulado)
  if extra and extra >= 0 and extra == math.floor(extra) then
    local saida = agora + math.max(0, restante + pausa + extra)
    if saida < 1440 then
      table.insert(linhas, ui.label({ text = tr("saida_simulada") .. " " .. string.format("%02d:%02d", math.floor(saida / 60), saida % 60) }))
    else
      table.insert(linhas, ui.label({ text = tr("saida_outro_dia"), color = "on_surface_variant" }))
    end
  elseif extraSimulado ~= "" then
    table.insert(linhas, ui.label({ text = tr("extra_invalido"), color = "error" }))
  end
  return card(linhas)
end

local function alertas(result)
  local linhas = { titulo("alertas") }
  for _, aviso in ipairs(result.avisos_painel or {}) do
    table.insert(linhas, ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = aviso.texto or "", color = "primary", flexGrow = 1, maxLines = 2 }),
      ui.button({ text = tr("dispensar"), variant = "ghost", onClick = function()
        noctalia.runAsync({ "python3", SCRIPT, "alertas-dispensar", "--id-aviso=" .. (aviso.id or "") }, function(resposta)
          local saida = noctalia.json.decode(resposta.stdout or "")
          if type(saida) == "table" and type(saida.avisos_painel) == "table" then
            resultado.avisos_painel = saida.avisos_painel
            render()
          end
        end)
      end }),
    }))
  end
  for _, alerta in ipairs(result.alertas or {}) do table.insert(linhas, ui.label({ text = i18n.tr("alerta." .. alerta) })) end
  return card(linhas)
end

render = function()
  local compacto = false
  if type(noctalia.outputs) == "function" then
    for _, saida in ipairs(noctalia.outputs() or {}) do
      if saida.focused and type(saida.width) == "number" then compacto = saida.width < 650; break end
    end
  end
  local cabecalho = ui.column({ gap = 8 }, {
    ui.label({ text = tr("titulo"), fontSize = 19, fontWeight = "bold", maxLines = 1 }),
    ui.row({ gap = 8 }, {
      ui.button({ text = tr("atualizar"), variant = "primary", enabled = not ocupado and (periodo ~= "custom" or (inicioDigitado ~= "" and fimDigitado ~= "")), onClick = "onAtualizar" }),
      ui.button({ text = tr("abrir_pontomais"), variant = "secondary", onClick = function()
        noctalia.runAsync({ "xdg-open", "https://app2.pontomais.com.br/" }, function() end)
      end }),
      ui.button({ text = tr("fechar"), variant = "ghost", onClick = "onFechar" }),
    }),
  })
  local conteudo = {}
  if not resultado then
    table.insert(conteudo, ui.label({ text = tr("carregando") }))
  elseif resultado.estado == "erro" or resultado.estado == "sem_credenciais" then
    table.insert(conteudo, ui.label({ text = resultado.erro or i18n.tr("estado." .. resultado.estado), color = "error" }))
  else
    local hoje = { titulo("hoje"), ui.label({ text = i18n.tr("estado." .. resultado.estado), color = "on_surface_variant" }) }
    if resultado.desatualizado then
      table.insert(hoje, ui.label({ text = tr("offline") .. " " .. (resultado.ultima_sincronizacao or "?"), color = "primary" }))
    else
      table.insert(hoje, ui.label({ text = tr("sincronizacao") .. " " .. texto(resultado.ultima_sincronizacao), color = "on_surface_variant" }))
    end
    local metricas = {
      destaque(resultado.excedente and "excedente" or "restante", resultado.excedente or resultado.restante),
      destaque("saida", resultado.saida_prevista),
      destaque("banco", resultado.banco_horas),
    }
    table.insert(hoje, compacto and ui.column({ gap = 10 }, metricas) or ui.row({ gap = 20 }, metricas))
    table.insert(hoje, rotulo("trabalhado_local", resultado.trabalhado))
    table.insert(conteudo, card(hoje))

    local grafico = { ui.row({ gap = 5 }, {
      ui.button({ text = tr("sete_dias"), selected = periodo == "7", enabled = not ocupado, onClick = "onSete" }),
      ui.button({ text = tr("trinta_dias"), selected = periodo == "30", enabled = not ocupado, onClick = "onTrinta" }),
      ui.button({ text = tr("personalizado"), selected = periodo == "custom", enabled = not ocupado, onClick = "onPersonalizado" }),
    }) }
    if periodo == "custom" then
      table.insert(grafico, ui.label({ text = tr("limite_periodo"), color = "on_surface_variant" }))
      if erroPeriodo then table.insert(grafico, ui.label({ text = erroPeriodo, color = "error" })) end
      local entradas = {
        ui.input({ key = "inicio", placeholder = tr("inicio"), onChange = "onInicio", flexGrow = 1 }),
        ui.input({ key = "fim", placeholder = tr("fim"), onChange = "onFim", flexGrow = 1 }),
        ui.button({ text = tr("aplicar"), enabled = not ocupado, onClick = "onAplicar" }),
      }
      table.insert(grafico, compacto and ui.column({ gap = 6 }, entradas) or ui.row({ gap = 6 }, entradas))
    end
    if resultado.historico_desatualizado then table.insert(grafico, ui.label({ text = tr("historico_desatualizado"), color = "primary" })) end
    if historicoPronto then
      for _, item in ipairs(historico(resultado)) do table.insert(grafico, item) end
    end
    table.insert(conteudo, card(horarios(resultado)))
    if #(resultado.alertas or {}) > 0 or #(resultado.avisos_painel or {}) > 0 then
      table.insert(conteudo, alertas(resultado))
    end
    table.insert(conteudo, ui.button({ text = simulacoesAbertas and tr("ocultar_simulacoes") or tr("mostrar_simulacoes"), variant = "ghost", onClick = "onSimulacoes" }))
    if simulacoesAbertas then
      table.insert(conteudo, simulador(resultado))
      table.insert(conteudo, previsaoCompensacao(resultado))
    end
    table.insert(conteudo, ui.button({ text = historicoAberto and tr("ocultar_historico") or tr("mostrar_historico"), variant = "ghost", onClick = "onHistorico" }))
    if historicoAberto then table.insert(conteudo, card(grafico)) end
    table.insert(conteudo, ui.button({ text = detalhesAbertos and tr("ocultar_detalhes") or tr("mostrar_detalhes"), variant = "ghost", onClick = "onDetalhes" }))
    if detalhesAbertos then
      local detalhes = { titulo("detalhes") , rotulo("jornada", resultado.jornada), rotulo("origem", i18n.tr("jornada_origem." .. resultado.jornada_origem)) }
      for _, grupo in ipairs({ periodosPrevistos(resultado), totais(resultado), resumoPeriodo(resultado), evolucaoBanco(resultado) }) do
        for _, item in ipairs(grupo) do table.insert(detalhes, item) end
      end
      table.insert(conteudo, card(detalhes))
      table.insert(conteudo, insights(resultado, compacto))
      table.insert(conteudo, ui.button({ text = tr("editar_alertas"), variant = "secondary", onClick = function() noctalia.togglePanel(ID_ALERTAS) end }))
    end
  end
  panel.render(ui.column({ gap = 12, padding = 16, flexGrow = 1 }, {
    cabecalho,
    ui.scroll({ gap = 14, flexGrow = 1 }, conteudo),
  }))
end

function onDetalhes() detalhesAbertos = not detalhesAbertos; render() end
function onSimulacoes() simulacoesAbertas = not simulacoesAbertas; render() end
function onHistorico() historicoAberto = not historicoAberto; render() end
function onMetaDiaria(valor) metaDiaria = valor; render() end
function onHorarioSimulado(valor) horarioSimulado = valor; render() end
function onExtraSimulado(valor) extraSimulado = valor; render() end

local function executar(forcar)
  if ocupado then return end
  ocupado = true
  render()
  local argv = { "python3", SCRIPT, "--jornada", noctalia.state.get("jornada_widget") or "8:48" }
  table.insert(argv, "--idioma=" .. i18n.backendIdioma)
  if periodo == "30" then table.insert(argv, "--dias=30") end
  if periodo == "custom" then
    table.insert(argv, "--inicio=" .. inicioDigitado)
    table.insert(argv, "--fim=" .. fimDigitado)
  end
  if forcar then table.insert(argv, "--atualizar") end
  local aceito = noctalia.runAsync(argv, function(resposta)
    ocupado = false
    local recebido = noctalia.json.decode(resposta.stdout or "")
    local novo = type(recebido) == "table" and recebido.estado and recebido or { estado = "erro", erro = i18n.tr("erro.execucao") }
    if periodo == "custom" and (novo.estado == "erro" or novo.estado == "sem_credenciais") then
      erroPeriodo = novo.erro or i18n.tr("erro.execucao")
      render()
      return
    end
    resultado = novo
    historicoPronto = resultado.estado ~= "erro" and resultado.estado ~= "sem_credenciais"
    if resultado.estado ~= "erro" then noctalia.state.set("resultado_painel", resultado) end
    render()
  end, 60000)
  if not aceito then
    ocupado = false
    resultado = { estado = "erro", erro = i18n.tr("erro.python") }
    render()
  end
end

noctalia.state.watch("resultado", function(valor)
  if periodo == "7" and type(valor) == "table" and valor.estado then resultado = valor; render() end
end)

function onOpen(_context)
  periodo = "7"
  detalhesAbertos = false
  simulacoesAbertas = false
  historicoAberto = false
  historicoPronto = true
  resultado = noctalia.state.get("resultado")
  render()
  if not resultado then executar(false) end
end

function onAtualizar() executar(true) end
function onSete()
  periodo = "7"
  erroPeriodo = nil
  historicoPronto = false
  executar(false)
end
function onTrinta()
  periodo = "30"
  erroPeriodo = nil
  historicoPronto = false
  executar(false)
end
function onPersonalizado()
  periodo = "custom"
  erroPeriodo = nil
  historicoPronto = false
  render()
end
function onInicio(valor) inicioDigitado = valor end
function onFim(valor) fimDigitado = valor end
function onAplicar()
  if inicioDigitado == "" or fimDigitado == "" then
    erroPeriodo = tr("datas_obrigatorias")
    render()
    return
  end
  erroPeriodo = nil
  historicoPronto = false
  executar(false)
end
function onFechar() panel.close() end
