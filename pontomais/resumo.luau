--!nonstrict
local i18n = require("./i18n.luau")
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local ID_ALERTAS = "alepspizzetti/pontomais:alertas"
local resultado = nil
local ocupado = false
local periodo = "7"
local inicioDigitado = ""
local fimDigitado = ""

local function tr(chave)
  return i18n.tr("resumo." .. chave)
end

local function texto(valor)
  return valor or i18n.tr("tooltip.indisponivel")
end

local function rotulo(chave, valor)
  return ui.row({ gap = 10, align = "start" }, {
    ui.label({ text = tr(chave), color = "on_surface_variant", width = 150 }),
    ui.label({ text = texto(valor), color = "on_surface", flexGrow = 1 }),
  })
end

local function titulo(chave)
  return ui.label({ text = tr(chave), fontSize = 14, fontWeight = "bold", color = "primary" })
end

local function horarios(result)
  local linhas = { titulo("periodos") }
  local previstos = result.periodos_previstos
  if type(previstos) == "table" and #previstos > 0 then
    for i, periodo in ipairs(previstos) do
      table.insert(linhas, rotulo("previsto", tostring(i) .. ". " .. periodo.entrada .. "–" .. periodo.saida))
    end
  else
    table.insert(linhas, rotulo("previsto", nil))
  end
  if type(result.batidas) == "table" and #result.batidas > 0 then
    for i, horario in ipairs(result.batidas) do
      local tipo = i % 2 == 1 and "entrada" or "saida_batida"
      table.insert(linhas, rotulo("realizado", tostring(i) .. ". " .. tr(tipo) .. " · " .. horario))
    end
  else
    table.insert(linhas, rotulo("realizado", i18n.tr("tooltip.nenhuma")))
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

local function barras(dia, escala)
  local linhas = {}
  for _, serie in ipairs({ { "trabalhado", dia.trabalhado_min, "primary" }, { "previsto", dia.previsto_min, "on_surface_variant" } }) do
    local valor = serie[2]
    table.insert(linhas, ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr(serie[1]), width = 85, color = serie[3] }),
      valor ~= nil and ui.progress({ progress = math.min(valor / escala, 1), fill = serie[3], height = 8, flexGrow = 1 }) or ui.label({ text = tr("sem_dados"), color = "on_surface_variant", flexGrow = 1 }),
      ui.label({ text = valor ~= nil and duracao(valor) or "—", width = 55, color = "on_surface" }),
    }))
  end
  return linhas
end

