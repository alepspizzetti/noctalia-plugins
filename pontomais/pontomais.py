#!/usr/bin/env python3
import argparse
import json
import math
import os
import re
import subprocess
import sys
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
JORNADA_PADRAO = "8:48"
SERVICO_KEYRING = "pontomais"
NOME_CACHE = "noctalia-pontomais"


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


def parse_duracao(texto):
    casado = re.fullmatch(r"\s*(\d{1,2})\s*(?:[:hH]\s*(\d{1,2})\s*m?)?\s*", texto or "")
    if not casado:
        raise ErroPontomais(f"Jornada inválida: {texto!r}. Use o formato H:MM, por exemplo 8:48.")
    horas, minutos = int(casado.group(1)), int(casado.group(2) or 0)
    if minutos > 59:
        raise ErroPontomais(f"Jornada inválida: {texto!r}. Os minutos devem estar entre 0 e 59.")
    return horas * 60 + minutos


def formatar_duracao(minutos):
    horas, resto = divmod(abs(minutos), 60)
    return f"{horas}h{resto:02d}"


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


def calcular(batidas, agora, jornada_min, origem_jornada="configurada", banco_min=None):
    agora = agora.replace(second=0, microsecond=0)
    batidas = sorted(batidas)
    trabalhado = somar_trabalhado(batidas, agora)
    restante = jornada_min - trabalhado
    estado = definir_estado(batidas, restante)
    saida = agora + timedelta(minutes=restante) if estado in ("trabalhando", "fora") else None
    return montar_resultado(estado, batidas, trabalhado, restante, jornada_min, saida, origem_jornada, banco_min)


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
    destino = arquivo_cache()
    temporario = destino.with_suffix(".tmp")
    descritor = os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
        json.dump(cache, arquivo)
    os.replace(temporario, destino)


