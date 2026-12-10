--!nonstrict
local idioma = noctalia.getConfig("idioma")
if idioma ~= "en" and idioma ~= "pt-BR" then
  local efetivo = noctalia.tr("backend.idioma")
  return { tr = noctalia.tr, trp = noctalia.trp,
    backendIdioma = efetivo == "pt-BR" and "pt-BR" or "en" }
end

local bruto = noctalia.readFile(noctalia.pluginDir() .. "/translations/" .. idioma .. ".json")
local mensagens = bruto and noctalia.json.decode(bruto) or nil
if type(mensagens) ~= "table" then
  return { tr = noctalia.tr, trp = noctalia.trp, backendIdioma = idioma }
end

local function buscar(chave)
  local valor = mensagens
  for parte in string.gmatch(chave, "[^.]+") do
    valor = type(valor) == "table" and valor[parte] or nil
  end
  return valor
end

local function substituir(texto, valores)
  if type(texto) ~= "string" then return nil end
  if type(valores) ~= "table" then return texto end
  return (string.gsub(texto, "{([%w_]+)}", function(chave)
    return valores[chave] ~= nil and tostring(valores[chave]) or "{" .. chave .. "}"
  end))
end

local function tr(chave, valores)
  return substituir(buscar(chave), valores) or chave
end

local function trp(chave, quantidade, valores)
  local dados = { count = quantidade }
  for nome, valor in pairs(valores or {}) do dados[nome] = valor end
  return substituir(buscar(chave .. (quantidade == 1 and ".one" or ".other")), dados)
    or substituir(buscar(chave), dados) or chave
end

return { tr = tr, trp = trp, backendIdioma = idioma }
