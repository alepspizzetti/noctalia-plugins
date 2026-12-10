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
TTL_HISTORICO = 1800
JORNADA_PADRAO = "8:48"
SERVICO_KEYRING = "pontomais"
NOME_CACHE = "noctalia-pontomais"
PREFERENCIAS_PADRAO = {"lembretes": False, "antecedencia": 5, "atraso": 10, "sincronizacao_min": 5}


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
    if estado in ("trabalhando", "fora"):
        resultado["barra"] = formatar_duracao(ate_saida)
        resultado["ate_saida_min"] = ate_saida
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


def arquivo_preferencias():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(base) / NOME_CACHE / "preferencias.json"


def validar_preferencias(preferencias):
    if not isinstance(preferencias, dict) or set(preferencias) != set(PREFERENCIAS_PADRAO):
        raise ErroPontomais("Preferências inválidas.")
    if type(preferencias["lembretes"]) is not bool:
        raise ErroPontomais("Lembretes devem ser ligados ou desligados.")
    for chave, menor, maior in (("antecedencia", 0, 15), ("atraso", 0, 30), ("sincronizacao_min", 5, 60)):
        valor = preferencias[chave]
        if type(valor) is not int or not menor <= valor <= maior:
            raise ErroPontomais(f"{chave} deve estar entre {menor} e {maior} minutos.")
    return preferencias


def carregar_preferencias():
    try:
        return validar_preferencias(json.loads(arquivo_preferencias().read_text(encoding="utf-8")))
    except FileNotFoundError:
        return PREFERENCIAS_PADRAO.copy()
    except (ValueError, OSError, ErroPontomais) as erro:
        raise ErroPontomais("Não foi possível ler as preferências salvas.") from erro


