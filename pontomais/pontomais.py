#!/usr/bin/env python3
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

API_URL = "https://api.pontomais.com.br"
API_VERSION = "2"
ORIGEM = "https://app2.pontomais.com.br"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"
TIMEOUT_REDE = 15
TTL_PADRAO = 300
TTL_HISTORICO = 1800
JORNADA_PADRAO = "8:48"
SERVICO_KEYRING = "pontomais"
NOME_CACHE = "noctalia-pontomais"
IDIOMA = "pt-BR"

MENSAGENS = {
    "pt-BR": {
        "jornada_formato": "Jornada inválida: {valor!r}. Use o formato H:MM, por exemplo 8:48.",
        "jornada_minutos": "Jornada inválida: {valor!r}. Os minutos devem estar entre 0 e 59.",
        "keyring_consulta": "Não foi possível consultar o keyring (secret-tool).",
        "credencial_ausente": "Credencial '{atributo}' não encontrada no keyring. Veja o README.",
        "keyring_acesso": "Não foi possível acessar o keyring (secret-tool).",
        "keyring_gravacao": "Não foi possível gravar no keyring.",
        "sem_rede": "Sem conexão com o Pontomais.",
        "resposta_inesperada": "Resposta inesperada do Pontomais.",
        "nao_autorizado": "Não autorizado pelo Pontomais (login ou sessão inválidos).",
        "limite_requisicoes": "Pontomais limitou as requisições (HTTP 429). Tente de novo em instantes.",
        "http": "Pontomais respondeu HTTP {codigo}.",
        "login_recusado": "Login recusado pelo Pontomais: verifique o CPF e a senha no keyring.",
        "historico_indisponivel": "Histórico indisponível no Pontomais.",
        "notificacao_entrada": "Confira sua batida de entrada.",
        "notificacao_saida": "Confira sua batida de saída.",
        "alerta_banco": "O saldo oficial do banco atingiu o limite configurado.",
        "alerta_invalido": "Alerta {numero} inválido. Use banco <= -02:00, banco >= +03:00, entrada +5m ou saida +10m.",
        "alertas_limite": "Use no máximo 12 alertas, com até 64 caracteres cada.",
        "regra_invalida": "Regra inválida. Confira gatilho, valor e ação.",
        "regras_leitura": "Não foi possível ler as regras de alerta.",
        "datas_obrigatorias": "Informe início e fim no formato AAAA-MM-DD.",
        "datas_invalidas": "Datas inválidas: use AAAA-MM-DD.",
        "dias_invalidos": "Escolha 7 ou 30 dias.",
        "intervalo_invalido": "O intervalo deve ter de 1 a 30 dias e terminar até hoje.",
        "cache_ausente": "Ainda não há batidas em cache para hoje.",
        "falha_inesperada": "Falha inesperada ({tipo}).",
        "cpf_invalido": "CPF inválido: informe os 11 dígitos.",
        "credenciais_vazias": "Informe o CPF, a senha ou os dois.",
        "rotulo_senha": "Pontomais senha",
    },
    "en": {
        "jornada_formato": "Invalid workload: {valor!r}. Use H:MM, for example 8:48.",
        "jornada_minutos": "Invalid workload: {valor!r}. Minutes must be between 0 and 59.",
        "keyring_consulta": "Could not query the keyring (secret-tool).",
        "credencial_ausente": "Credential '{atributo}' was not found in the keyring. See the README.",
        "keyring_acesso": "Could not access the keyring (secret-tool).",
        "keyring_gravacao": "Could not save to the keyring.",
        "sem_rede": "Cannot connect to Pontomais.",
        "resposta_inesperada": "Unexpected response from Pontomais.",
        "nao_autorizado": "Pontomais denied access (invalid login or session).",
        "limite_requisicoes": "Pontomais rate limited the requests (HTTP 429). Try again shortly.",
        "http": "Pontomais returned HTTP {codigo}.",
        "login_recusado": "Pontomais rejected the login: check the CPF and password in the keyring.",
        "historico_indisponivel": "Pontomais history is unavailable.",
        "notificacao_entrada": "Check your clock-in punch.",
        "notificacao_saida": "Check your clock-out punch.",
        "alerta_banco": "The official time bank balance reached the configured threshold.",
        "alerta_invalido": "Invalid alert {numero}. Use banco <= -02:00, banco >= +03:00, entrada +5m, or saida +10m.",
        "alertas_limite": "Use at most 12 alerts, up to 64 characters each.",
        "regra_invalida": "Invalid rule. Check trigger, value, and action.",
        "regras_leitura": "Could not read alert rules.",
        "datas_obrigatorias": "Enter start and end dates in YYYY-MM-DD format.",
        "datas_invalidas": "Invalid dates: use YYYY-MM-DD.",
        "dias_invalidos": "Choose 7 or 30 days.",
        "intervalo_invalido": "The range must span 1 to 30 days and end no later than today.",
        "cache_ausente": "No punches have been cached for today yet.",
        "falha_inesperada": "Unexpected failure ({tipo}).",
        "cpf_invalido": "Invalid CPF: enter all 11 digits.",
        "credenciais_vazias": "Enter the CPF, password, or both.",
        "rotulo_senha": "Pontomais password",
    },
}


def mensagem(chave, **valores):
    return MENSAGENS[IDIOMA][chave].format(**valores)


class ErroPontomais(Exception):
    pass


class ErroLogin(ErroPontomais):
    pass


class ErroRede(ErroPontomais):
    pass


class ErroCredenciais(ErroPontomais):
    pass


class ErroSemCredenciais(ErroCredenciais):
    pass


def erro_login(chave):
    erro = ErroLogin(mensagem(chave))
    erro.codigo = chave
    return erro


def parse_duracao(texto):
    casado = re.fullmatch(r"\s*(\d{1,2})\s*(?:[:hH]\s*(\d{1,2})\s*m?)?\s*", texto or "")
    if not casado:
        raise ErroPontomais(mensagem("jornada_formato", valor=texto))
    horas, minutos = int(casado.group(1)), int(casado.group(2) or 0)
    if minutos > 59:
        raise ErroPontomais(mensagem("jornada_minutos", valor=texto))
    return horas * 60 + minutos


def formatar_duracao(minutos):
    horas, resto = divmod(abs(minutos), 60)
    return f"{horas}h{resto:02d}"


def formatar_saldo(minutos):
    return ("+" if minutos > 0 else "-" if minutos < 0 else "") + formatar_duracao(minutos)


def formatar_horario(momento):
    return momento.strftime("%H:%M")


def parse_horario(texto, dia):
    hora, minuto = (int(parte) for parte in texto.split(":")[:2])
    return datetime(dia.year, dia.month, dia.day, hora, minuto)


