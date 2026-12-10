--!nonstrict
local SCRIPT = noctalia.pluginDir() .. "/pontomais.py"

local credenciais = { cpf = false, senha = false }
local cpfDigitado = ""
local senhaDigitada = ""
local revisao = 0
local ocupado = false
local mensagem = nil
local preferencias = { lembretes = false, antecedencia = 5, atraso = 10, sincronizacao_min = 5 }

local function linhaDeStatus(chave, cadastrado)
  local texto = cadastrado and noctalia.tr("painel.cadastrado") or noctalia.tr("painel.nao_cadastrado")
  return ui.row({ gap = 8, align = "center" }, {
    ui.label({ text = noctalia.tr(chave), color = "on_surface_variant", flexGrow = 1 }),
    ui.label({ text = texto, color = cadastrado and "primary" or "on_surface_variant" }),
  })
end

local function campo(chave, titulo, props)
  props.key = chave .. revisao
  props.enabled = not ocupado
  return ui.column({ gap = 6 }, {
    ui.label({ text = noctalia.tr(titulo), fontWeight = "medium", color = "on_surface_variant" }),
    ui.input(props),
  })
end

local function campoCpf()
  local placeholder = credenciais.cpf and noctalia.tr("painel.trocar") or "000.000.000-00"
  return campo("cpf", "painel.cpf", { placeholder = placeholder, onChange = "onCpf" })
end

local function campoSenha()
  local placeholder = credenciais.senha and noctalia.tr("painel.trocar") or noctalia.tr("painel.senha")
  return campo("senha", "painel.senha", {
    placeholder = placeholder,
    password = true,
    onChange = "onSenha",
    onSubmit = "onSalvar",
  })
end

local function botoes()
  local temTexto = cpfDigitado ~= "" or senhaDigitada ~= ""
  local temCredencial = credenciais.cpf or credenciais.senha
  return ui.row({ gap = 8, align = "center" }, {
    ui.button({
      text = noctalia.tr("painel.salvar"),
      variant = "primary",
      enabled = temTexto and not ocupado,
      onClick = "onSalvar",
    }),
    ui.button({
      text = noctalia.tr("painel.apagar"),
      variant = "destructive",
      enabled = temCredencial and not ocupado,
      onClick = "onApagar",
    }),
    ui.spacer({ flexGrow = 1 }),
    ui.button({ text = noctalia.tr("painel.fechar"), variant = "ghost", onClick = "onFechar" }),
  })
end

local function rotuloDeMensagem()
  if ocupado then
    return ui.label({ text = noctalia.tr("painel.verificando"), color = "on_surface_variant" })
  end
  if not mensagem then
    return ui.spacer({})
  end
  return ui.label({ text = mensagem.texto, color = mensagem.erro and "error" or "primary", maxLines = 4 })
end

local function controleMinutos(chave, menor, maior)
  return ui.column({ gap = 2 }, {
    ui.row({ gap = 8 }, {
      ui.label({ text = noctalia.tr("painel." .. chave), color = "on_surface_variant", flexGrow = 1 }),
      ui.label({ text = tostring(preferencias[chave]) .. " min", color = "on_surface" }),
    }),
    ui.slider({ min = menor, max = maior, step = 1, value = preferencias[chave], enabled = not ocupado,
                onChange = "on" .. chave }),
  })
end

local function controles()
  return ui.column({ gap = 8 }, {
    ui.separator({}),
    ui.label({ text = noctalia.tr("painel.preferencias"), fontWeight = "bold" }),
    ui.row({ gap = 8, align = "center" }, {
      ui.label({ text = noctalia.tr("painel.lembretes"), flexGrow = 1 }),
      ui.toggle({ checked = preferencias.lembretes, enabled = not ocupado, onChange = "onLembretes" }),
    }),
    controleMinutos("antecedencia", 0, 15),
    controleMinutos("atraso", 0, 30),
    controleMinutos("sincronizacao_min", 5, 60),
    ui.button({ text = noctalia.tr("painel.salvar_preferencias"), variant = "primary",
                enabled = not ocupado, onClick = "onSalvarPreferencias" }),
  })
end