def ler_segredo(atributo):
    try:
        resultado = subprocess.run(
            ["secret-tool", "lookup", "service", SERVICO_KEYRING, "attribute", atributo],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_REDE,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ErroCredenciais("Não foi possível consultar o keyring (secret-tool).") from None
    valor = resultado.stdout.rstrip("\n")
    if resultado.returncode != 0 or not valor:
        raise ErroSemCredenciais(f"Credencial '{atributo}' não encontrada no keyring. Veja o README.")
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
        raise ErroCredenciais("Não foi possível acessar o keyring (secret-tool).") from None


def gravar_segredo(atributo, rotulo, valor):
    argumentos = ["store", f"--label={rotulo}", "service", SERVICO_KEYRING, "attribute", atributo]
    if executar_secret_tool(argumentos, valor).returncode != 0:
        raise ErroCredenciais("Não foi possível gravar no keyring.")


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
        raise ErroRede("Sem conexão com o Pontomais.") from None
    except ValueError:
        raise ErroRede("Resposta inesperada do Pontomais.") from None


def traduzir_erro_http(erro):
    if erro.code in (401, 403):
        return ErroLogin("Não autorizado pelo Pontomais (login ou sessão inválidos).")
    if erro.code == 429:
        return ErroRede("Pontomais limitou as requisições (HTTP 429). Tente de novo em instantes.")
    return ErroRede(f"Pontomais respondeu HTTP {erro.code}.")


def fazer_login():
    login = normalizar_login(ler_segredo("cpf"))
    resposta = requisitar(
        "POST", "/api/auth/sign_in", cabecalhos_base(), {"login": login, "password": ler_segredo("password")}
    )
    if not resposta.get("token") or not resposta.get("client_id"):
        raise ErroLogin("Login recusado pelo Pontomais: verifique o CPF e a senha no keyring.")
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


def extrair_banco(resposta):
    employee = resposta.get("employee") if isinstance(resposta, dict) else None
    if not isinstance(employee, dict):
        return None
    return minutos_de_segundos(employee.get("time_balance"))


def consultar_banco(sessao):
    resposta = requisitar("GET", "/api/employees/current", cabecalhos_autenticados(sessao))
    return extrair_banco(resposta)


def extrair_batidas(resposta, dia):
    horarios = []
    for dia_trabalho in resposta.get("work_days") or []:
        for cartao in dia_trabalho.get("time_cards") or []:
            horario = cartao.get("time")
            if horario and cartao_do_dia(cartao, dia):
                horarios.append(horario)
    return sorted(horarios)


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
    if cache.get("dia") != dia.isoformat() or not all(campo in cache for campo in ("batidas", "jornada_api_min", "banco_min")):
        return False
    return agora.timestamp() - cache.get("buscado_em", 0) < ttl


def falha_recente(cache, agora, ttl):
    falha = cache.get("falha_login")
    return bool(falha) and agora.timestamp() - falha["em"] < ttl


def atualizar_cache(cache, dia, agora):
    try:
        batidas = obter_batidas(cache, dia)
    except ErroLogin as erro:
        cache.pop("sessao", None)
        cache["falha_login"] = {"mensagem": str(erro), "em": agora.timestamp()}
        salvar_cache(cache)
        raise
    cache.pop("falha_login", None)
    jornada_api_min = None
    banco_min = None
    if cache.get("sessao"):
        try:
            jornada_api_min = consultar_jornada(cache["sessao"], dia)
        except ErroPontomais:
            pass
        try:
            banco_min = consultar_banco(cache["sessao"])
        except ErroPontomais:
            pass
    cache.update({"dia": dia.isoformat(), "batidas": batidas, "jornada_api_min": jornada_api_min, "banco_min": banco_min, "buscado_em": agora.timestamp()})
    salvar_cache(cache)


def garantir_batidas(cache, dia, agora, ttl, forcar):
    if not forcar and cache_vale(cache, dia, agora, ttl):
        return
    if not forcar and falha_recente(cache, agora, ttl):
        raise ErroLogin(cache["falha_login"]["mensagem"])
    atualizar_cache(cache, dia, agora)


def executar(jornada, ttl, forcar, agora=None):
    agora = agora or datetime.now()
    dia = agora.date()
    jornada_configurada_min = parse_duracao(jornada)
    cache = carregar_cache()
    garantir_batidas(cache, dia, agora, ttl, forcar)
    batidas = [parse_horario(horario, dia) for horario in cache["batidas"]]
    jornada_api_min = cache.get("jornada_api_min")
    jornada_min = jornada_api_min if jornada_api_min is not None else jornada_configurada_min
    origem = "pontomais" if jornada_api_min is not None else "configurada"
    return calcular(batidas, agora, jornada_min, origem, cache.get("banco_min"))


def executar_seguro(jornada, ttl, forcar):
    try:
        return executar(jornada, ttl, forcar)
    except ErroSemCredenciais as erro:
        return montar_sem_credenciais(str(erro))
    except ErroPontomais as erro:
        return montar_erro(str(erro))
    except Exception as erro:
        return montar_erro(f"Falha inesperada ({type(erro).__name__}).")


def status_credenciais():
    return {"cpf": segredo_existe("cpf"), "senha": segredo_existe("password")}


def validar_cpf(cpf):
    digitos = re.sub(r"\D", "", cpf)
    if len(digitos) != 11:
        raise ErroPontomais("CPF inválido: informe os 11 dígitos.")
    return digitos


def gravar_credenciais(cpf, senha):
    if not cpf and not senha:
        raise ErroPontomais("Informe o CPF, a senha ou os dois.")
    if cpf:
        gravar_segredo("cpf", "Pontomais CPF", validar_cpf(cpf))
    if senha:
        gravar_segredo("password", "Pontomais senha", senha)


def invalidar_cache():
    salvar_cache({})


def acao_calcular(argumentos):
    return executar_seguro(argumentos.jornada, argumentos.ttl, argumentos.atualizar)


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


ACOES = {"calcular": acao_calcular, "status": acao_status, "salvar": acao_salvar, "apagar": acao_apagar}


def ler_argumentos(argv):
    analisador = argparse.ArgumentParser(description="Calcula o tempo restante da jornada no Pontomais.")
    analisador.add_argument("acao", nargs="?", default="calcular", choices=sorted(ACOES), help="padrão: calcular")
    analisador.add_argument("--jornada", default=JORNADA_PADRAO, help="jornada diária no formato H:MM")
    analisador.add_argument("--ttl", type=int, default=TTL_PADRAO, help="segundos de validade das batidas em cache")
    analisador.add_argument("--atualizar", action="store_true", help="ignora o cache e consulta a API")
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
    argumentos = ler_argumentos(argv)
    saida = ACOES[argumentos.acao](argumentos)
    imprimir(saida)
    return 1 if teve_erro(saida) else 0


if __name__ == "__main__":
    sys.exit(main())
