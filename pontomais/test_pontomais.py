import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import pontomais

DIA = date(2026, 12, 9)
JORNADA = pontomais.parse_duracao("8:48")


def momento(horario):
    return pontomais.parse_horario(horario, DIA)


def resultado(batidas, agora):
    return pontomais.calcular([momento(b) for b in batidas], momento(agora), JORNADA)


class CalculoTest(unittest.TestCase):
    def test_insights_excluem_parciais_ausencias_e_incluem_fim_de_semana_trabalhado(self):
        completo = lambda data, batidas, horas: {
            "data": data, "batidas": batidas, "trabalhado_min": horas,
            "totais": {"estado": "oficial"}}
        dias = [
            completo("2026-12-07", ["08:00", "12:00", "13:00", "17:00"], 480),
            completo("2026-12-06", ["10:00", "14:00"], 240),
            completo("2026-12-08", ["08:00", "12:00", "13:00"], 420),
            completo("2026-12-09", [], 0),
            {**completo("2026-12-10", ["09:00", "17:00"], 480), "totais": {"estado": "processando"}},
        ]
        self.assertEqual(pontomais.calcular_insights(dias), {
            "dias": 2, "entrada": "09:00", "saida": "15:30", "horas": "6h00"})
        self.assertEqual(pontomais.calcular_insights(dias[2:]), {"dias": 0})

    def test_nenhuma_batida(self):
        r = resultado([], "09:00")
        self.assertEqual(r["estado"], "sem_batidas")
        self.assertEqual(r["barra"], "--")
        self.assertEqual(r["trabalhado"], "0h00")
        self.assertIsNone(r["saida_prevista"])
        self.assertEqual(r["jornada"], "8h48")

    def test_antes_do_almoco(self):
        r = resultado(["08:00"], "10:00")
        self.assertEqual(r["estado"], "trabalhando")
        self.assertEqual(r["trabalhado"], "2h00")
        self.assertEqual(r["restante"], "6h48")
        self.assertEqual(r["barra"], "6h48")
        self.assertEqual(r["saida_prevista"], "16:48")

    def test_durante_o_almoco(self):
        r = resultado(["08:00", "12:00"], "12:30")
        self.assertEqual(r["estado"], "fora")
        self.assertEqual(r["trabalhado"], "4h00")
        self.assertEqual(r["restante"], "4h48")
        self.assertEqual(r["saida_prevista"], "17:18")

    def test_depois_do_almoco(self):
        r = resultado(["08:00", "12:00", "13:30"], "15:16")
        self.assertEqual(r["estado"], "trabalhando")
        self.assertEqual(r["trabalhado"], "5h46")
        self.assertEqual(r["restante"], "3h02")
        self.assertEqual(r["barra"], "3h02")
        self.assertEqual(r["saida_prevista"], "18:18")

    def test_pausa_extra_a_tarde_preserva_calculo(self):
        r = resultado(["08:00", "12:00", "13:00", "15:00", "15:15"], "16:00")
        self.assertEqual(r["batidas"], ["08:00", "12:00", "13:00", "15:00", "15:15"])
        self.assertEqual(r["trabalhado"], "6h45")
        self.assertEqual(r["restante"], "2h03")
        self.assertEqual(r["saida_prevista"], "18:03")

    def test_excedente_com_relogio_em_andamento(self):
        r = resultado(["08:00", "12:00", "13:00"], "18:00")
        self.assertEqual(r["estado"], "excedente")
        self.assertEqual(r["trabalhado"], "9h00")
        self.assertEqual(r["excedente"], "0h12")
        self.assertEqual(r["barra"], "+0h12")
        self.assertIsNone(r["restante"])
        self.assertIsNone(r["saida_prevista"])

    def test_jornada_encerrada_com_excedente(self):
        r = resultado(["08:00", "12:00", "13:00", "18:00"], "19:30")
        self.assertEqual(r["estado"], "encerrada")
        self.assertEqual(r["barra"], "+0h12")
        self.assertEqual(r["trabalhado"], "9h00")

    def test_jornada_encerrada_exata(self):
        r = resultado(["08:00", "12:00", "13:00", "17:48"], "20:00")
        self.assertEqual(r["estado"], "encerrada")
        self.assertEqual(r["barra"], "+0h00")

    def test_saida_adiantada_continua_fora(self):
        r = resultado(["08:00", "12:00"], "20:00")
        self.assertEqual(r["estado"], "fora")
        self.assertEqual(r["restante"], "4h48")

    def test_batidas_fora_de_ordem(self):
        r = resultado(["12:00", "08:00"], "12:30")
        self.assertEqual(r["batidas"], ["08:00", "12:00"])
        self.assertEqual(r["trabalhado"], "4h00")

    def test_segundos_do_relogio_sao_ignorados(self):
        agora = datetime(2026, 12, 9, 10, 0, 59)
        r = pontomais.calcular([momento("08:00")], agora, JORNADA)
        self.assertEqual(r["trabalhado"], "2h00")

    def test_jornada_configurada_muda_o_calculo(self):
        r = pontomais.calcular([momento("08:00")], momento("10:00"), pontomais.parse_duracao("6:00"))
        self.assertEqual(r["restante"], "4h00")
        self.assertEqual(r["jornada"], "6h00")

    def test_banco_e_separado_do_excedente_diario(self):
        r = pontomais.calcular([momento("08:00"), momento("12:00"), momento("13:00")], momento("18:00"), JORNADA, "pontomais", -75)
        self.assertEqual(r["excedente"], "0h12")
        self.assertEqual(r["banco_horas"], "-1h15")
        self.assertEqual(r["jornada_origem"], "pontomais")

    def test_banco_positivo_zero_e_ausente(self):
        for valor, esperado in ((90, "+1h30"), (0, "0h00"), (None, None)):
            r = pontomais.calcular([], momento("09:00"), JORNADA, banco_min=valor)
            self.assertEqual(r["banco_horas"], esperado)