def somar_trabalhado(batidas, agora):
    total = timedelta()
    for indice in range(0, len(batidas), 2):
        entrada = batidas[indice]
        saida = batidas[indice + 1] if indice + 1 < len(batidas) else agora
        total += max(saida - entrada, timedelta())
    return int(total.total_seconds() // 60)


def definir_estado(batidas, restante):
    if not batidas:
        return "sem_batidas"
    aberto = len(batidas) % 2 == 1
    if restante > 0:
        return "trabalhando" if aberto else "fora"
    return "excedente" if aberto else "encerrada"


def calcular(batidas, agora, jornada_min, origem_jornada="configurada", banco_min=None, offline=False, periodos=None):
    agora = agora.replace(second=0, microsecond=0)
    batidas = sorted(batidas)
    trabalhado = somar_trabalhado(batidas, agora)
    restante = jornada_min - trabalhado
    estado = definir_estado(batidas, restante)
    pausa = pausa_planejada_restante(periodos, batidas, agora) if restante > 0 else 0
    ate_saida = restante + pausa
    saida = agora + timedelta(minutes=ate_saida) if estado in ("trabalhando", "fora") else None
    resultado = montar_resultado(estado, batidas, trabalhado, restante, jornada_min, saida, origem_jornada, banco_min)
    if offline and estado == "encerrada" and periodos and horario_valido(periodos[-1].get("saida")):
        ultimo = parse_horario(periodos[-1]["saida"], agora.date())
        if batidas[-1] >= ultimo:
            resultado["barra"] = "~" + resultado["barra"]
    return resultado


def pausa_planejada_restante(periodos, batidas, agora):
    if not isinstance(periodos, list) or len(periodos) < 2:
        return 0
    convertidos = [{"enter_time": p.get("entrada"), "leave_time": p.get("saida")}
                   for p in periodos if isinstance(p, dict)]
    if len(convertidos) != len(periodos) or minutos_dos_periodos(convertidos) is None:
        return 0
    limites = []
    for anterior, proximo in zip(periodos, periodos[1:]):
        fim = parse_horario(anterior["saida"], agora.date())
        inicio = parse_horario(proximo["entrada"], agora.date())
        if inicio <= fim or (limites and fim < limites[-1][1]):
            return 0
        limites.append((fim, inicio))
    concluidos = max(0, (len(batidas) - 1) // 2)
    return sum(max(0, int((inicio - max(agora, fim)).total_seconds() // 60))
               for fim, inicio in limites[concluidos:] if inicio > agora)


def texto_da_barra(estado, restante):
    if estado == "sem_batidas":
        return "--"
    if restante > 0:
        return formatar_duracao(restante)
    return "+" + formatar_duracao(-restante)


def montar_resultado(estado, batidas, trabalhado, restante, jornada_min, saida, origem_jornada, banco_min):
    return {
        "estado": estado,
        "barra": texto_da_barra(estado, restante),
        "batidas": [formatar_horario(batida) for batida in batidas],
        "trabalhado": formatar_duracao(trabalhado),
        "restante": formatar_duracao(restante) if restante > 0 else None,
        "excedente": formatar_duracao(-restante) if restante <= 0 and batidas else None,
        "saida_prevista": formatar_horario(saida) if saida else None,
        "jornada": formatar_duracao(jornada_min),
        "jornada_origem": origem_jornada,
        "banco_horas": ("+" if banco_min > 0 else "-" if banco_min < 0 else "") + formatar_duracao(banco_min) if banco_min is not None else None,
        "trabalhado_min": trabalhado,
        "restante_min": restante,
        "banco_min": banco_min,
    }


def montar_erro(mensagem):
    return {"estado": "erro", "barra": "!", "erro": mensagem}


def montar_sem_credenciais(mensagem):
    return {"estado": "sem_credenciais", "barra": "!", "erro": mensagem}


def pasta_cache():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(Path.home(), ".cache")
    return Path(base) / NOME_CACHE


def arquivo_cache():
    return pasta_cache() / "estado.json"


def carregar_cache():
    try:
        return json.loads(arquivo_cache().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def salvar_cache(cache):
    pasta = pasta_cache()
    pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(pasta, 0o700)
    destino = arquivo_cache()
    temporario = destino.with_suffix(".tmp")
    descritor = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descritor, 0o600)
    with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
        json.dump(cache, arquivo)
    os.replace(temporario, destino)


def arquivo_settings():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "noctalia/settings.toml"


def arquivo_regras():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "noctalia-pontomais/alertas.json"


def backup_settings():
    return arquivo_regras().parent / "backups/settings.toml.pre-alert-editor"


def validar_regras(regras):
    if not isinstance(regras, list) or len(regras) > 12:
        raise ErroPontomais(mensagem("alertas_limite"))
    ids = set()
    for regra in regras:
        if not isinstance(regra, dict) or not isinstance(regra.get("id"), str) or not 1 <= len(regra["id"]) <= 64 or regra["id"] in ids:
            raise ErroPontomais(mensagem("regra_invalida"))
        ids.add(regra["id"])
        if regra.get("gatilho") == "legado_invalido":
            if regra.get("ativo") is not False or not isinstance(regra.get("origem"), str):
                raise ErroPontomais(mensagem("regra_invalida"))
            continue
        gatilho = regra.get("gatilho")
        minutos = regra.get("minutos")
        if (gatilho not in ("banco_abaixo", "banco_acima", "entrada_ausente", "saida_ausente")
                or regra.get("acao") not in ("notificacao", "painel")
                or type(regra.get("ativo")) is not bool or type(minutos) is not int
                or (gatilho.startswith("banco_") and not 1 <= minutos <= 59999)
                or (gatilho.endswith("_ausente") and not 0 <= minutos <= 60)):
            raise ErroPontomais(mensagem("regra_invalida"))
    return regras


def salvar_regras(regras):
    validar_regras(regras)
    destino = arquivo_regras()
    try:
        anteriores = {r["id"]: r for r in json.loads(destino.read_text(encoding="utf-8"))} if destino.exists() else {}
    except (OSError, ValueError, TypeError, KeyError):
        raise ErroPontomais(mensagem("regras_leitura"))
    destino.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destino.parent, 0o700)
    temporario = destino.with_suffix(".tmp")
    descritor = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descritor, 0o600)
    with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
        json.dump(regras, arquivo, ensure_ascii=False)
    os.replace(temporario, destino)
    novas = {r["id"]: r for r in regras}
    alteradas = {identificador for identificador, antiga in anteriores.items() if novas.get(identificador) != antiga}
    if alteradas:
        cache = carregar_cache()
        travas = cache.get("travas_regras")
        if isinstance(travas, dict):
            for identificador in alteradas:
                travas.pop(identificador, None)
            salvar_cache(cache)


def carregar_regras():
    destino = arquivo_regras()
    if destino.exists():
        try:
            return validar_regras(json.loads(destino.read_text(encoding="utf-8")))
        except (OSError, ValueError, ErroPontomais):
            raise ErroPontomais(mensagem("regras_leitura"))
    settings = arquivo_settings()
    try:
        dados = tomllib.loads(settings.read_text(encoding="utf-8")) if settings.exists() else {}
    except (OSError, ValueError):
        raise ErroPontomais(mensagem("regras_leitura"))
    antigos = dados.get("plugin_settings", {}).get("alepspizzetti/pontomais", {}).get("alertas", [])
    if not isinstance(antigos, list):
        raise ErroPontomais(mensagem("regras_leitura"))
    if settings.exists():
        backup = backup_settings()
        backup.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(backup.parent, 0o700)
        if not backup.exists():
            shutil.copy2(settings, backup)
            os.chmod(backup, 0o600)
    preferencias = arquivo_regras().parent / "preferencias.json"
    if preferencias.exists():
        backup = backup_settings().parent / "preferencias.json.pre-alert-editor"
        if not backup.exists():
            shutil.copy2(preferencias, backup)
            os.chmod(backup, 0o600)
    regras = []
    for texto in antigos:
        parsed, erros = validar_alertas([texto])
        regra = {"id": uuid.uuid4().hex, "acao": "notificacao", "ativo": True}
        if erros:
            regra.update(gatilho="legado_invalido", origem=str(texto), ativo=False)
        elif parsed[0][0] == "banco":
            regra.update(gatilho="banco_abaixo" if parsed[0][1] == "<=" else "banco_acima", minutos=abs(parsed[0][2]))
        else:
            regra.update(gatilho=parsed[0][0] + "_ausente", minutos=parsed[0][2])
        regras.append(regra)
    salvar_regras(regras)
    return regras


def ler_segredo(atributo):
    try:
        resultado = subprocess.run(
            ["secret-tool", "lookup", "service", SERVICO_KEYRING, "attribute", atributo],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_REDE,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ErroCredenciais(mensagem("keyring_consulta")) from None
    valor = resultado.stdout.rstrip("\n")
    if resultado.returncode != 0 or not valor:
        raise ErroSemCredenciais(mensagem("credencial_ausente", atributo=atributo))
    return valor


def segredo_existe(atributo):
    try:
        ler_segredo(atributo)
    except ErroSemCredenciais:
        return False
    return True


def executar_secret_tool(argumentos, entrada=None):
    try:
        return subprocess.run(
            ["secret-tool", *argumentos],
            input=entrada,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_REDE,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ErroCredenciais(mensagem("keyring_acesso")) from None


def gravar_segredo(atributo, rotulo, valor):
    argumentos = ["store", f"--label={rotulo}", "service", SERVICO_KEYRING, "attribute", atributo]
    if executar_secret_tool(argumentos, valor).returncode != 0:
        raise ErroCredenciais(mensagem("keyring_gravacao"))


def apagar_segredo(atributo):
    executar_secret_tool(["clear", "service", SERVICO_KEYRING, "attribute", atributo])


def normalizar_login(cpf):
    digitos = re.sub(r"\D", "", cpf)
    return digitos if len(digitos) == 11 else cpf.strip()


def cabecalhos_base():
    return {
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Api-Version": API_VERSION,
        "Origin": ORIGEM,
        "Referer": ORIGEM + "/",
        "User-Agent": USER_AGENT,
    }


def cabecalhos_autenticados(sessao):
    cabecalhos = cabecalhos_base()
    cabecalhos.update(
        {
            "access-token": sessao["token"],
            "client": sessao["client"],
            "uid": sessao["uid"],
            "token-type": "Bearer",
            "uuid": sessao["uuid"],
        }
    )
    return cabecalhos


def requisitar(metodo, caminho, cabecalhos, corpo=None):
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    requisicao = urllib.request.Request(API_URL + caminho, data=dados, headers=cabecalhos, method=metodo)
    try:
        with urllib.request.urlopen(requisicao, timeout=TIMEOUT_REDE) as resposta:
            return json.loads(resposta.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as erro:
        raise traduzir_erro_http(erro) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErroRede(mensagem("sem_rede")) from None
    except ValueError:
        raise ErroRede(mensagem("resposta_inesperada")) from None


def traduzir_erro_http(erro):
    if erro.code in (401, 403):
        return erro_login("nao_autorizado")
    if erro.code == 429:
        return ErroRede(mensagem("limite_requisicoes"))
    return ErroRede(mensagem("http", codigo=erro.code))


def fazer_login():
    login = normalizar_login(ler_segredo("cpf"))
    resposta = requisitar(
        "POST", "/api/auth/sign_in", cabecalhos_base(), {"login": login, "password": ler_segredo("password")}
    )
    if not resposta.get("token") or not resposta.get("client_id"):
        raise erro_login("login_recusado")
    dados = resposta.get("data") or {}
    return {
        "token": resposta["token"],
        "client": resposta["client_id"],
        "uid": dados.get("login") or login,
        "uuid": str(uuid.uuid4()),
    }


def consultar_batidas(sessao, dia):
    parametros = urllib.parse.urlencode(
        {"start_date": dia.isoformat(), "end_date": dia.isoformat(), "attributes": "time_cards"}
    )
    resposta = requisitar("GET", f"/api/time_cards/work_days/current?{parametros}", cabecalhos_autenticados(sessao))
    return extrair_batidas(resposta, dia)


def minutos_de_segundos(valor):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return None
    if valor % 60 != 0:
        return None
    return int(valor // 60)


def minutos_dos_periodos(periodos):
    if not isinstance(periodos, list) or not periodos:
        return None
    total = 0
    for periodo in periodos:
        if not isinstance(periodo, dict):
            return None
        entrada, saida = periodo.get("enter_time"), periodo.get("leave_time")
        if not all(isinstance(h, str) and re.fullmatch(r"\d{2}:\d{2}", h) for h in (entrada, saida)):
            return None
        try:
            inicio = parse_horario(entrada, date(2000, 1, 1))
            fim = parse_horario(saida, date(2000, 1, 1))
        except ValueError:
            return None
        duracao = int((fim - inicio).total_seconds() // 60) % 1440
        if duracao == 0:
            return None
        total += duracao
    return total if 0 < total <= 1440 else None


def extrair_jornada(resposta, dia):
    work_day = resposta.get("work_day") if isinstance(resposta, dict) else None
    if not isinstance(work_day, dict) or work_day.get("date") != dia.isoformat():
        return None
    shift_time = minutos_de_segundos(work_day.get("shift_time"))
    shift_day = work_day.get("shift_day")
    periodos = minutos_dos_periodos(shift_day.get("periods")) if isinstance(shift_day, dict) else None
    if shift_time is not None and 0 < shift_time <= 1440:
        return shift_time if periodos is None or periodos == shift_time else None
    return periodos


def consultar_jornada(sessao, dia):
    resposta = requisitar("GET", f"/api/time_card_control/current/work_days/{dia.isoformat()}", cabecalhos_autenticados(sessao))
    return extrair_jornada(resposta, dia)


def extrair_periodos(resposta, dia):
    work_day = resposta.get("work_day") if isinstance(resposta, dict) else None
    if not isinstance(work_day, dict) or work_day.get("date") != dia.isoformat():
        return None
    shift_day = work_day.get("shift_day")
    periodos = shift_day.get("periods") if isinstance(shift_day, dict) else None
    duracao = minutos_dos_periodos(periodos)
    if duracao is None:
        return None
    shift_time = minutos_de_segundos(work_day.get("shift_time"))
    if shift_time is not None and shift_time != duracao:
        return None
    return [{"entrada": p["enter_time"], "saida": p["leave_time"]} for p in periodos]


def extrair_totais(resposta, dia):
    work_day = resposta.get("work_day") if isinstance(resposta, dict) else None
    if not isinstance(work_day, dict) or work_day.get("date") != dia.isoformat():
        return {"estado": "indisponivel"}
    status = work_day.get("process_status")
    if not isinstance(status, dict) or status.get("name") != "Processada":
        return {"estado": "processando" if isinstance(status, dict) else "indisponivel"}
    campos = {"regular": "regular_time", "extra": "extra_time", "faltante": "missing_time", "banco_dia": "time_balance"}
    totais = {nome: minutos_de_segundos(work_day.get(chave)) for nome, chave in campos.items()}
    return {"estado": "oficial", **{nome: (formatar_saldo(valor) if nome == "banco_dia" else formatar_duracao(valor)) if valor is not None else None for nome, valor in totais.items()},
            **{nome + "_min": valor for nome, valor in totais.items()}}


def consultar_dia(sessao, dia):
    resposta = requisitar("GET", f"/api/time_card_control/current/work_days/{dia.isoformat()}", cabecalhos_autenticados(sessao))
    return {"jornada_min": extrair_jornada(resposta, dia), "periodos": extrair_periodos(resposta, dia), "totais": extrair_totais(resposta, dia)}


def extrair_banco(resposta):
    employee = resposta.get("employee") if isinstance(resposta, dict) else None
    if not isinstance(employee, dict):
        return None
    return minutos_de_segundos(employee.get("time_balance"))


def consultar_banco(sessao):
    resposta = requisitar("GET", "/api/employees/current", cabecalhos_autenticados(sessao))
    return extrair_banco(resposta)


def extrair_status(resposta):
    statuses = resposta.get("statuses") if isinstance(resposta, dict) else None
    if not isinstance(statuses, dict):
        return {}
    campos = {"ocorrencias": "occurrences", "espelhos_pendentes": "unsigned_closing_mirrors_count"}
    return {nome: valor for nome, chave in campos.items()
            if isinstance((valor := statuses.get(chave)), int) and not isinstance(valor, bool) and valor > 0}


def consultar_status(sessao, employee_id):
    resposta = requisitar("GET", f"/api/employees/statuses/{employee_id}", cabecalhos_autenticados(sessao))
    return extrair_status(resposta)


def consultar_banco_e_status(sessao):
    resposta = requisitar("GET", "/api/employees/current", cabecalhos_autenticados(sessao))
    employee = resposta.get("employee") if isinstance(resposta, dict) else None
    banco = extrair_banco(resposta)
    employee_id = employee.get("id") if isinstance(employee, dict) else None
    status = {}
    if isinstance(employee_id, int) and not isinstance(employee_id, bool):
        try:
            status = consultar_status(sessao, employee_id)
        except ErroPontomais:
            pass
    return banco, status


def extrair_batidas(resposta, dia):
    horarios = []
    for dia_trabalho in resposta.get("work_days") or []:
        for cartao in dia_trabalho.get("time_cards") or []:
            horario = cartao.get("time")
            if horario and cartao_do_dia(cartao, dia):
                horarios.append(horario)
    return sorted(horarios)


def extrair_historico_batidas(resposta, dias):
    work_days = resposta.get("work_days") if isinstance(resposta, dict) else None
    if not isinstance(work_days, list):
        raise ErroRede(mensagem("historico_indisponivel"))
    resultado = {dia.isoformat(): [] for dia in dias}
    for grupo in work_days:
        if not isinstance(grupo, dict):
            continue
        for cartao in grupo.get("time_cards") or []:
            if not isinstance(cartao, dict):
                continue
            data = cartao.get("date")
            try:
                data = datetime.strptime(data, "%d/%m/%Y").date().isoformat() if isinstance(data, str) and "/" in data else data
            except ValueError:
                continue
            horario = cartao.get("time")
            if data in resultado and horario_valido(horario):
                resultado[data].append(horario)
    return {data: sorted(batidas) for data, batidas in resultado.items()}


def horario_valido(valor):
    if not isinstance(valor, str) or not re.fullmatch(r"\d{2}:\d{2}", valor):
        return False
    try:
        parse_horario(valor, date(2000, 1, 1))
    except ValueError:
        return False
    return True


def consultar_historico(sessao, dia, quantidade=7):
    dias = [dia - timedelta(days=indice) for indice in range(quantidade)]
    parametros = urllib.parse.urlencode({"start_date": dias[-1].isoformat(), "end_date": dia.isoformat(), "attributes": "time_cards"})
    resposta = requisitar("GET", f"/api/time_cards/work_days/current?{parametros}", cabecalhos_autenticados(sessao))
    batidas = extrair_historico_batidas(resposta, dias)
    resultado = []
    for data in dias:
        totais = {"estado": "indisponivel"}
        previsto_min = None
        trabalhado_min = None
        if data != dia:
            try:
                dados = consultar_dia(sessao, data)
                totais = dados["totais"]
                previsto_min = dados["jornada_min"]
                if totais["estado"] == "oficial":
                    regular = parse_duracao(totais["regular"]) if totais["regular"] is not None else None
                    extra = parse_duracao(totais["extra"]) if totais["extra"] is not None else None
                    if regular is not None and extra is not None:
                        trabalhado_min = regular + extra
            except ErroPontomais:
                pass
        resultado.append({"data": data.isoformat(), "dia_semana": data.weekday(), "batidas": batidas[data.isoformat()], "totais": totais,
                          "previsto_min": previsto_min, "trabalhado_min": trabalhado_min})
    return resultado


def calcular_insights(dias):
    """Médias de dias processados com jornada e batidas completas no período."""
    validos = []
    for item in dias or []:
        batidas = item.get("batidas")
        minutos = item.get("trabalhado_min")
        if ((item.get("totais") or {}).get("estado") != "oficial" or
                not isinstance(minutos, int) or minutos < 0 or
                not isinstance(batidas, list) or len(batidas) < 2 or len(batidas) % 2 or
                not all(horario_valido(valor) for valor in batidas)):
            continue
        horarios = [int(valor[:2]) * 60 + int(valor[3:]) for valor in batidas]
        if any(saida <= entrada for entrada, saida in zip(horarios[::2], horarios[1::2])):
            continue
        validos.append((horarios[0], horarios[-1], minutos))
    if not validos:
        return {"dias": 0}
    quantidade = len(validos)
    def horario(m):
        return f"{m // 60:02d}:{m % 60:02d}"
    return {"dias": quantidade,
            "entrada": horario(round(sum(v[0] for v in validos) / quantidade)),
            "saida": horario(round(sum(v[1] for v in validos) / quantidade)),
            "horas": formatar_duracao(round(sum(v[2] for v in validos) / quantidade))}


def cartao_do_dia(cartao, dia):
    data = cartao.get("date")
    return not data or data in (dia.isoformat(), dia.strftime("%d/%m/%Y"))


def obter_batidas(cache, dia):
    sessao = cache.get("sessao")
    if sessao:
        try:
            return consultar_batidas(sessao, dia)
        except ErroLogin:
            cache.pop("sessao", None)
    cache["sessao"] = fazer_login()
    return consultar_batidas(cache["sessao"], dia)


def cache_vale(cache, dia, agora, ttl):
    if cache.get("dia") != dia.isoformat() or not all(campo in cache for campo in ("batidas", "jornada_api_min", "banco_min", "periodos", "totais", "status")):
        return False
    return agora.timestamp() - cache.get("buscado_em", 0) < ttl


def snapshot_de_hoje(cache, dia):
    if cache.get("dia") != dia.isoformat() or not all(campo in cache for campo in
        ("batidas", "jornada_api_min", "banco_min", "periodos", "totais", "status")) or not isinstance(cache.get("batidas"), list):
        return False
    if not all(horario_valido(h) for h in cache["batidas"]):
        return False
    instante = cache.get("buscado_em")
    try:
        return datetime.fromtimestamp(instante).date() == dia
    except (TypeError, ValueError, OverflowError, OSError):
        return False


def registrar_saldo(cache, agora, banco_min):
    if banco_min is None or isinstance(banco_min, bool) or not isinstance(banco_min, int):
        return
    pontos = cache.get("evolucao_banco")
    pontos = pontos if isinstance(pontos, list) else []
    corte = (agora - timedelta(days=90)).date().isoformat()
    pontos = [p for p in pontos if isinstance(p, dict) and isinstance(p.get("saldo_min"), int)
              and isinstance(p.get("em"), str) and p["em"][:10] >= corte and p["em"][:10] != agora.date().isoformat()]
    pontos.append({"em": agora.isoformat(timespec="minutes"), "saldo_min": banco_min})
    cache["evolucao_banco"] = pontos[-30:]


def exibir_evolucao(cache):
    pontos = cache.get("evolucao_banco") or []
    resultado = []
    anterior = None
    for ponto in pontos[-8:]:
        try:
            instante = datetime.fromisoformat(ponto["em"])
            saldo = ponto["saldo_min"]
            if isinstance(saldo, bool) or not isinstance(saldo, int):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        lacuna = (instante.date() - anterior).days - 1 if anterior else 0
        resultado.append({"em": instante.strftime("%d/%m %H:%M"), "saldo": formatar_saldo(saldo),
                          "lacuna_dias": max(0, lacuna)})
        anterior = instante.date()
    return resultado


def resumir_periodo(dias):
    if not isinstance(dias, list):
        return None
    oficiais = [(d.get("totais") or {}) for d in dias if isinstance(d, dict) and (d.get("totais") or {}).get("estado") == "oficial"]
    resumo = {"processados": len(oficiais), "pendentes": len(dias) - len(oficiais)}
    for campo in ("regular", "extra", "faltante", "banco_dia"):
        valores = [d.get(campo + "_min") for d in oficiais]
        valido = bool(valores) and all(isinstance(v, int) and not isinstance(v, bool) for v in valores)
        total = sum(valores) if valido else None
        resumo[campo] = (formatar_saldo(total) if campo == "banco_dia" else formatar_duracao(total)) if total is not None else None
    return resumo


def validar_alertas(textos):
    if not isinstance(textos, list) or len(textos) > 12 or any(not isinstance(t, str) or len(t) > 64 for t in textos):
        return [], [mensagem("alertas_limite")]
    regras, erros, vistas = [], [], set()
    for numero, texto in enumerate(textos, 1):
        banco = re.fullmatch(r"\s*banco\s*(<=|>=)\s*([+-])(\d{1,3}):(\d{2})\s*", texto)
        batida = re.fullmatch(r"\s*(entrada|saida)\s*\+(\d{1,2})m\s*", texto)
        regra = None
        if banco:
            operador, sinal, horas, minutos = banco.groups()
            valor = int(horas) * 60 + int(minutos)
            if valor > 0 and int(minutos) < 60 and ((operador == "<=" and sinal == "-") or (operador == ">=" and sinal == "+")):
                regra = ("banco", operador, -valor if sinal == "-" else valor)
        elif batida:
            tipo, minutos = batida.groups()
            if int(minutos) <= 60:
                regra = (tipo, "+", int(minutos))
        if regra is None:
            erros.append(mensagem("alerta_invalido", numero=numero))
        elif regra not in vistas:
            regras.append(regra)
            vistas.add(regra)
    return regras, erros


def condicao_banco(regra, saldo):
    return saldo <= regra[2] if regra[1] == "<=" else saldo >= regra[2]


def enviar_notificacao(marcador, texto):
    if marcador:
        try:
            pasta = pasta_cache()
            pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(pasta, 0o700)
            if marcador.startswith("aviso-"):
                limite = (date.today() - timedelta(days=2)).isoformat()
                for antigo in pasta.glob("aviso-*"):
                    if antigo.name[6:16] < limite:
                        antigo.unlink(missing_ok=True)
            descritor = os.open(pasta / marcador, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(descritor)
        except (FileExistsError, OSError):
            return False
    try:
        resposta = subprocess.run(["noctalia", "msg", "notification-show", "Pontomais", texto],
                                  capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        if marcador:
            (pasta / marcador).unlink(missing_ok=True)
        return False
    if resposta.returncode != 0:
        if marcador:
            (pasta / marcador).unlink(missing_ok=True)
        return False
    return True


def notificar_banco(cache, regras, saldo, fresco):
    if not fresco or isinstance(saldo, bool) or not isinstance(saldo, int):
        return
    travas = cache.get("alertas_banco")
    if not isinstance(travas, dict):
        travas = {}
    mudou = False
    for regra in regras:
        if regra[0] != "banco":
            continue
        chave = f"{regra[1]}:{regra[2]}"
        atingiu = condicao_banco(regra, saldo)
        if not atingiu and travas.pop(chave, None) is not None:
            mudou = True
        elif atingiu and not travas.get(chave) and enviar_notificacao(None, mensagem("alerta_banco")):
            travas[chave] = True
            mudou = True
    if mudou:
        cache["alertas_banco"] = travas
        salvar_cache(cache)


def aplicar_acao(cache, regra, texto, chave):
    if regra["acao"] == "notificacao":
        return enviar_notificacao(chave, texto)
    avisos = cache.get("avisos_painel")
    if not isinstance(avisos, list):
        avisos = []
    if not any(aviso.get("id") == chave for aviso in avisos if isinstance(aviso, dict)):
        avisos.append({"id": chave, "texto": texto})
        cache["avisos_painel"] = avisos[-12:]
        salvar_cache(cache)
    return True


def avaliar_regras_banco(cache, regras, saldo, fresco):
    if not fresco or type(saldo) is not int:
        return
    travas = cache.get("travas_regras")
    if not isinstance(travas, dict):
        travas = {}
    mudou = False
    vistas = set()
    for regra in regras:
        if not regra["ativo"] or not regra["gatilho"].startswith("banco_"):
            continue
        assinatura = (regra["gatilho"], regra["minutos"], regra["acao"])
        if assinatura in vistas:
            continue
        vistas.add(assinatura)
        chave = regra["id"]
        atingiu = saldo <= -regra["minutos"] if regra["gatilho"] == "banco_abaixo" else saldo >= regra["minutos"]
        if not atingiu and travas.pop(chave, None):
            mudou = True
        elif atingiu and not travas.get(chave) and aplicar_acao(cache, regra, mensagem("alerta_banco"), None if regra["acao"] == "notificacao" else "regra-" + chave):
            travas[chave] = True
            mudou = True
    if mudou:
        cache["travas_regras"] = travas
        salvar_cache(cache)


def avaliar_regras_batida(cache, agora, regras, offline):
    if offline or cache.get("dia") != agora.date().isoformat():
        return
    periodos, batidas = cache.get("periodos"), cache.get("batidas")
    if (not isinstance(periodos, list) or not periodos or not all(isinstance(p, dict) for p in periodos)
            or minutos_dos_periodos([{"enter_time": p.get("entrada"), "leave_time": p.get("saida")} for p in periodos]) is None
            or not isinstance(batidas, list) or not all(horario_valido(h) for h in batidas)):
        return
    indice = len(batidas) // 2
    if indice >= len(periodos):
        return
    tipo = "saida" if len(batidas) % 2 else "entrada"
    alvo = parse_horario(periodos[indice][tipo], agora.date())
    vistas = set()
    for regra in regras:
        if regra["ativo"] and regra["gatilho"] == tipo + "_ausente" and agora >= alvo + timedelta(minutes=regra["minutos"]):
            assinatura = (regra["gatilho"], regra["minutos"], regra["acao"])
            if assinatura in vistas:
                continue
            vistas.add(assinatura)
            marcador = f"aviso-{agora.date().isoformat()}-{indice}-{tipo}" if regra["acao"] == "notificacao" else f"regra-{regra['id']}-{agora.date().isoformat()}-{indice}"
            aplicar_acao(cache, regra, mensagem("notificacao_" + tipo), marcador)


def notificar_alertas_batida(cache, agora, regras, offline):
    if offline or cache.get("dia") != agora.date().isoformat():
        return
    periodos, batidas = cache.get("periodos"), cache.get("batidas")
    if not isinstance(periodos, list) or not periodos or not all(isinstance(p, dict) for p in periodos) or minutos_dos_periodos([
        {"enter_time": p.get("entrada"), "leave_time": p.get("saida")} for p in periodos if isinstance(p, dict)
    ]) is None or not isinstance(batidas, list) or not all(horario_valido(h) for h in batidas):
        return
    indice = len(batidas) // 2
    if indice >= len(periodos):
        return
    tipo = "saida" if len(batidas) % 2 else "entrada"
    alvo = parse_horario(periodos[indice][tipo], agora.date())
    for regra in regras:
        if regra[0] == tipo and agora >= alvo + timedelta(minutes=regra[2]):
            enviar_notificacao(f"aviso-{agora.date().isoformat()}-{indice}-{tipo}", mensagem("notificacao_" + tipo))
            return


def notificar_batida(cache, agora, habilitado, antecedencia, atraso, offline=False):
    if not habilitado or offline or cache.get("dia") != agora.date().isoformat():
        return
    periodos, batidas = cache.get("periodos"), cache.get("batidas")
    if not isinstance(periodos, list) or not periodos or not all(isinstance(p, dict) for p in periodos):
        return
    if minutos_dos_periodos([
        {"enter_time": p.get("entrada"), "leave_time": p.get("saida")} for p in periodos
    ]) is None or not isinstance(batidas, list) or not all(horario_valido(h) for h in batidas):
        return
    indice = len(batidas) // 2
    if indice >= len(periodos):
        return
    tipo = "saida" if len(batidas) % 2 else "entrada"
    horario = periodos[indice]["saida" if tipo == "saida" else "entrada"]
    alvo = parse_horario(horario, agora.date())
    inicio = alvo + timedelta(minutes=atraso if tipo == "saida" else -antecedencia)
    fim = alvo + timedelta(minutes=60 if tipo == "saida" else 20)
    if not inicio <= agora <= fim:
        return
    enviar_notificacao(f"aviso-{agora.date().isoformat()}-{indice}-{tipo}", mensagem("notificacao_" + tipo))


def falha_recente(cache, agora, ttl):
    falha = cache.get("falha_login")
    return bool(falha) and agora.timestamp() - falha["em"] < ttl


def atualizar_cache(cache, dia, agora, forcar=False):
    try:
        batidas = obter_batidas(cache, dia)
    except ErroLogin as erro:
        cache.pop("sessao", None)
        cache["falha_login"] = {"codigo": getattr(erro, "codigo", "login_recusado"), "em": agora.timestamp()}
        salvar_cache(cache)
        raise
    cache.pop("falha_login", None)
    jornada_api_min = None
    banco_min = None
    periodos = None
    totais = {"estado": "indisponivel"}
    status = {}
    if cache.get("sessao"):
        try:
            dados_dia = consultar_dia(cache["sessao"], dia)
            jornada_api_min = dados_dia["jornada_min"]
            periodos = dados_dia["periodos"]
            totais = dados_dia["totais"]
        except ErroPontomais:
            pass
        try:
            banco_min, status = consultar_banco_e_status(cache["sessao"])
        except ErroPontomais:
            pass
    registrar_saldo(cache, agora, banco_min)
    cache.update({"dia": dia.isoformat(), "batidas": batidas, "jornada_api_min": jornada_api_min, "banco_min": banco_min, "periodos": periodos, "totais": totais, "status": status, "buscado_em": agora.timestamp()})
    salvar_cache(cache)
    return banco_min is not None


def garantir_batidas(cache, dia, agora, ttl, forcar):
    if not forcar and cache_vale(cache, dia, agora, ttl):
        return bool(cache.get("sincronizacao_offline")), False
    if not forcar and falha_recente(cache, agora, ttl):
        codigo = cache["falha_login"].get("codigo")
        raise erro_login(codigo if codigo in ("nao_autorizado", "login_recusado") else "login_recusado")
    try:
        banco_fresco = atualizar_cache(cache, dia, agora, forcar)
    except ErroRede:
        if not snapshot_de_hoje(cache, dia):
            raise
        cache["sincronizacao_offline"] = True
        salvar_cache(cache)
        return True, False
    cache["sincronizacao_offline"] = False
    salvar_cache(cache)
    return False, banco_fresco


def periodo_historico(hoje, inicio=None, fim=None, quantidade=7):
    if inicio or fim:
        if not inicio or not fim:
            raise ErroPontomais(mensagem("datas_obrigatorias"))
        try:
            data_inicial = date.fromisoformat(inicio)
            data_final = date.fromisoformat(fim)
        except (TypeError, ValueError):
            raise ErroPontomais(mensagem("datas_invalidas")) from None
        if data_inicial.isoformat() != inicio or data_final.isoformat() != fim:
            raise ErroPontomais(mensagem("datas_invalidas"))
        quantidade = (data_final - data_inicial).days + 1
    else:
        if quantidade not in (7, 30):
            raise ErroPontomais(mensagem("dias_invalidos"))
        data_final = hoje
        data_inicial = hoje - timedelta(days=quantidade - 1)
    if not 1 <= quantidade <= 30 or data_final > hoje:
        raise ErroPontomais(mensagem("intervalo_invalido"))
    return data_inicial, data_final, quantidade


def historico_em_cache(cache, agora, inicio, fim, quantidade):
    chave = f"{inicio.isoformat()}:{fim.isoformat()}"
    historicos = cache.get("historicos")
    if not isinstance(historicos, dict):
        historicos = {}
    entrada = historicos.get(chave)
    if not isinstance(entrada, dict) or agora.timestamp() - entrada.get("buscado_em", 0) >= TTL_HISTORICO:
        try:
            dados = consultar_historico(cache["sessao"], fim) if quantidade == 7 else consultar_historico(cache["sessao"], fim, quantidade)
        except ErroPontomais:
            return entrada.get("dados") if isinstance(entrada, dict) else None
        entrada = {"dados": dados, "buscado_em": agora.timestamp()}
        historicos[chave] = entrada
        historicos = dict(sorted(historicos.items(), key=lambda par: par[1].get("buscado_em", 0), reverse=True)[:3])
        cache["historicos"] = historicos
        salvar_cache(cache)
    return entrada["dados"]


def historico_salvo(cache, inicio, fim):
    entrada = (cache.get("historicos") or {}).get(f"{inicio.isoformat()}:{fim.isoformat()}")
    return entrada.get("dados") if isinstance(entrada, dict) else None


def historico_desatualizado(cache, inicio, fim, agora):
    entrada = (cache.get("historicos") or {}).get(f"{inicio.isoformat()}:{fim.isoformat()}")
    return isinstance(entrada, dict) and agora.timestamp() - entrada.get("buscado_em", 0) >= TTL_HISTORICO


def executar(jornada, ttl, forcar, agora=None, inicio=None, fim=None, dias=7,
             lembretes=False, antecedencia=5, atraso=10, somente_cache=False, alertas=None):
    agora = agora or datetime.now()
    dia = agora.date()
    inicio_historico, fim_historico, quantidade = periodo_historico(dia, inicio, fim, dias)
    jornada_configurada_min = parse_duracao(jornada)
    regras, erros_alertas = validar_alertas(alertas) if alertas is not None else ([], [])
    regras_novas = carregar_regras() if alertas is None else []
    cache = carregar_cache()
    if somente_cache:
        if not snapshot_de_hoje(cache, dia):
            raise ErroPontomais(mensagem("cache_ausente"))
        offline = bool(cache.get("sincronizacao_offline"))
        banco_fresco = False
    else:
        offline, banco_fresco = garantir_batidas(cache, dia, agora, ttl, forcar)
    batidas = [parse_horario(horario, dia) for horario in cache["batidas"]]
    jornada_api_min = cache.get("jornada_api_min")
    jornada_min = jornada_api_min if jornada_api_min is not None else jornada_configurada_min
    origem = "pontomais" if jornada_api_min is not None else "configurada"
    resultado = calcular(batidas, agora, jornada_min, origem, None if offline else cache.get("banco_min"),
                         offline=offline, periodos=cache.get("periodos"))
    resultado["agora_min"] = agora.hour * 60 + agora.minute
    resultado["pausa_restante_min"] = pausa_planejada_restante(cache.get("periodos"), batidas, agora)
    resultado["desatualizado"] = offline
    resultado["ultima_sincronizacao"] = datetime.fromtimestamp(cache["buscado_em"]).strftime("%H:%M")
    resultado["buscado_em"] = cache["buscado_em"]
    resultado["periodos_previstos"] = cache.get("periodos")
    resultado["totais_oficiais"] = {"estado": "indisponivel"} if offline else (cache.get("totais") or {"estado": "indisponivel"})
    resultado["alertas"] = [] if offline else alertas_do_dia(batidas, agora, cache.get("periodos"), cache.get("status"))
    resultado["historico"] = (historico_salvo(cache, inicio_historico, fim_historico) if offline or somente_cache else
                             historico_em_cache(cache, agora, inicio_historico, fim_historico, quantidade) if cache.get("sessao") else
                             historico_salvo(cache, inicio_historico, fim_historico))
    if isinstance(resultado["historico"], list):
        for item in resultado["historico"]:
            if item.get("data") == dia.isoformat():
                item["totais"] = resultado["totais_oficiais"]
                item["batidas"] = resultado["batidas"]
                item["previsto_min"] = cache.get("jornada_api_min")
                totais = resultado["totais_oficiais"]
                item["trabalhado_min"] = None
                if totais["estado"] == "oficial" and totais.get("regular") is not None and totais.get("extra") is not None:
                    item["trabalhado_min"] = parse_duracao(totais["regular"]) + parse_duracao(totais["extra"])
    resultado["resumo_periodo"] = resumir_periodo(resultado["historico"])
    resultado["insights"] = calcular_insights(resultado["historico"])
    resultado["historico_desatualizado"] = bool(offline or historico_desatualizado(cache, inicio_historico, fim_historico, agora))
    resultado["evolucao_banco"] = exibir_evolucao(cache)
    resultado["erros_alertas"] = erros_alertas
    notificar_batida(cache, agora, lembretes, antecedencia, atraso, offline)
    notificar_alertas_batida(cache, agora, regras, offline)
    notificar_banco(cache, regras, cache.get("banco_min"), banco_fresco and not offline)
    avaliar_regras_batida(cache, agora, regras_novas, offline)
    avaliar_regras_banco(cache, regras_novas, cache.get("banco_min"), banco_fresco and not offline)
    resultado["avisos_painel"] = cache.get("avisos_painel") if isinstance(cache.get("avisos_painel"), list) else []
    return resultado


def alertas_do_dia(batidas, agora, periodos, status):
    alertas = []
    if isinstance(periodos, list) and periodos and len(batidas) % 2 == 1:
        try:
            saida = parse_horario(periodos[-1]["saida"], agora.date())
            if saida <= parse_horario(periodos[0]["entrada"], agora.date()):
                saida += timedelta(days=1)
            if agora >= saida + timedelta(minutes=90):
                alertas.append("batida_possivel")
        except (KeyError, TypeError, ValueError):
            pass
    status = status if isinstance(status, dict) else {}
    for chave in ("ocorrencias", "espelhos_pendentes"):
        valor = status.get(chave)
        if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0:
            alertas.append(chave)
    return alertas


def executar_seguro(jornada, ttl, forcar, inicio=None, fim=None, dias=7,
                    lembretes=None, antecedencia=None, atraso=None, somente_cache=False, alertas=None):
    try:
        return executar(jornada, ttl, forcar, inicio=inicio, fim=fim, dias=dias,
                        lembretes=lembretes, antecedencia=antecedencia, atraso=atraso,
                        somente_cache=somente_cache, alertas=alertas)
    except ErroSemCredenciais as erro:
        return montar_sem_credenciais(str(erro))
    except ErroPontomais as erro:
        return montar_erro(str(erro))
    except Exception as erro:
        return montar_erro(mensagem("falha_inesperada", tipo=type(erro).__name__))


def status_credenciais():
    return {"cpf": segredo_existe("cpf"), "senha": segredo_existe("password")}


def validar_cpf(cpf):
    digitos = re.sub(r"\D", "", cpf)
    if len(digitos) != 11:
        raise ErroPontomais(mensagem("cpf_invalido"))
    return digitos


def gravar_credenciais(cpf, senha):
    if not cpf and not senha:
        raise ErroPontomais(mensagem("credenciais_vazias"))
    if cpf:
        gravar_segredo("cpf", "Pontomais CPF", validar_cpf(cpf))
    if senha:
        gravar_segredo("password", mensagem("rotulo_senha"), senha)


def invalidar_cache():
    salvar_cache({})
    for marcador in pasta_cache().glob("aviso-*"):
        marcador.unlink(missing_ok=True)


def acao_calcular(argumentos):
    try:
        alertas = json.loads(argumentos.alertas) if argumentos.alertas is not None else None
    except (TypeError, ValueError):
        alertas = ""
    return executar_seguro(argumentos.jornada, argumentos.ttl, argumentos.atualizar, argumentos.inicio, argumentos.fim, argumentos.dias,
                           lembretes=argumentos.lembretes == "true", antecedencia=argumentos.antecedencia,
                           atraso=argumentos.atraso,
                           somente_cache=argumentos.somente_cache, alertas=alertas)


def acao_status(argumentos):
    return {"credenciais": status_credenciais()}


def acao_salvar(argumentos):
    try:
        gravar_credenciais(argumentos.cpf, argumentos.senha)
    except ErroPontomais as erro:
        return {"credenciais": status_credenciais(), "gravado": False, "resultado": montar_erro(str(erro))}
    invalidar_cache()
    resultado = executar_seguro(argumentos.jornada, argumentos.ttl, True)
    return {"credenciais": status_credenciais(), "gravado": True, "resultado": resultado}


def acao_apagar(argumentos):
    try:
        apagar_segredo("cpf")
        apagar_segredo("password")
    except ErroPontomais as erro:
        return {"credenciais": status_credenciais(), "resultado": montar_erro(str(erro))}
    invalidar_cache()
    return {"credenciais": status_credenciais()}


def acao_alertas_listar(_argumentos):
    try:
        return {"regras": carregar_regras()}
    except ErroPontomais as erro:
        return montar_erro(str(erro))


def acao_alertas_salvar(argumentos):
    try:
        salvar_regras(json.loads(argumentos.regras))
        return {"regras": carregar_regras()}
    except (ValueError, ErroPontomais, OSError) as erro:
        return montar_erro(str(erro))


def acao_alertas_dispensar(argumentos):
    cache = carregar_cache()
    cache["avisos_painel"] = [a for a in cache.get("avisos_painel", []) if isinstance(a, dict) and a.get("id") != argumentos.id_aviso]
    salvar_cache(cache)
    return {"avisos_painel": cache["avisos_painel"]}


ACOES = {"calcular": acao_calcular, "status": acao_status, "salvar": acao_salvar, "apagar": acao_apagar,
         "alertas-listar": acao_alertas_listar, "alertas-salvar": acao_alertas_salvar, "alertas-dispensar": acao_alertas_dispensar}


def ler_argumentos(argv):
    analisador = argparse.ArgumentParser(description="Calcula o tempo restante da jornada no Pontomais.")
    analisador.add_argument("acao", nargs="?", default="calcular", choices=sorted(ACOES), help="padrão: calcular")
    analisador.add_argument("--jornada", default=JORNADA_PADRAO, help="jornada diária no formato H:MM")
    analisador.add_argument("--idioma", choices=("pt-BR", "en"), default="pt-BR", help="idioma resolvido pelo Noctalia")
    analisador.add_argument("--ttl", type=int, default=TTL_PADRAO, help="segundos de validade das batidas em cache")
    analisador.add_argument("--lembretes", choices=("true", "false"), help="configuração dos lembretes")
    analisador.add_argument("--antecedencia", type=int, default=5, help="minutos antes da entrada")
    analisador.add_argument("--atraso", type=int, default=10, help="minutos após a saída")
    analisador.add_argument("--alertas", help="lista legada de alertas")
    analisador.add_argument("--regras", default="[]", help="regras estruturadas em JSON")
    analisador.add_argument("--id-aviso", default="", help="identificador do aviso")
    analisador.add_argument("--somente-cache", action="store_true", help="recalcula sem rede")
    analisador.add_argument("--atualizar", action="store_true", help="ignora o cache e consulta a API")
    analisador.add_argument("--dias", type=int, default=7, help="histórico dos últimos 7 ou 30 dias")
    analisador.add_argument("--inicio", help="data inicial personalizada, AAAA-MM-DD")
    analisador.add_argument("--fim", help="data final personalizada, AAAA-MM-DD")
    analisador.add_argument("--cpf", default="", help="usado por salvar; use --cpf=VALOR")
    analisador.add_argument("--senha", default="", help="usado por salvar; use --senha=VALOR")
    return analisador.parse_args(argv)


def imprimir(saida):
    indentacao = 2 if sys.stdout.isatty() else None
    print(json.dumps(saida, ensure_ascii=False, indent=indentacao))


def teve_erro(saida):
    resultado = saida.get("resultado", saida)
    return resultado.get("estado") in ("erro", "sem_credenciais")


def main(argv=None):
    global IDIOMA
    argumentos = ler_argumentos(argv)
    IDIOMA = argumentos.idioma
    saida = ACOES[argumentos.acao](argumentos)
    imprimir(saida)
    return 1 if teve_erro(saida) else 0


if __name__ == "__main__":
    sys.exit(main())
