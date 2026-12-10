--!nonstrict
local i18n = require("./i18n.luau")
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"
local regras = {}
local indice = nil
local rascunho = nil
local valor = ""
local erro = nil
local ocupado = false
local revisao = 0
local sequencia = 0
local gatilhos = { "banco_abaixo", "banco_acima", "entrada_ausente", "saida_ausente" }
local acoes = { "notificacao", "painel" }

local function tr(chave)
  return i18n.tr("editor." .. chave)
end

local function copia(regra)
  local saida = {}
  for chave, dado in pairs(regra) do saida[chave] = dado end
  return saida
end

local function rotuloRegra(regra)
  if regra.gatilho == "legado_invalido" then return tr("legada") .. ": " .. regra.origem end
  local limite = regra.minutos or 0
  local descricao = regra.gatilho == "banco_abaixo" or regra.gatilho == "banco_acima"
    and string.format("%s%02d:%02d", regra.gatilho == "banco_abaixo" and "-" or "+", math.floor(limite / 60), limite % 60)
    or tostring(limite) .. " " .. tr("minutos")
  return tr(regra.gatilho) .. " " .. descricao .. " · " .. tr(regra.acao)
end

local function salvar(novas)
  if ocupado then return end
  ocupado = true
  erro = nil
  local aceito = noctalia.runAsync({ "python3", SCRIPT, "alertas-salvar", "--idioma=" .. i18n.backendIdioma,
    "--regras=" .. noctalia.json.encode(novas) }, function(resposta)
    ocupado = false
    local saida = noctalia.json.decode(resposta.stdout or "")
    if type(saida) == "table" and type(saida.regras) == "table" then
      regras = saida.regras
      rascunho = nil
      indice = nil
      noctalia.state.set("atualizar", noctalia.nowMs())
    else
      erro = type(saida) == "table" and saida.erro or tr("falha")
    end
    render()
  end)
  if not aceito then ocupado = false; erro = tr("falha") end
  render()
end