class DuracaoTest(unittest.TestCase):
    def test_formatos_aceitos(self):
        for texto in ("8:48", "08:48", "8h48", "8h48m", " 8 : 48 "):
            self.assertEqual(pontomais.parse_duracao(texto), 528, texto)
        self.assertEqual(pontomais.parse_duracao("6"), 360)

    def test_formatos_invalidos(self):
        for texto in ("", "abc", "8:75", "8:4:1", None):
            with self.assertRaises(pontomais.ErroPontomais):
                pontomais.parse_duracao(texto)

    def test_formatar(self):
        self.assertEqual(pontomais.formatar_duracao(134), "2h14")
        self.assertEqual(pontomais.formatar_duracao(12), "0h12")
        self.assertEqual(pontomais.formatar_duracao(-12), "0h12")


class AlertasTest(unittest.TestCase):
    def test_alerta_apos_saida_plausivel_com_batida_aberta(self):
        periodos = [{"entrada": "08:00", "saida": "12:00"}, {"entrada": "13:00", "saida": "17:48"}]
        batidas = [momento("08:00"), momento("12:00"), momento("13:00")]
        self.assertEqual(pontomais.alertas_do_dia(batidas, momento("18:30"), periodos, {}), [])
        self.assertEqual(pontomais.alertas_do_dia(batidas, momento("19:18"), periodos, {}), ["batida_possivel"])
        self.assertEqual(pontomais.alertas_do_dia(batidas[:-1], momento("19:18"), periodos, {}), [])
        self.assertEqual(pontomais.alertas_do_dia(batidas, momento("19:18"), None, {}), [])