local function historico(result)
  local linhas = { titulo("grafico"), ui.label({ text = tr("legenda"), color = "on_surface_variant" }) }
  local dias = result.historico
  if type(dias) ~= "table" then
    table.insert(linhas, ui.label({ text = i18n.tr("tooltip.indisponivel") }))
    return linhas
  end
  local maximo = 60
  for _, dia in ipairs(dias) do
    if type(dia.previsto_min) == "number" and dia.previsto_min > maximo then maximo = dia.previsto_min end
    if type(dia.trabalhado_min) == "number" and dia.trabalhado_min > maximo then maximo = dia.trabalhado_min end
  end
  local escala = math.ceil(maximo / 60) * 60
  table.insert(linhas, ui.label({ text = tr("escala") .. " 0–" .. duracao(escala), color = "on_surface_variant" }))
  for _, dia in ipairs(dias) do
    local status = (dia.totais or {}).estado
    local conteudo = {
      ui.label({ text = dataCurta(dia.data) .. (dia.dia_semana == 5 and " · " .. tr("sabado") or dia.dia_semana == 6 and " · " .. tr("domingo") or ""), fontWeight = "medium" }),
      ui.column({ gap = 3 }, barras(dia, escala)),
      ui.label({ text = tr("batidas") .. ": " .. (#(dia.batidas or {}) > 0 and table.concat(dia.batidas, " · ") or i18n.tr("tooltip.nenhuma")), color = "on_surface_variant" }),
      ui.label({ text = tr("estado_totais") .. ": " .. i18n.tr("tooltip." .. (status == "oficial" and "disponiveis" or status == "processando" and "processando" or "indisponivel")), color = "on_surface_variant" }),
    }
    if status == "oficial" then
      for _, chave in ipairs({ "regular", "extra", "faltante", "banco_dia" }) do
        table.insert(conteudo, rotulo(chave, (dia.totais or {})[chave]))
      end
    end
    table.insert(linhas, ui.column({ gap = 4, paddingV = 6 }, conteudo))
    table.insert(linhas, ui.separator({}))
  end
  return linhas
end

local function render()
  local linhas = {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("titulo"), fontSize = 16, fontWeight = "bold", flexGrow = 1 }),
      ui.button({ text = tr("editar_alertas"), variant = "secondary", onClick = function() noctalia.togglePanel(ID_ALERTAS) end }),
      ui.button({ text = tr("atualizar"), variant = "primary", enabled = not ocupado and (periodo ~= "custom" or (inicioDigitado ~= "" and fimDigitado ~= "")), onClick = "onAtualizar" }),
      ui.button({ text = tr("fechar"), variant = "ghost", onClick = "onFechar" }),
    }),
  }
  table.insert(linhas, ui.row({ gap = 4 }, {
    ui.button({ text = tr("sete_dias"), selected = periodo == "7", enabled = not ocupado, onClick = "onSete" }),
    ui.button({ text = tr("trinta_dias"), selected = periodo == "30", enabled = not ocupado, onClick = "onTrinta" }),
    ui.button({ text = tr("personalizado"), selected = periodo == "custom", enabled = not ocupado, onClick = "onPersonalizado" }),
  }))
  if periodo == "custom" then
    table.insert(linhas, ui.label({ text = tr("limite_periodo"), color = "on_surface_variant" }))
    table.insert(linhas, ui.row({ gap = 6 }, {
      ui.input({ key = "inicio", placeholder = tr("inicio"), onChange = "onInicio", flexGrow = 1 }),
      ui.input({ key = "fim", placeholder = tr("fim"), onChange = "onFim", flexGrow = 1 }),
      ui.button({ text = tr("aplicar"), enabled = not ocupado, onClick = "onAplicar" }),
    }))
  end
  if not resultado then
    table.insert(linhas, ui.label({ text = tr("carregando") }))
  elseif resultado.estado == "erro" or resultado.estado == "sem_credenciais" then
    table.insert(linhas, ui.label({ text = resultado.erro or i18n.tr("estado." .. resultado.estado), color = "error" }))
  else
    table.insert(linhas, titulo("hoje"))
    if resultado.desatualizado then
      table.insert(linhas, ui.label({ text = tr("offline") .. " " .. (resultado.ultima_sincronizacao or "?"), color = "on_surface_variant" }))
    else
      table.insert(linhas, rotulo("sincronizacao", resultado.ultima_sincronizacao))
    end
    table.insert(linhas, rotulo("situacao", i18n.tr("estado." .. resultado.estado)))
    table.insert(linhas, rotulo("trabalhado_local", resultado.trabalhado))
    if resultado.restante then table.insert(linhas, rotulo("restante", resultado.restante)) end
    if resultado.excedente then table.insert(linhas, rotulo("excedente", resultado.excedente)) end
    if resultado.saida_prevista then table.insert(linhas, rotulo("saida", resultado.saida_prevista)) end
    table.insert(linhas, rotulo("jornada", resultado.jornada))
    table.insert(linhas, rotulo("origem", i18n.tr("jornada_origem." .. resultado.jornada_origem)))
    table.insert(linhas, rotulo("banco", resultado.banco_horas))
    for _, item in ipairs(horarios(resultado)) do table.insert(linhas, item) end
    for _, item in ipairs(totais(resultado)) do table.insert(linhas, item) end
    for _, item in ipairs(resumoPeriodo(resultado)) do table.insert(linhas, item) end
    for _, item in ipairs(evolucaoBanco(resultado)) do table.insert(linhas, item) end
    table.insert(linhas, titulo("alertas"))
    for _, aviso in ipairs(resultado.avisos_painel or {}) do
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
    if #(resultado.alertas or {}) == 0 then table.insert(linhas, ui.label({ text = tr("sem_alertas") })) end
    for _, alerta in ipairs(resultado.alertas or {}) do table.insert(linhas, ui.label({ text = i18n.tr("alerta." .. alerta) })) end
    if resultado.historico_desatualizado then
      table.insert(linhas, ui.label({ text = tr("historico_desatualizado"), color = "on_surface_variant" }))
    end
    for _, item in ipairs(historico(resultado)) do table.insert(linhas, item) end
  end
  panel.render(ui.column({ gap = 8, padding = 14, flexGrow = 1 }, {
    linhas[1],
    ui.column({ gap = 6 }, { linhas[2], periodo == "custom" and linhas[3] or ui.spacer({}), periodo == "custom" and linhas[4] or ui.spacer({}) }),
    ui.scroll({ gap = 8, flexGrow = 1 }, { table.unpack(linhas, periodo == "custom" and 5 or 3) }),
  }))
end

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
    resultado = type(recebido) == "table" and recebido.estado and recebido or { estado = "erro", erro = i18n.tr("erro.execucao") }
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
  resultado = noctalia.state.get("resultado")
  render()
  if not resultado then executar(false) end
end

function onAtualizar() executar(true) end
function onSete()
  periodo = "7"
  resultado = nil
  executar(false)
end
function onTrinta()
  periodo = "30"
  resultado = nil
  executar(false)
end
function onPersonalizado()
  periodo = "custom"
  resultado = nil
  render()
end
function onInicio(valor) inicioDigitado = valor end
function onFim(valor) fimDigitado = valor end
function onAplicar()
  if inicioDigitado == "" or fimDigitado == "" then
    resultado = { estado = "erro", erro = tr("datas_obrigatorias") }
    render()
    return
  end
  executar(false)
end
function onFechar() panel.close() end