function render()
  local itens = {
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = tr("titulo"), fontSize = 16, fontWeight = "bold", flexGrow = 1 }),
      ui.button({ text = tr("fechar"), variant = "ghost", onClick = function() panel.close() end }),
    }),
    ui.label({ text = tr("descricao"), color = "on_surface_variant" }),
  }
  if not rascunho then
    table.insert(itens, ui.button({ text = tr("criar"), variant = "primary", enabled = not ocupado and #regras < 12,
      onClick = function()
        indice = nil
        sequencia = sequencia + 1
        rascunho = { id = tostring(noctalia.nowMs()) .. "-" .. tostring(sequencia), gatilho = "banco_abaixo", minutos = 60, acao = "notificacao", ativo = true }
        valor = "01:00"
        revisao = revisao + 1
        render()
      end }))
    if #regras == 0 then table.insert(itens, ui.label({ text = tr("vazio"), color = "on_surface_variant" })) end
    for posicao, regra in ipairs(regras) do
      local atual = posicao
      table.insert(itens, ui.column({ key = regra.id, gap = 4, padding = 8 }, {
        ui.label({ text = rotuloRegra(regra), maxLines = 2 }),
        ui.row({ gap = 8, align = "center" }, {
          ui.toggle({ checked = regra.ativo, enabled = not ocupado and regra.gatilho ~= "legado_invalido", onChange = function(checked)
            local novas = {}
            for n, item in ipairs(regras) do novas[n] = copia(item) end
            novas[atual].ativo = checked == "true"
            salvar(novas)
          end }),
          ui.label({ text = regra.ativo and tr("ativo") or tr("inativo"), flexGrow = 1, color = "on_surface_variant" }),
          ui.button({ text = tr("editar"), enabled = not ocupado, onClick = function()
            indice = atual
            rascunho = copia(regra)
            if rascunho.gatilho == "legado_invalido" then rascunho.gatilho = "banco_abaixo"; rascunho.minutos = 60; rascunho.ativo = true; rascunho.origem = nil end
            valor = rascunho.gatilho:sub(1, 6) == "banco_" and string.format("%02d:%02d", math.floor(rascunho.minutos / 60), rascunho.minutos % 60) or tostring(rascunho.minutos)
            revisao = revisao + 1
            render()
          end }),
          ui.button({ text = tr("remover"), variant = "destructive", enabled = not ocupado, onClick = function()
            local novas = {}
            for n, item in ipairs(regras) do if n ~= atual then table.insert(novas, item) end end
            salvar(novas)
          end }),
        }),
      }))
    end
  else
    local banco = rascunho.gatilho:sub(1, 6) == "banco_"
    local nomes = {}
    for _, chave in ipairs(gatilhos) do table.insert(nomes, tr(chave)) end
    local nomesAcoes = { tr("notificacao"), tr("painel") }
    local indiceGatilho = 1
    for n, chave in ipairs(gatilhos) do if chave == rascunho.gatilho then indiceGatilho = n end end
    table.insert(itens, ui.label({ text = tr("gatilho"), fontWeight = "medium" }))
    table.insert(itens, ui.select({ options = nomes, selectedIndex = indiceGatilho - 1, enabled = not ocupado, onChange = function(escolha)
      local n = (tonumber(escolha) or -1) + 1
      if gatilhos[n] then
        rascunho.gatilho = gatilhos[n]
        valor = n <= 2 and "01:00" or "10"
        revisao = revisao + 1
        render()
      end
    end }))
    table.insert(itens, ui.label({ text = banco and tr("limite") or tr("duracao"), fontWeight = "medium" }))
    table.insert(itens, ui.input({ key = "valor-" .. revisao, value = valor, placeholder = banco and "H:MM" or "0–60", enabled = not ocupado, onChange = function(novo) valor = novo end }))
    table.insert(itens, ui.label({ text = tr("acao"), fontWeight = "medium" }))
    table.insert(itens, ui.select({ options = nomesAcoes, selectedIndex = rascunho.acao == "painel" and 1 or 0, enabled = not ocupado, onChange = function(escolha)
      rascunho.acao = tonumber(escolha) == 1 and "painel" or "notificacao"
    end }))
    table.insert(itens, ui.row({ gap = 8 }, {
      ui.button({ text = tr("salvar"), variant = "primary", enabled = not ocupado, onClick = function()
        local minutos
        if banco then
          local horas, mins = valor:match("^(%d%d?%d?):(%d%d)$")
          if horas and mins and tonumber(mins) < 60 then minutos = tonumber(horas) * 60 + tonumber(mins) end
          if not minutos or minutos < 1 or minutos > 59999 then erro = tr("valor_invalido"); render(); return end
        else
          if valor:match("^%d%d?$") then minutos = tonumber(valor) end
          if not minutos or minutos > 60 then erro = tr("valor_invalido"); render(); return end
        end
        rascunho.minutos = minutos
        local novas = {}
        for n, item in ipairs(regras) do novas[n] = item end
        if indice then novas[indice] = rascunho else table.insert(novas, rascunho) end
        salvar(novas)
      end }),
      ui.button({ text = tr("cancelar"), variant = "ghost", onClick = function() rascunho = nil; erro = nil; render() end }),
    }))
  end
  if erro then table.insert(itens, ui.label({ text = erro, color = "error", maxLines = 3 })) end
  panel.render(ui.column({ gap = 10, padding = 14, flexGrow = 1 }, {
    itens[1], itens[2], ui.scroll({ gap = 8, flexGrow = 1 }, { table.unpack(itens, 3) }),
  }))
end

function onOpen(_context)
  regras, rascunho, indice, erro = {}, nil, nil, nil
  render()
  ocupado = true
  local aceito = noctalia.runAsync({ "python3", SCRIPT, "alertas-listar", "--idioma=" .. i18n.backendIdioma }, function(resposta)
    ocupado = false
    local saida = noctalia.json.decode(resposta.stdout or "")
    if type(saida) == "table" and type(saida.regras) == "table" then regras = saida.regras else erro = type(saida) == "table" and saida.erro or tr("falha") end
    render()
  end)
  if not aceito then ocupado = false; erro = tr("falha"); render() end
end