class ExtracaoTest(unittest.TestCase):
    def test_fim_de_semana_e_calendario_independente_das_batidas(self):
        domingo = date(2026, 12, 6)
        resposta = {"work_days": [{"time_cards": [{"date": "05/12/2026", "time": "08:00"}]}]}
        with mock.patch.object(pontomais, "cabecalhos_autenticados", return_value={}), \
             mock.patch.object(pontomais, "requisitar", return_value=resposta), \
             mock.patch.object(pontomais, "consultar_dia", return_value={"jornada_min": None, "totais": {"estado": "indisponivel"}}):
            dias = pontomais.consultar_historico({}, domingo)
        self.assertEqual(dias[0]["dia_semana"], 6)
        self.assertEqual(dias[0]["batidas"], [])
        self.assertEqual(dias[1]["dia_semana"], 5)
        self.assertEqual(dias[1]["batidas"], ["08:00"])
        self.assertIsNone(dias[0]["trabalhado_min"])
        self.assertIsNone(dias[1]["trabalhado_min"])

    def test_historico_grafico_usa_apenas_dia_processado_com_duracoes_validas(self):
        dia_processado = {"jornada_min": 480, "totais": {"estado": "oficial", "regular": "7h30", "extra": "0h30"}}
        dia_pendente = {"jornada_min": 480, "totais": {"estado": "processando"}}
        dia_parcial = {"jornada_min": None, "totais": {"estado": "oficial", "regular": "7h30", "extra": None}}
        with mock.patch.object(pontomais, "cabecalhos_autenticados", return_value={}), \
             mock.patch.object(pontomais, "requisitar", return_value={"work_days": []}), \
             mock.patch.object(pontomais, "consultar_dia", side_effect=[dia_processado, dia_pendente, dia_parcial] + [pontomais.ErroRede("sem rede")] * 3):
            historico = pontomais.consultar_historico({"token": "teste"}, DIA)
        self.assertEqual(len(historico), 7)
        self.assertIsNone(historico[0]["trabalhado_min"])
        self.assertIsNone(historico[0]["previsto_min"])
        self.assertEqual((historico[1]["trabalhado_min"], historico[1]["previsto_min"]), (480, 480))
        self.assertIsNone(historico[2]["trabalhado_min"])
        self.assertEqual(historico[2]["previsto_min"], 480)
        self.assertIsNone(historico[3]["previsto_min"])
        self.assertIsNone(historico[3]["trabalhado_min"])

    def test_periodos_e_totais_oficiais_processados(self):
        resposta = {"work_day": {"date": DIA.isoformat(), "shift_day": {"periods": [
            {"enter_time": "08:00", "leave_time": "12:00"},
            {"enter_time": "13:00", "leave_time": "17:48"},
        ]}, "process_status": {"id": 1, "name": "Processada"},
            "regular_time": 31680.0, "extra_time": 3600.0, "missing_time": 0.0, "time_balance": -1800.0}}
        self.assertEqual(pontomais.extrair_periodos(resposta, DIA), [
            {"entrada": "08:00", "saida": "12:00"}, {"entrada": "13:00", "saida": "17:48"}])
        self.assertEqual(pontomais.extrair_totais(resposta, DIA), {"estado": "oficial", "regular": "8h48", "extra": "1h00", "faltante": "0h00", "banco_dia": "-0h30", "regular_min": 528, "extra_min": 60, "faltante_min": 0, "banco_dia_min": -30})
        resposta["work_day"]["process_status"] = {"id": 2, "name": "Não processada"}
        self.assertEqual(pontomais.extrair_totais(resposta, DIA), {"estado": "processando"})
        resposta["work_day"]["shift_day"]["periods"] = None
        self.assertIsNone(pontomais.extrair_periodos(resposta, DIA))
        resposta["work_day"] = None
        self.assertEqual(pontomais.extrair_totais(resposta, DIA), {"estado": "indisponivel"})

    def test_status_so_alerta_contagens_positivas_confirmadas(self):
        self.assertEqual(pontomais.extrair_status({"statuses": {"occurrences": 2, "unsigned_closing_mirrors_count": 1}}), {"ocorrencias": 2, "espelhos_pendentes": 1})
        self.assertEqual(pontomais.extrair_status({"statuses": {"occurrences": None, "unsigned_closing_mirrors_count": False}}), {})

    def test_historico_recorta_datas_e_ignora_cartoes_sem_data(self):
        dias = [DIA, date(2026, 12, 8)]
        resposta = {"work_days": [{"time_cards": [
            {"date": "09/12/2026", "time": "08:00"},
            {"date": "08/12/2026", "time": "17:00"},
            {"date": "07/12/2026", "time": "08:00"},
            {"time": "12:00"},
            {"date": "09/12/2026", "time": "25:00"},
        ]}]}
        self.assertEqual(pontomais.extrair_historico_batidas(resposta, dias), {"2026-12-09": ["08:00"], "2026-12-08": ["17:00"]})
        with self.assertRaises(pontomais.ErroRede):
            pontomais.extrair_historico_batidas({}, dias)

    def test_jornada_por_shift_time_em_segundos_e_periodos(self):
        resposta = {"work_day": {"date": DIA.isoformat(), "shift_time": 31680.0, "shift_day": {"periods": [
            {"enter_time": "08:00", "leave_time": "12:00"},
            {"enter_time": "13:00", "leave_time": "17:48"},
        ]}}}
        self.assertEqual(pontomais.extrair_jornada(resposta, DIA), 528)
        resposta["work_day"]["shift_time"] = None
        self.assertEqual(pontomais.extrair_jornada(resposta, DIA), 528)

    def test_jornada_ausente_invalida_ou_de_outro_dia(self):
        self.assertIsNone(pontomais.extrair_jornada({}, DIA))
        for valor in (True, "31680", 31681, float("nan"), 0):
            self.assertIsNone(pontomais.extrair_jornada({"work_day": {"date": DIA.isoformat(), "shift_time": valor}}, DIA))
        self.assertIsNone(pontomais.extrair_jornada({"work_day": {"date": "2026-12-08", "shift_time": 31680}}, DIA))
        self.assertIsNone(pontomais.extrair_jornada({"work_day": {"date": DIA.isoformat(), "shift_time": 31680, "shift_day": {"periods": [{"enter_time": "08:00", "leave_time": "12:00"}]}}}, DIA))

    def test_periodo_que_atravessa_meia_noite(self):
        self.assertEqual(pontomais.minutos_dos_periodos([{"enter_time": "22:00", "leave_time": "02:00"}]), 240)

    def test_banco_oficial_do_employee_em_segundos(self):
        self.assertEqual(pontomais.extrair_banco({"employee": {"time_balance": -4500.0, "current_time_balance": 0.0}}), -75)
        self.assertEqual(pontomais.extrair_banco({"employee": {"time_balance": 5400.0}}), 90)
        for valor in (None, True, "5400", 5401, float("inf")):
            self.assertIsNone(pontomais.extrair_banco({"employee": {"time_balance": valor}}))
        self.assertIsNone(pontomais.extrair_banco({"employee": {"current_time_balance": 5400.0}}))

    def test_extrai_horarios_do_dia(self):
        resposta = {
            "work_days": [
                {
                    "time_cards": [
                        {"date": "09/12/2026", "time": "12:00"},
                        {"date": "2026-12-09", "time": "08:00"},
                        {"date": "08/12/2026", "time": "17:00"},
                        {"date": "09/12/2026", "time": None},
                    ]
                }
            ]
        }
        self.assertEqual(pontomais.extrair_batidas(resposta, DIA), ["08:00", "12:00"])

    def test_resposta_vazia(self):
        self.assertEqual(pontomais.extrair_batidas({}, DIA), [])
        self.assertEqual(pontomais.extrair_batidas({"work_days": [{"time_cards": None}]}, DIA), [])