local function render()
  panel.render(ui.column({ gap = 10, padding = 12, flexGrow = 1 }, {
    ui.label({ text = noctalia.tr("painel.titulo"), fontSize = 16, fontWeight = "bold", color = "on_surface" }),
    ui.scroll({ gap = 10, flexGrow = 1 }, {
      ui.column({ gap = 4 }, {
        linhaDeStatus("painel.cpf", credenciais.cpf),
        linhaDeStatus("painel.senha", credenciais.senha),
      }),
      campoCpf(), campoSenha(), botoes(), controles(), rotuloDeMensagem(),
    }),
  }))
end

local function decodificar(resposta)
  local saida = noctalia.json.decode(resposta.stdout or "")
  return type(saida) == "table" and saida or nil
end

local function mensagemDoResultado(resultado)
  if resultado.estado == "erro" then
    return { texto = noctalia.tr("painel.falha", { erro = resultado.erro }), erro = true }
  end
  if resultado.estado == "sem_credenciais" then
    return { texto = noctalia.tr("painel.incompleto"), erro = true }
  end
  return { texto = noctalia.trp("painel.login_ok", #resultado.batidas), erro = false }
end

local function limparCampos()
  cpfDigitado = ""
  senhaDigitada = ""
  revisao = revisao + 1
end

local function avisarWidget()
  noctalia.state.set("atualizar", noctalia.nowMs())
end

local function aplicarSaida(saida)
  if not saida then
    mensagem = { texto = noctalia.tr("painel.falha_execucao"), erro = true }
    return
  end
  credenciais = saida.credenciais or credenciais
  if type(saida.preferencias) == "table" then preferencias = saida.preferencias end
  if saida.resultado then
    mensagem = mensagemDoResultado(saida.resultado)
  end
  if saida.gravado then
    limparCampos()
  end
end

local function executar(argv, aposConcluir)
  if ocupado then
    return
  end
  ocupado = true
  render()
  local aceito = noctalia.runAsync(argv, function(resposta)
    ocupado = false
    aposConcluir(decodificar(resposta))
    render()
  end)
  if not aceito then
    ocupado = false
    aplicarSaida(nil)
    render()
  end
end

local function argvSalvar()
  local argv = { "python3", SCRIPT, "salvar" }
  if cpfDigitado ~= "" then
    table.insert(argv, "--cpf=" .. cpfDigitado)
  end
  if senhaDigitada ~= "" then
    table.insert(argv, "--senha=" .. senhaDigitada)
  end
  return argv
end

function onOpen(_context)
  limparCampos()
  mensagem = nil
  render()
  executar({ "python3", SCRIPT, "status" }, aplicarSaida)
end

function onClose()
  limparCampos()
  mensagem = nil
end

function onCpf(valor)
  cpfDigitado = valor
  render()
end

function onSenha(valor)
  senhaDigitada = valor
  render()
end

function onSalvar()
  if cpfDigitado == "" and senhaDigitada == "" then
    return
  end
  executar(argvSalvar(), function(saida)
    aplicarSaida(saida)
    avisarWidget()
  end)
end

function onApagar()
  executar({ "python3", SCRIPT, "apagar" }, function(saida)
    aplicarSaida(saida)
    if saida and not saida.resultado then
      mensagem = { texto = noctalia.tr("painel.apagado"), erro = false }
    end
    avisarWidget()
  end)
end

function onFechar()
  panel.close()
end

function onLembretes(valor) preferencias.lembretes = valor == "true"; render() end
function onantecedencia(valor) preferencias.antecedencia = tonumber(valor) or preferencias.antecedencia; render() end
function onatraso(valor) preferencias.atraso = tonumber(valor) or preferencias.atraso; render() end
function onsincronizacao_min(valor) preferencias.sincronizacao_min = tonumber(valor) or preferencias.sincronizacao_min; render() end

function onSalvarPreferencias()
  local argv = { "python3", SCRIPT, "configurar", "--lembretes=" .. tostring(preferencias.lembretes),
    "--antecedencia=" .. tostring(preferencias.antecedencia), "--atraso=" .. tostring(preferencias.atraso),
    "--sincronizacao-min=" .. tostring(preferencias.sincronizacao_min) }
  executar(argv, function(saida)
    if not saida or type(saida.preferencias) ~= "table" then
      mensagem = { texto = saida and saida.erro or noctalia.tr("painel.falha_execucao"), erro = true }
      return
    end
    preferencias = saida.preferencias
    mensagem = { texto = noctalia.tr("painel.preferencias_salvas"), erro = false }
    noctalia.state.set("preferencias", preferencias)
  end)
end
