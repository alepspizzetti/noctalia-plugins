--!nonstrict
local script = noctalia.pluginDir() .. "/mousepulse.py"
local rules, draft, index, errorMessage, busy = {}, nil, nil, nil, false
local apps = {}
local revision = 0
local ids = {2, 3, 4, 5}
local names = {"Toque firme", "Toque suave", "Toque sutil", "Alerta duplo"}
local function call(args, callback)
  local cmd = {"python3", script}
  for _, item in ipairs(args) do table.insert(cmd, item) end
  return noctalia.runAsync(cmd, callback)
end
local function copy(r)
  local out = {}; for k, v in pairs(r) do out[k] = v end; return out
end
local function refreshApps()
  busy = true; errorMessage = nil; render()
  if not call({"apps"}, function(result)
    busy = false
    local data = noctalia.json.decode(result.stdout or "")
    if result.exitCode == 0 and type(data) == "table" then
      apps = data
    else
      errorMessage = "Não foi possível carregar os aplicativos detectados."
    end
    render()
  end) then busy = false; errorMessage = "Não foi possível carregar os aplicativos detectados."; render() end
end
local function appPicker()
  local options = {}
  local selected = -1
  if draft.app == "" then
    options[1] = "Selecione um aplicativo"
    selected = 0
  elseif not draft.app_exact then
    options[1] = "Filtro anterior: " .. draft.app
    selected = 0
  end
  local offset = #options
  for i, app in ipairs(apps) do
    table.insert(options, app)
    if draft.app_exact and app == draft.app then selected = i + offset - 1 end
  end
  if draft.app_exact and selected == -1 then
    table.insert(options, draft.app)
    selected = #options - 1
  end
  return ui.select({
    options = options,
    selectedIndex = selected,
    enabled = not busy and #apps > 0,
    flexGrow = 1,
    onChange = function(value)
      local app = apps[(tonumber(value) or -1) + 1 - offset]
      if app then
        draft.app = app
        draft.app_exact = true
        render()
      end
    end,
  })
end
local function save(nextRules)
  if busy then return end
  busy = true; errorMessage = nil; render()
  if not call({"save", "--json=" .. noctalia.json.encode({rules = nextRules})}, function(result)
    busy = false
    local data = noctalia.json.decode(result.stdout or "")
    if result.exitCode == 0 and type(data) == "table" and type(data.rules) == "table" then
      rules = data.rules; draft = nil; index = nil
    else errorMessage = type(data) == "table" and data.error or "Não foi possível salvar." end
    render()
  end) then busy = false; errorMessage = "Não foi possível iniciar o serviço."; render() end