class WidgetTest(unittest.TestCase):
    def test_hover_e_grafico_tem_traducao_pt_e_en(self):
        pasta = Path(__file__).with_name("translations")
        for idioma, grafico, batidas, saida in (
            ("pt-BR", "Trabalhado", "Batidas de hoje", "Saída prevista"),
            ("en", "Worked", "Today's punches", "Expected exit"),
        ):
            with self.subTest(idioma=idioma):
                dados = json.loads((pasta / f"{idioma}.json").read_text())
                self.assertEqual(dados["resumo"]["trabalhado"], grafico)
                self.assertEqual(dados["tooltip"]["batidas_hoje"], batidas)
                self.assertEqual(dados["tooltip"]["saida"], saida)
                self.assertTrue(dados["tooltip"]["notificacoes"])

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_hover_divide_batidas_e_saida_para_caber_no_tooltip_nativo(self):
        caminho = str(Path(__file__).with_name("widget.luau"))
        script = r'''
          local dados, linhas
          ui={}
          noctalia={pluginDir=function() return "." end, getConfig=function(k) return k=="sincronizacao_min" and 5 or "8:48" end,
            nowMs=function() return 0 end, tr=function(k) return k end,
            state={get=function() return nil end, watch=function() end, set=function() end},
            json={decode=function() return dados end},
            runAsync=function(_,callback) callback({stdout="ok"}); return true end,
            setUpdateInterval=function() end}
          barWidget={setText=function() end,setColor=function() end,setTooltip=function(rows) linhas=rows end}
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, backendIdioma="pt-BR"} end
          dofile(PATH)
          local function testar(batidas)
            dados={estado="trabalhando",barra="0h30",batidas=batidas,restante="0h30",
              saida_prevista="18:30",banco_horas="+1h00",alertas={}}
            update()
            local vistas={}
            local saida
            for _,row in ipairs(linhas) do
              if row[1]=="tooltip.batidas_hoje" or row[1]=="" then
                for horario in row[2]:gmatch("%d%d:%d%d") do table.insert(vistas,horario) end
                assert(#row[2] <= 17, "valor ainda ultrapassa a coluna estreita")
              end
              if row[1]=="tooltip.saida" then saida=row[2] end
            end
            assert(#vistas==#batidas, "batidas omitidas")
            for i,h in ipairs(batidas) do assert(vistas[i]==h, "ordem das batidas") end
            assert(saida=="18:30", "saida prevista cortada")
          end
          testar({"08:00","12:00","13:00","17:00"})
          testar({"08:00","12:00","13:00","15:00","15:15"})
          testar({"08:00","10:00","10:15","12:00","13:00","15:00","15:15","18:00"})
          testar({})
        '''.replace("PATH", '"' + caminho + '"')
        processo = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(processo.returncode, 0, processo.stderr)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_barra_mostra_horario_quando_historico_frio_excede_timeout_padrao(self):
        caminho = str(Path(__file__).with_name("widget.luau"))
        script = '''
          local texto
          local resultado = {estado="trabalhando", barra="2h14", restante_min=134,
            batidas={}, alertas={}, banco_horas="indisponível"}
          noctalia = {
            pluginDir=function() return "." end,
            getConfig=function(k) return ({jornada="8:48", lembretes=false, antecedencia=5, atraso=10, sincronizacao_min=5, idioma="system"})[k] end,
            tr=function(k) return k end,
            state={get=function() return nil end, watch=function() end, set=function() end},
            json={encode=function() return "[]" end, decode=function(s) return s == "ok" and resultado or nil end},
            runAsync=function(_, callback, timeout)
              if (timeout or 5000) < 6000 then
                callback({exitCode=143, stdout="", stderr="", timedOut=true,
                  stdoutTruncated=false, stderrTruncated=false})
              else
                callback({exitCode=0, stdout="ok", stderr="", timedOut=false,
                  stdoutTruncated=false, stderrTruncated=false})
              end
              return true
            end,
            setUpdateInterval=function() end,
            nowMs=function() return 1000000000000 end,
          }
          barWidget={setText=function(value) texto=value end,
            setColor=function() end, setTooltip=function() end}
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, trp=noctalia.trp, backendIdioma="pt-BR"} end
          dofile(PATH)
          update()
          assert(texto == "2h14", "barra ficou em " .. tostring(texto))
        '''.replace("PATH", '"' + caminho + '"')
        processo = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(processo.returncode, 0, processo.stderr)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_resumo_de_30_dias_publica_resultado_apos_consulta_lenta(self):
        caminho = str(Path(__file__).with_name("resumo.luau"))
        script = '''
          local publicado
          local resultado={estado="trabalhando", barra="2h14", batidas={},
            trabalhado="6h34", jornada="8h48", jornada_origem="pontomais",
            banco_horas="indisponível", alertas={}, historico={},
            totais_oficiais={estado="indisponivel"}}
          ui=setmetatable({}, {__index=function(_,kind)
            return function(props,children) return {kind=kind,props=props,children=children or {}} end
          end})
          noctalia={pluginDir=function() return "." end, tr=function(k) return k end,
            state={get=function() return nil end, watch=function() end,
              set=function(k,v) if k=="resultado_painel" then publicado=v.estado end end},
            json={decode=function(s) return s=="ok" and resultado or nil end},
            runAsync=function(argv,callback,timeout)
              local days30=false
              for _,v in ipairs(argv) do if v=="--dias=30" then days30=true end end
              local needed=days30 and 25000 or 6000
              if (timeout or 5000) < needed then
                callback({exitCode=143,stdout="",stderr="",timedOut=true,
                  stdoutTruncated=false,stderrTruncated=false})
              else
                callback({exitCode=0,stdout="ok",stderr="",timedOut=false,
                  stdoutTruncated=false,stderrTruncated=false})
              end
              return true
            end}
          panel={render=function() end, close=function() end}
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, trp=noctalia.trp, backendIdioma="pt-BR"} end
          dofile(PATH)
          onOpen()
          publicado=nil
          onTrinta()
          assert(publicado=="trabalhando", "resultado de 30 dias não foi publicado")
        '''.replace("PATH", '"' + caminho + '"')
        processo = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(processo.returncode, 0, processo.stderr)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_painel_tem_scroll_barras_apenas_para_dados_presentes_e_atualizacao_manual(self):
        caminho = str(Path(__file__).with_name("resumo.luau"))
        script = '''
          local arvore, comando
          local dados = {estado="trabalhando", batidas={"08:00", "12:00", "13:00", "15:00", "15:15"},
            periodos_previstos={{entrada="08:00",saida="12:00"},{entrada="13:00",saida="17:00"}},
            trabalhado="5h00", jornada="8h00", jornada_origem="pontomais",
            desatualizado=true, ultima_sincronizacao="13:00",
            resumo_periodo={processados=1,pendentes=1,regular="8h00",extra="0h30"},
            evolucao_banco={{em="08/12 12:00",saldo="+1h00",lacuna_dias=0},
                            {em="10/12 12:00",saldo="+2h00",lacuna_dias=1}},
            totais_oficiais={estado="processando"}, alertas={}, historico={
              {data="2026-12-06",dia_semana=6,batidas={},totais={estado="processando"},previsto_min=480},
              {data="2026-12-05",dia_semana=5,batidas={"08:00"},totais={estado="oficial"},previsto_min=480,trabalhado_min=450}}}
          ui = setmetatable({}, {__index=function(_,kind)
            return function(props,children) return {kind=kind,props=props,children=children or {}} end
          end})
          noctalia = {pluginDir=function() return "." end, tr=function(k) return k end,
            state={get=function(k) if k=="resultado" then return dados end; return "8:48" end,
              watch=function() end,set=function() end},
            json={decode=function() return dados end},
            runAsync=function(argv,callback) comando=argv; callback({stdout="ok"}); return true end}
          panel = {render=function(tree) arvore=tree end,close=function() end}
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, trp=noctalia.trp, backendIdioma="pt-BR"} end
          dofile(PATH)
          onOpen()
          local counts = {}
          local texts = {}
          local function visit(node)
            counts[node.kind]=(counts[node.kind] or 0)+1
            if node.kind=="label" then texts[node.props.text]=true end
            for _,child in ipairs(node.children) do visit(child) end
          end
          visit(arvore)
          assert(counts.scroll==1)
          assert(arvore.props.flexGrow==1, "a coluna raiz deve caber na altura do painel")
          assert(arvore.children[2].kind=="scroll" and arvore.children[2].props.flexGrow==1,
            "o conteudo deve receber apenas o espaco restante")
          assert(counts.progress==3)
          local cards=arvore.children[2].children
          assert(cards[1].children[1].props.text=="resumo.hoje")
          assert(cards[2].children[1].props.text=="resumo.batidas_hoje")
          assert(cards[3].children[1].props.text=="resumo.insights")
          assert(cards[#cards].children[1].props.text=="resumo.grafico")
          assert(texts["06/12 · resumo.domingo"] and texts["05/12 · resumo.sabado"])
          assert(texts["08:00–12:00"] == nil)
          for _, batida in ipairs({"1. resumo.entrada · 08:00", "2. resumo.saida_batida · 12:00",
            "3. resumo.entrada · 13:00", "4. resumo.saida_batida · 15:00", "5. resumo.entrada · 15:15"}) do
            assert(texts[batida], "batida individual ausente: " .. batida)
          end
          assert(texts["resumo.offline 13:00"])
          assert(texts["resumo.grafico"] and texts["resumo.batidas_hoje"])
          assert(not texts["resumo.resumo_periodo"])
          onDetalhes()
          texts={}
          visit(arvore)
          assert(texts["resumo.resumo_periodo"] and texts["resumo.evolucao_banco"])
          assert(texts["resumo.lacuna: 1"])
          onAtualizar()
          assert(comando[#comando]=="--atualizar")
          onTrinta()
          assert(comando[#comando]=="--dias=30")
          onPersonalizado()
          onInicio("2026-12-01")
          onFim("2026-12-06")
          onAplicar()
          assert(comando[#comando-1]=="--inicio=2026-12-01")
          assert(comando[#comando]=="--fim=2026-12-06")
        '''.replace("PATH", '"' + caminho + '"')
        processo = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(processo.returncode, 0, processo.stderr)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_cor_da_estimativa_local_na_barra(self):
        caminho = str(Path(__file__).with_name("widget.luau"))
        script = '''
          local colors = {}
          local tooltip = {}
          local opened
          local watches = {}
          local publicacoes = 0
          local result
          noctalia = {
            pluginDir = function() return "." end,
            getConfig = function(k) return ({jornada="8:48", lembretes=false, antecedencia=5, atraso=10, sincronizacao_min=5, idioma="system"})[k] end,
            state = {get = function() return nil end,
              watch = function(k,callback) watches[k] = callback end,
              set = function(k) if k == "resultado" then publicacoes = publicacoes + 1 end end},
            tr = function(k) return k end,
            json = {encode = function() return "[]" end, decode = function() return result end},
            runAsync = function(_, callback) callback({stdout = "ok"}); return true end,
            setUpdateInterval = function() end,
            nowMs = function() return 1000000000000 end,
            togglePanel = function(id) opened = id end,
          }
          barWidget = {
            setText = function() end,
            setTooltip = function(rows) tooltip = rows end,
            setColor = function(c) table.insert(colors, c) end,
          }
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, trp=noctalia.trp, backendIdioma="pt-BR"} end
          dofile(PATH)
          local function render(remaining, label, state)
            result = {estado = state or "encerrada", barra = label, batidas = {}, trabalhado = "0h00",
              jornada = "8h48", jornada_origem = "configurada", restante_min = remaining}
            update()
            return colors[#colors]
          end
          for _, case in ipairs({
            {-11, "+0h11", "#00ff9f"},
            {-10, "+0h10", "#ffff00"},
            {-9, "+0h09", "#ffff00"},
            {0, "+0h00", "#ffff00"},
            {9, "0h09", "#ffff00"},
            {10, "0h10", "#ffff00"},
            {11, "0h11", "on_surface"},
          }) do
            assert(render(case[1], case[2]) == case[3], "cor incorreta em " .. case[2])
          end
          assert(render(0, "--", "sem_batidas") == "on_surface")
          assert(render(nil, "--", "sem_batidas") == "on_surface")
          assert(render(nil, "!", "erro") == "error")
          assert(render(nil, "!", "sem_credenciais") == "primary")
          render(-12, "+0h12")
          local function value(key)
            for _, row in ipairs(tooltip) do
              if row[1] == key then return row[2] end
            end
          end
          assert(value("tooltip.banco_horas") == "tooltip.indisponivel")
          assert(value("tooltip.fallback_jornada") == nil)
          result.banco_horas = "+1h30"
          result.jornada_origem = "pontomais"
          update()
          assert(value("tooltip.banco_horas") == "+1h30")
          assert(value("tooltip.fallback_jornada") == nil)
          result.batidas = {"08:00", "12:00", "13:00", "15:00", "15:15", "18:00"}
          result.restante = "0h30"
          result.saida_prevista = "18:30"
          update()
          assert(value("tooltip.batidas_hoje") == "08:00 · 12:00")
          assert(value("tooltip.restante") == "0h30")
          assert(value("tooltip.saida") == "18:30")
          result.periodos_previstos = {{entrada = "08:00", saida = "12:00"}}
          result.totais_oficiais = {estado = "oficial", regular = "8h00", extra = "0h00", faltante = "0h00", banco_dia = "+0h00"}
          result.historico = {{data = "2026-12-09", batidas = {"08:00", "12:00"}, totais = result.totais_oficiais}}
          update()
          assert(value("tooltip.previsto") == nil)
          assert(value("tooltip.realizado") == nil)
          assert(value("tooltip.regular") == nil)
          assert(value("09/12") == nil)
          assert(#tooltip <= 8)
          result.alertas = {"batida_possivel", "ocorrencias"}
          update()
          assert(value("tooltip.notificacoes") == "2")
          assert(#tooltip <= 8)
          local antes = publicacoes
          watches.resultado_painel(result)
          assert(publicacoes == antes)
          onClick()
          assert(opened == "alepspizzetti/pontomais:resumo")
          assert(render(12, "0h12") == "on_surface")
          print("ok")
        '''.replace("PATH", '"' + caminho + '"')
        processo = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(processo.returncode, 0, processo.stderr)
        self.assertEqual(processo.stdout.strip(), "ok")