def salvar_preferencias(preferencias):
    validar_preferencias(preferencias)
    destino = arquivo_preferencias()
    destino.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destino.parent, 0o700)
    temporario = destino.with_name(destino.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with os.fdopen(os.open(temporario, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as arquivo:
            json.dump(preferencias, arquivo)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, destino)
    finally:
        temporario.unlink(missing_ok=True)
    return preferencias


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
        raise ErroRede("Histórico indisponível no Pontomais.")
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
    try:
        pasta = pasta_cache()
        pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(pasta, 0o700)
        for antigo in pasta.glob("aviso-*"):
            if antigo.name[6:16] < (agora.date() - timedelta(days=2)).isoformat():
                antigo.unlink(missing_ok=True)
        marcador = pasta / f"aviso-{agora.date().isoformat()}-{indice}-{tipo}"
        descritor = os.open(marcador, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descritor)
    except FileExistsError:
        return
    except OSError:
        return
    try:
        resposta = subprocess.run(["noctalia", "msg", "notification-show", "Pontomais",
                                   "Confira sua batida de " + tipo + "."], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        marcador.unlink(missing_ok=True)
        return
    if resposta.returncode != 0:
        marcador.unlink(missing_ok=True)


def falha_recente(cache, agora, ttl):
    falha = cache.get("falha_login")
    return bool(falha) and agora.timestamp() - falha["em"] < ttl


def atualizar_cache(cache, dia, agora, forcar=False):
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


def garantir_batidas(cache, dia, agora, ttl, forcar):
    if not forcar and cache_vale(cache, dia, agora, ttl):
        return bool(cache.get("sincronizacao_offline"))
    if not forcar and falha_recente(cache, agora, ttl):
        raise ErroLogin(cache["falha_login"]["mensagem"])
    try:
        atualizar_cache(cache, dia, agora, forcar)
    except ErroRede:
        if not snapshot_de_hoje(cache, dia):
            raise
        cache["sincronizacao_offline"] = True
        salvar_cache(cache)
        return True
    cache["sincronizacao_offline"] = False
    salvar_cache(cache)
    return False


def periodo_historico(hoje, inicio=None, fim=None, quantidade=7):
    if inicio or fim:
        if not inicio or not fim:
            raise ErroPontomais("Informe início e fim no formato AAAA-MM-DD.")
        try:
            data_inicial = date.fromisoformat(inicio)
            data_final = date.fromisoformat(fim)
        except (TypeError, ValueError):
            raise ErroPontomais("Datas inválidas: use AAAA-MM-DD.") from None
        if data_inicial.isoformat() != inicio or data_final.isoformat() != fim:
            raise ErroPontomais("Datas inválidas: use AAAA-MM-DD.")
        quantidade = (data_final - data_inicial).days + 1
    else:
        if quantidade not in (7, 30):
            raise ErroPontomais("Escolha 7 ou 30 dias.")
        data_final = hoje
        data_inicial = hoje - timedelta(days=quantidade - 1)
    if not 1 <= quantidade <= 30 or data_final > hoje:
        raise ErroPontomais("O intervalo deve ter de 1 a 30 dias e terminar até hoje.")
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
             lembretes=None, antecedencia=None, atraso=None, somente_cache=False):
    agora = agora or datetime.now()
    dia = agora.date()
    inicio_historico, fim_historico, quantidade = periodo_historico(dia, inicio, fim, dias)
    jornada_configurada_min = parse_duracao(jornada)
    cache = carregar_cache()
    if somente_cache:
        if not snapshot_de_hoje(cache, dia):
            raise ErroPontomais("Ainda não há batidas em cache para hoje.")
        offline = bool(cache.get("sincronizacao_offline"))
    else:
        offline = garantir_batidas(cache, dia, agora, ttl, forcar)
    preferencias = carregar_preferencias()
    lembretes = preferencias["lembretes"] if lembretes is None else lembretes
    antecedencia = preferencias["antecedencia"] if antecedencia is None else antecedencia
    atraso = preferencias["atraso"] if atraso is None else atraso
    batidas = [parse_horario(horario, dia) for horario in cache["batidas"]]
    jornada_api_min = cache.get("jornada_api_min")
    jornada_min = jornada_api_min if jornada_api_min is not None else jornada_configurada_min
    origem = "pontomais" if jornada_api_min is not None else "configurada"
    resultado = calcular(batidas, agora, jornada_min, origem, None if offline else cache.get("banco_min"),
                         offline=offline, periodos=cache.get("periodos"))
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
    resultado["historico_desatualizado"] = bool(offline or historico_desatualizado(cache, inicio_historico, fim_historico, agora))
    resultado["evolucao_banco"] = exibir_evolucao(cache)
    notificar_batida(cache, agora, lembretes, antecedencia, atraso, offline)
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
                    lembretes=None, antecedencia=None, atraso=None, somente_cache=False):
    try:
        return executar(jornada, ttl, forcar, inicio=inicio, fim=fim, dias=dias,
                        lembretes=lembretes, antecedencia=antecedencia, atraso=atraso,
                        somente_cache=somente_cache)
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
    for marcador in pasta_cache().glob("aviso-*"):
        marcador.unlink(missing_ok=True)


def acao_calcular(argumentos):
    return executar_seguro(argumentos.jornada, argumentos.ttl, argumentos.atualizar, argumentos.inicio, argumentos.fim, argumentos.dias,
                           somente_cache=argumentos.somente_cache)


def acao_preferencias(_argumentos):
    try:
        return {"preferencias": carregar_preferencias()}
    except ErroPontomais as erro:
        return montar_erro(str(erro))


def acao_configurar(argumentos):
    try:
        preferencias = {"lembretes": argumentos.lembretes == "true", "antecedencia": argumentos.antecedencia,
                        "atraso": argumentos.atraso, "sincronizacao_min": argumentos.sincronizacao_min}
        if argumentos.lembretes not in ("true", "false"):
            raise ErroPontomais("Lembretes devem ser true ou false.")
        return {"preferencias": salvar_preferencias(preferencias)}
    except ErroPontomais as erro:
        return montar_erro(str(erro))


def acao_status(argumentos):
    return {"credenciais": status_credenciais(), "preferencias": carregar_preferencias()}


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


ACOES = {"calcular": acao_calcular, "status": acao_status, "salvar": acao_salvar, "apagar": acao_apagar,
         "preferencias": acao_preferencias, "configurar": acao_configurar}


def ler_argumentos(argv):
    analisador = argparse.ArgumentParser(description="Calcula o tempo restante da jornada no Pontomais.")
    analisador.add_argument("acao", nargs="?", default="calcular", choices=sorted(ACOES), help="padrão: calcular")
    analisador.add_argument("--jornada", default=JORNADA_PADRAO, help="jornada diária no formato H:MM")
    analisador.add_argument("--ttl", type=int, default=TTL_PADRAO, help="segundos de validade das batidas em cache")
    analisador.add_argument("--lembretes", choices=("true", "false"), help="configuração dos lembretes")
    analisador.add_argument("--antecedencia", type=int, help="minutos antes da entrada")
    analisador.add_argument("--atraso", type=int, help="minutos após a saída")
    analisador.add_argument("--sincronizacao-min", type=int, help="intervalo de sincronização, 5 a 60 minutos")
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
    argumentos = ler_argumentos(argv)
    saida = ACOES[argumentos.acao](argumentos)
    imprimir(saida)
    return 1 if teve_erro(saida) else 0


if __name__ == "__main__":
    sys.exit(main())