end
function render()
  local items = {}
  if not draft then
    table.insert(items, ui.button({text="Nova regra", variant="primary", enabled=not busy, onClick=function()
      draft={app="",text="",waveform=5,["repeat"]=1,interval=300,enabled=true}; index=nil; revision=revision+1; refreshApps()
    end}))
    if #rules == 0 then table.insert(items,ui.label({text="Nenhuma regra configurada. Crie uma para começar.",color="on_surface_variant"})) end
    for i, r in ipairs(rules) do
      local n=i
      table.insert(items, ui.column({gap=5,padding=8}, {
        ui.label({text=r.app .. (r.text and r.text ~= "" and " · " .. r.text or ""),fontWeight="medium",maxLines=2}),
        ui.row({gap=8,align="center"}, {
          ui.toggle({checked=r.enabled,enabled=not busy,onChange=function(v)
            local nextRules={}; for j,x in ipairs(rules) do nextRules[j]=copy(x) end
            nextRules[n].enabled=v=="true"; save(nextRules)
          end}),
          ui.label({text=r.enabled and "Ativa" or "Pausada",flexGrow=1}),
          ui.button({text="Editar",enabled=not busy,onClick=function() index=n; draft=copy(r); revision=revision+1; refreshApps() end}),
          ui.button({text="Excluir",variant="destructive",onClick=function()
            local nextRules={}; for j,x in ipairs(rules) do if j~=n then table.insert(nextRules,x) end end; save(nextRules)
          end}),
        }),
      }))
    end
  else
    local selected=4; for i,id in ipairs(ids) do if id==draft.waveform then selected=i end end
    table.insert(items,ui.label({text="GATILHO",fontWeight="bold"}))
    table.insert(items,ui.label({text="Aplicativo detectado"}))
    table.insert(items,ui.row({gap=8}, {
      appPicker(),
      ui.button({text="Atualizar lista",enabled=not busy,onClick=refreshApps}),
    }))
    if #apps == 0 and not busy then
      table.insert(items,ui.label({text="Receba uma notificação do aplicativo e atualize a lista.",color="on_surface_variant",maxLines=2}))
    end
    table.insert(items,ui.label({text="Texto no título ou mensagem (opcional)"}))
    table.insert(items,ui.input({key="text"..revision,value=draft.text,placeholder="Ex.: reunião",onChange=function(v) draft.text=v end}))
    table.insert(items,ui.label({text="VIBRAÇÃO",fontWeight="bold"}))
    table.insert(items,ui.select({options=names,selectedIndex=selected-1,onChange=function(v) draft.waveform=ids[(tonumber(v) or 0)+1] or 5 end}))
    table.insert(items,ui.label({text="Repetições (1 a 5) e intervalo em milissegundos (100 a 3000)"}))
    table.insert(items,ui.row({gap=8},{
      ui.input({key="repeat"..revision,value=tostring(draft["repeat"]),onChange=function(v) draft["repeat"]=tonumber(v) or 0 end}),
      ui.input({key="interval"..revision,value=tostring(draft.interval),onChange=function(v) draft.interval=tonumber(v) or 0 end}),
    }))
    table.insert(items,ui.button({text="Testar vibração",enabled=not busy,onClick=function()
      busy=true; errorMessage=nil; render()
      if not call({"test","--waveform="..draft.waveform,"--repeat="..draft["repeat"],"--interval="..draft.interval},function(result)
        busy=false; local data=noctalia.json.decode(result.stdout or "")
        errorMessage=result.exitCode ~= 0 and (type(data)=="table" and data.error or "Falha no teste") or nil
        render()
      end) then busy=false; errorMessage="Falha no teste"; render() end
    end}))
    table.insert(items,ui.row({gap=8},{
      ui.button({text="Salvar",variant="primary",enabled=not busy and draft.app ~= "",onClick=function()
        local nextRules={}; for i,r in ipairs(rules) do nextRules[i]=r end
        if index then nextRules[index]=draft else table.insert(nextRules,draft) end; save(nextRules)
      end}),
      ui.button({text="Cancelar",onClick=function() draft=nil; errorMessage=nil; render() end}),
    }))
  end
  if errorMessage then table.insert(items,ui.label({text=errorMessage,color="error",maxLines=3})) end
  panel.render(ui.column({gap=10,padding=14,flexGrow=1},{
    ui.row({gap=8,align="center"},{ui.label({text="MousePulse",fontSize=18,fontWeight="bold",flexGrow=1}),ui.button({text="Fechar",onClick=function() panel.close() end})}),
    ui.label({text="Escolha quando e como o mouse vibra.",color="on_surface_variant"}),
    ui.scroll({gap=10,flexGrow=1},items),
  }))
end
function onOpen()
  draft=nil; errorMessage=nil; busy=true; render()
  if not call({"list"},function(result)
    busy=false; local data=noctalia.json.decode(result.stdout or "")
    if result.exitCode==0 and type(data)=="table" and type(data.rules)=="table" then rules=data.rules else errorMessage="Não foi possível carregar as regras." end
    render()
  end) then busy=false; errorMessage="Não foi possível carregar as regras."; render() end
end