class CacheTest(unittest.TestCase):
    def test_periodo_personalizado_valida_datas_e_limite_de_30_dias(self):
        self.assertEqual(pontomais.periodo_historico(DIA, quantidade=30), (date(2026, 11, 10), DIA, 30))
        self.assertEqual(pontomais.periodo_historico(DIA, "2026-12-05", "2026-12-06"), (date(2026, 12, 5), date(2026, 12, 6), 2))
        for inicio, fim in (("2026-11-01", "2026-12-09"), ("2026-12-10", "2026-12-10"),
                            ("2026-12-09", "2026-12-08"), ("2026-02-30", "2026-12-09"),
                            ("2026-12-01", None)):
            with self.assertRaises(pontomais.ErroPontomais):
                pontomais.periodo_historico(DIA, inicio, fim)

    def test_historico_por_periodo_carrega_sob_demanda_e_respeita_ttl_no_refresh(self):
        pontomais.salvar_cache({"sessao": {"token": "teste"}, "dia": DIA.isoformat(), "batidas": [],
            "jornada_api_min": 480, "banco_min": None, "periodos": None, "totais": {"estado": "processando"},
            "status": {}, "buscado_em": self.agora.timestamp()})
        with mock.patch.object(pontomais, "consultar_historico", return_value=[]) as busca, \
             mock.patch.object(pontomais, "atualizar_cache"):
            pontomais.executar("8:48", 300, False, self.agora)
            pontomais.executar("8:48", 300, False, self.agora, dias=30)
            pontomais.executar("8:48", 300, True, self.agora, dias=30)
        self.assertEqual(busca.call_count, 2)
        busca.assert_any_call({"token": "teste"}, DIA)
        busca.assert_any_call({"token": "teste"}, DIA, 30)

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        ambiente = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.pasta.name, "XDG_CONFIG_HOME": self.pasta.name, "XDG_STATE_HOME": self.pasta.name})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.addCleanup(self.pasta.cleanup)
        self.agora = datetime(2026, 12, 9, 10, 0)

    def test_cache_salvo_com_permissao_restrita(self):
        pontomais.salvar_cache({"dia": "2026-12-09", "batidas": ["08:00"]})
        modo = stat.S_IMODE(os.stat(pontomais.arquivo_cache()).st_mode)
        self.assertEqual(modo, 0o600)
        self.assertEqual(pontomais.carregar_cache()["batidas"], ["08:00"])

    def test_usa_cache_dentro_do_ttl_sem_rede(self):
        pontomais.salvar_cache({"dia": "2026-12-09", "batidas": ["08:00"], "jornada_api_min": None, "banco_min": None, "periodos": None, "totais": {"estado": "indisponivel"}, "status": {}, "buscado_em": self.agora.timestamp() - 60})
        with mock.patch.object(pontomais, "obter_batidas", side_effect=AssertionError("não deveria ir à rede")):
            r = pontomais.executar("8:48", 300, False, self.agora)
        self.assertEqual(r["estado"], "trabalhando")
        self.assertEqual(r["restante"], "6h48")
        self.assertEqual(r["jornada_origem"], "configurada")

    def test_cache_antigo_forca_consulta_da_jornada(self):
        pontomais.salvar_cache({"dia": "2026-12-09", "batidas": ["08:00"], "buscado_em": self.agora.timestamp()})
        with mock.patch.object(pontomais, "obter_batidas", return_value=["08:00"]) as busca:
            pontomais.executar("8:48", 300, False, self.agora)
        busca.assert_called_once()

    def test_atualizacao_usa_api_e_cacheia_jornada_e_banco_junto_com_batidas(self):
        pontomais.salvar_cache({"sessao": {"token": "teste"}})
        with mock.patch.object(pontomais, "obter_batidas", return_value=["08:00"]) as batidas, \
             mock.patch.object(pontomais, "consultar_dia", return_value={"jornada_min": 480, "periodos": None, "totais": {"estado": "oficial"}}) as jornada, \
             mock.patch.object(pontomais, "consultar_banco_e_status", return_value=(-75, {})) as banco, \
             mock.patch.object(pontomais, "consultar_historico", return_value=[]) as historico:
            r = pontomais.executar("8:48", 300, False, self.agora)
            r2 = pontomais.executar("7:00", 300, False, self.agora)
        batidas.assert_called_once()
        jornada.assert_called_once_with({"token": "teste"}, DIA)
        banco.assert_called_once_with({"token": "teste"})
        historico.assert_called_once()
        self.assertEqual(r["jornada"], "8h00")
        self.assertEqual(r2["jornada"], "8h00")
        self.assertEqual(r["banco_horas"], "-1h15")

    def test_erro_nas_consultas_auxiliares_usa_fallback_e_banco_indisponivel(self):
        pontomais.salvar_cache({"sessao": {"token": "teste"}})
        with mock.patch.object(pontomais, "obter_batidas", return_value=["08:00"]), \
             mock.patch.object(pontomais, "consultar_dia", side_effect=pontomais.ErroRede("sem rede")), \
             mock.patch.object(pontomais, "consultar_banco_e_status", side_effect=pontomais.ErroRede("sem rede")), \
             mock.patch.object(pontomais, "consultar_historico", side_effect=pontomais.ErroRede("sem rede")):
            r = pontomais.executar("7:00", 300, False, self.agora)
        self.assertEqual(r["jornada"], "7h00")
        self.assertEqual(r["jornada_origem"], "configurada")
        self.assertIsNone(r["banco_horas"])

    def test_cache_de_outro_dia_nao_reusa_jornada(self):
        pontomais.salvar_cache({"dia": "2026-12-08", "batidas": ["08:00"], "jornada_api_min": 480, "banco_min": 60, "buscado_em": self.agora.timestamp()})
        with mock.patch.object(pontomais, "obter_batidas", return_value=[]):
            r = pontomais.executar("8:48", 300, False, self.agora)
        self.assertEqual(r["jornada_origem"], "configurada")
        self.assertEqual(r["jornada"], "8h48")
        self.assertIsNone(r["banco_horas"])

    def test_busca_de_novo_quando_cache_expira(self):
        pontomais.salvar_cache({"dia": "2026-12-09", "batidas": ["08:00"], "buscado_em": self.agora.timestamp() - 400})
        with mock.patch.object(pontomais, "obter_batidas", return_value=["08:00", "09:30"]) as busca:
            r = pontomais.executar("8:48", 300, False, self.agora)
        busca.assert_called_once()
        self.assertEqual(r["estado"], "fora")

    def test_atualizar_ignora_cache(self):
        pontomais.salvar_cache({"dia": "2026-12-09", "batidas": ["08:00"], "buscado_em": self.agora.timestamp()})
        with mock.patch.object(pontomais, "obter_batidas", return_value=["08:00", "09:30"]) as busca:
            pontomais.executar("8:48", 300, True, self.agora)
        busca.assert_called_once()

    def test_cache_de_outro_dia_e_ignorado(self):
        pontomais.salvar_cache({"dia": "2026-12-08", "batidas": ["08:00"], "buscado_em": self.agora.timestamp()})
        with mock.patch.object(pontomais, "obter_batidas", return_value=[]) as busca:
            r = pontomais.executar("8:48", 300, False, self.agora)
        busca.assert_called_once()
        self.assertEqual(r["estado"], "sem_batidas")

    def test_falha_de_login_nao_repete_dentro_do_ttl(self):
        with mock.patch.object(pontomais, "obter_batidas", side_effect=pontomais.ErroLogin("recusado")) as busca:
            with self.assertRaises(pontomais.ErroLogin):
                pontomais.executar("8:48", 300, False, self.agora)
            with self.assertRaises(pontomais.ErroLogin):
                pontomais.executar("8:48", 300, False, self.agora)
        busca.assert_called_once()

    def test_falha_de_rede_tenta_de_novo(self):
        with mock.patch.object(pontomais, "obter_batidas", side_effect=pontomais.ErroRede("sem rede")) as busca:
            for _ in range(2):
                with self.assertRaises(pontomais.ErroRede):
                    pontomais.executar("8:48", 300, False, self.agora)
        self.assertEqual(busca.call_count, 2)

    def test_erro_vira_json_de_erro_sem_segredos(self):
        with mock.patch.object(pontomais, "executar", side_effect=pontomais.ErroRede("Sem conexão com o Pontomais.")):
            r = pontomais.executar_seguro("8:48", 300, False)
        self.assertEqual(r, {"estado": "erro", "barra": "!", "erro": "Sem conexão com o Pontomais."})

    def test_excecao_inesperada_nao_vaza_detalhes(self):
        with mock.patch.object(pontomais, "executar", side_effect=KeyError("senha-secreta")):
            r = pontomais.executar_seguro("8:48", 300, False)
        self.assertEqual(r["estado"], "erro")
        self.assertNotIn("senha-secreta", r["erro"])


class CredenciaisTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        ambiente = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.pasta.name, "XDG_CONFIG_HOME": self.pasta.name, "XDG_STATE_HOME": self.pasta.name})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.addCleanup(self.pasta.cleanup)

    def argumentos(self, *extras):
        return pontomais.ler_argumentos(list(extras))

    def test_sem_credenciais_vira_estado_proprio(self):
        erro = pontomais.ErroSemCredenciais("faltando")
        with mock.patch.object(pontomais, "executar", side_effect=erro):
            r = pontomais.executar_seguro("8:48", 300, False)
        self.assertEqual(r, {"estado": "sem_credenciais", "barra": "!", "erro": "faltando"})

    def test_keyring_indisponivel_continua_sendo_erro(self):
        with mock.patch.object(pontomais, "executar", side_effect=pontomais.ErroCredenciais("sem keyring")):
            r = pontomais.executar_seguro("8:48", 300, False)
        self.assertEqual(r["estado"], "erro")

    def test_segredo_ausente(self):
        falha = mock.Mock(returncode=1, stdout="")
        with mock.patch.object(pontomais.subprocess, "run", return_value=falha):
            with self.assertRaises(pontomais.ErroSemCredenciais):
                pontomais.ler_segredo("cpf")
            self.assertFalse(pontomais.segredo_existe("cpf"))

    def test_gravar_segredo_envia_valor_por_stdin_e_nao_por_argv(self):
        ok = mock.Mock(returncode=0)
        with mock.patch.object(pontomais.subprocess, "run", return_value=ok) as execucao:
            pontomais.gravar_segredo("password", "Pontomais senha", "segredo-123")
        chamada = execucao.call_args
        self.assertEqual(chamada.kwargs["input"], "segredo-123")
        self.assertNotIn("segredo-123", " ".join(chamada.args[0]))
        self.assertEqual(
            chamada.args[0],
            ["secret-tool", "store", "--label=Pontomais senha", "service", "pontomais", "attribute", "password"],
        )

    def test_gravar_segredo_falha_sem_vazar_valor(self):
        falha = mock.Mock(returncode=1)
        with mock.patch.object(pontomais.subprocess, "run", return_value=falha):
            with self.assertRaises(pontomais.ErroCredenciais) as contexto:
                pontomais.gravar_segredo("password", "Pontomais senha", "segredo-123")
        self.assertNotIn("segredo-123", str(contexto.exception))

    def test_cpf_e_normalizado_para_digitos(self):
        with mock.patch.object(pontomais, "gravar_segredo") as gravar:
            pontomais.gravar_credenciais("123.456.789-09", "")
        gravar.assert_called_once_with("cpf", "Pontomais CPF", "12345678909")

    def test_cpf_invalido_nao_grava(self):
        with mock.patch.object(pontomais, "gravar_segredo") as gravar:
            with self.assertRaises(pontomais.ErroPontomais):
                pontomais.gravar_credenciais("123", "senha")
        gravar.assert_not_called()

    def test_salvar_vazio_e_erro(self):
        with self.assertRaises(pontomais.ErroPontomais):
            pontomais.gravar_credenciais("", "")

    def test_salvar_limpa_cache_e_forca_atualizacao(self):
        pontomais.salvar_cache(
            {"dia": "2026-12-09", "batidas": ["08:00"], "sessao": {"token": "velho"}, "falha_login": {"em": 1}}
        )
        resultado = {"estado": "trabalhando", "barra": "1h00"}
        with mock.patch.object(pontomais, "gravar_credenciais"), mock.patch.object(
            pontomais, "status_credenciais", return_value={"cpf": True, "senha": True}
        ), mock.patch.object(pontomais, "executar_seguro", return_value=resultado) as executar:
            saida = pontomais.acao_salvar(self.argumentos("salvar", "--cpf=12345678909", "--senha=-abc"))
        self.assertEqual(pontomais.carregar_cache(), {})
        executar.assert_called_once_with("8:48", 300, True)
        self.assertEqual(saida["resultado"], resultado)
        self.assertTrue(saida["gravado"])
        self.assertEqual(saida["credenciais"], {"cpf": True, "senha": True})

    def test_salvar_aceita_senha_comecando_com_hifen(self):
        self.assertEqual(self.argumentos("salvar", "--senha=-abc").senha, "-abc")

    def test_salvar_com_falha_devolve_erro_sem_atualizar(self):
        with mock.patch.object(pontomais, "gravar_credenciais", side_effect=pontomais.ErroPontomais("CPF inválido")), \
            mock.patch.object(pontomais, "status_credenciais", return_value={"cpf": False, "senha": False}), \
            mock.patch.object(pontomais, "executar_seguro") as executar:
            saida = pontomais.acao_salvar(self.argumentos("salvar", "--cpf=1"))
        executar.assert_not_called()
        self.assertFalse(saida["gravado"])
        self.assertEqual(saida["resultado"]["estado"], "erro")
        self.assertTrue(pontomais.teve_erro(saida))

    def test_apagar_remove_segredos_e_cache(self):
        pontomais.salvar_cache({"dia": "2026-12-09", "batidas": ["08:00"]})
        with mock.patch.object(pontomais, "apagar_segredo") as apagar, mock.patch.object(
            pontomais, "status_credenciais", return_value={"cpf": False, "senha": False}
        ):
            saida = pontomais.acao_apagar(self.argumentos("apagar"))
        self.assertEqual([c.args[0] for c in apagar.call_args_list], ["cpf", "password"])
        self.assertEqual(pontomais.carregar_cache(), {})
        self.assertEqual(saida, {"credenciais": {"cpf": False, "senha": False}})
        self.assertFalse(pontomais.teve_erro(saida))

    def test_status_nao_expoe_valores(self):
        with mock.patch.object(pontomais, "segredo_existe", side_effect=[True, False]):
            self.assertEqual(pontomais.acao_status(self.argumentos("status")),
                             {"credenciais": {"cpf": True, "senha": False}})

    def test_acao_padrao_e_calcular(self):
        self.assertEqual(self.argumentos().acao, "calcular")


if __name__ == "__main__":
    unittest.main()
