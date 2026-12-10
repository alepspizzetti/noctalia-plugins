import os
import stat
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
import shutil
import subprocess
from unittest import mock

import pontomais


class MelhoriasTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        ambiente = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.pasta.name, "XDG_CONFIG_HOME": self.pasta.name})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.agora = datetime(2026, 12, 9, 14, 0)

    def cache_hoje(self, batidas=None):
        return {"dia": "2026-12-09", "batidas": batidas or ["08:00", "12:00", "13:00"],
                "jornada_api_min": 480, "banco_min": 90,
                "periodos": [{"entrada": "08:00", "saida": "12:00"}, {"entrada": "13:00", "saida": "17:00"}],
                "totais": {"estado": "processando"}, "status": {},
                "buscado_em": datetime(2026, 12, 9, 13, 0).timestamp(),
                "historicos": {"2026-12-03:2026-12-09": {"dados": [], "buscado_em": self.agora.timestamp()}}}

    def test_offline_usa_snapshot_de_hoje_e_avanca_relogio_aberto(self):
        pontomais.salvar_cache(self.cache_hoje())
        with mock.patch.object(pontomais, "obter_batidas", side_effect=pontomais.ErroRede("sem rede")):
            resultado = pontomais.executar("8:48", 300, False, self.agora)
        self.assertTrue(resultado["desatualizado"])
        self.assertEqual(resultado["ultima_sincronizacao"], "13:00")
        self.assertEqual(resultado["trabalhado"], "5h00")
        self.assertEqual(resultado["historico"], [])
        self.assertIsNone(resultado["banco_horas"])

    def test_offline_nao_usa_snapshot_de_outro_dia(self):
        cache = self.cache_hoje()
        cache["dia"] = "2026-12-08"
        pontomais.salvar_cache(cache)
        with mock.patch.object(pontomais, "obter_batidas", side_effect=pontomais.ErroRede("sem rede")):
            with self.assertRaises(pontomais.ErroRede):
                pontomais.executar("8:48", 300, False, self.agora)

    def test_reconexao_substitui_snapshot_e_remove_marcacao_offline(self):
        cache = self.cache_hoje()
        cache["sessao"] = {"token": "teste"}
        pontomais.salvar_cache(cache)
        with mock.patch.object(pontomais, "obter_batidas", side_effect=pontomais.ErroRede("sem rede")):
            self.assertTrue(pontomais.executar("8:48", 300, False, self.agora)["desatualizado"])
        with mock.patch.object(pontomais, "obter_batidas", return_value=["08:00", "12:00", "13:00", "14:00"]), \
             mock.patch.object(pontomais, "consultar_dia", return_value={"jornada_min": 480, "periodos": None, "totais": {"estado": "processando"}}), \
             mock.patch.object(pontomais, "consultar_banco_e_status", return_value=(120, {})), \
             mock.patch.object(pontomais, "consultar_historico", return_value=[]):
            resultado = pontomais.executar("8:48", 300, False, self.agora)
        self.assertFalse(resultado["desatualizado"])
        self.assertEqual(resultado["banco_horas"], "+2h00")

    def test_prefixo_apenas_apos_saida_final_planejada(self):
        periodos = self.cache_hoje()["periodos"]
        almoco = pontomais.calcular([pontomais.parse_horario(x, self.agora.date()) for x in ["08:00", "12:00"]], self.agora, 480, offline=True, periodos=periodos)
        self.assertFalse(almoco["barra"].startswith("~"))
        fim = pontomais.calcular([pontomais.parse_horario(x, self.agora.date()) for x in ["08:00", "12:00", "13:00", "17:00"]], datetime(2026, 12, 9, 18), 480, offline=True, periodos=periodos)
        self.assertTrue(fim["barra"].startswith("~"))

    def test_resumo_soma_so_processados_e_conta_pendentes(self):
        oficial = {"estado": "oficial", "regular_min": 480, "extra_min": 30, "faltante_min": 0, "banco_dia_min": 30}
        dias = [{"totais": oficial}, {"totais": {"estado": "processando"}},
                {"totais": {"estado": "oficial", "regular_min": 420, "extra_min": None, "faltante_min": 60, "banco_dia_min": None}}]
        resumo = pontomais.resumir_periodo(dias)
        self.assertEqual((resumo["processados"], resumo["pendentes"]), (2, 1))
        self.assertEqual(resumo["regular"], "15h00")
        self.assertIsNone(resumo["extra"])
        self.assertIsNone(resumo["banco_dia"])

    def test_snapshots_do_banco_limitados_e_privados(self):
        cache = {}
        for dia in range(1, 32):
            pontomais.registrar_saldo(cache, datetime(2026, 12, dia, 12), dia)
        self.assertLessEqual(len(cache["evolucao_banco"]), 30)
        pontomais.salvar_cache(cache)
        self.assertEqual(stat.S_IMODE(os.stat(pontomais.arquivo_cache()).st_mode), 0o600)

    def test_lembretes_exigem_agenda_de_hoje_e_deduplicam(self):
        cache = self.cache_hoje(["08:00", "12:00", "13:00"])
        agora = datetime(2026, 12, 9, 17, 12)
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.notificar_batida(cache, agora, True, 5, 10, offline=False)
            pontomais.notificar_batida(cache, agora, True, 5, 10, offline=False)
        enviar.assert_called_once()
        self.assertIn("notification-show", enviar.call_args.args[0])
        marcadores = list(pontomais.pasta_cache().glob("aviso-*"))
        self.assertEqual(len(marcadores), 1)
        self.assertEqual(stat.S_IMODE(os.stat(marcadores[0]).st_mode), 0o600)
        recarregado = self.cache_hoje(["08:00", "12:00", "13:00"])
        with mock.patch.object(pontomais.subprocess, "run") as enviar:
            pontomais.notificar_batida({}, agora, True, 5, 10, offline=False)
            pontomais.notificar_batida(cache, agora, True, 5, 10, offline=True)
            pontomais.notificar_batida(recarregado, agora, True, 5, 10, offline=False)
        enviar.assert_not_called()

    def test_sem_escala_confirmada_nao_notifica(self):
        cache = self.cache_hoje([])
        cache["periodos"] = None
        with mock.patch.object(pontomais.subprocess, "run") as enviar:
            pontomais.notificar_batida(cache, datetime(2026, 12, 9, 7, 55), True, 5, 10)
        enviar.assert_not_called()

    def test_falha_no_envio_deixa_lembrete_disponivel_para_retry(self):
        cache = self.cache_hoje()
        agora = datetime(2026, 12, 9, 17, 12)
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=1)):
            pontomais.notificar_batida(cache, agora, True, 5, 10)
        self.assertEqual(list(pontomais.pasta_cache().glob("aviso-*")), [])

    def test_pausa_planejada_antes_durante_e_depois(self):
        periodos = self.cache_hoje()["periodos"]
        casos = [
            ("11:00", ["08:00"], "6h00", "17:00"),
            ("12:30", ["08:00", "12:00"], "4h30", "17:00"),
            ("14:00", ["08:00", "12:00", "13:00"], "3h00", "17:00"),
            ("14:00", ["08:00", "12:00", "12:30"], "2h30", "16:30"),
            ("14:00", ["08:00", "12:00", "13:30"], "3h30", "17:30"),
        ]
        for hora, batidas, barra, saida in casos:
            with self.subTest(hora=hora, batidas=batidas):
                agora = pontomais.parse_horario(hora, self.agora.date())
                reais = [pontomais.parse_horario(x, agora.date()) for x in batidas]
                resultado = pontomais.calcular(reais, agora, 480, periodos=periodos)
                self.assertEqual(resultado["barra"], barra)
                self.assertEqual(resultado["saida_prevista"], saida)
        sem_periodos = pontomais.calcular([pontomais.parse_horario("08:00", self.agora.date())],
                                          pontomais.parse_horario("11:00", self.agora.date()), 480)
        self.assertEqual(sem_periodos["barra"], "5h00")

    def test_tick_local_nao_consulta_rede_e_preserva_offline(self):
        cache = self.cache_hoje()
        cache["sincronizacao_offline"] = True
        pontomais.salvar_cache(cache)
        with mock.patch.object(pontomais, "obter_batidas", side_effect=AssertionError("rede")), \
             mock.patch.object(pontomais, "consultar_historico", side_effect=AssertionError("historico")):
            resultado = pontomais.executar("8:48", 300, False, self.agora, somente_cache=True)
        self.assertEqual(resultado["barra"], "3h00")
        self.assertTrue(resultado["desatualizado"])

    def test_preferencias_persistem_com_validacao_e_permissoes(self):
        self.assertEqual(pontomais.carregar_preferencias()["sincronizacao_min"], 5)
        esperado = {"lembretes": True, "antecedencia": 10, "atraso": 15, "sincronizacao_min": 10}
        self.assertEqual(pontomais.salvar_preferencias(esperado), esperado)
        self.assertEqual(pontomais.carregar_preferencias(), esperado)
        self.assertEqual(stat.S_IMODE(os.stat(pontomais.arquivo_preferencias()).st_mode), 0o600)
        for invalido in ({**esperado, "sincronizacao_min": 1}, {**esperado, "atraso": 31},
                         {**esperado, "lembretes": "true"}):
            with self.assertRaises(pontomais.ErroPontomais):
                pontomais.salvar_preferencias(invalido)
        self.assertEqual(pontomais.carregar_preferencias(), esperado)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_painel_mostra_e_salva_preferencias_efetivas(self):
        caminho = str(Path(__file__).with_name("panel.luau"))
        script = r'''
          local tree, saved, changed
          local prefs={lembretes=true, antecedencia=8, atraso=12, sincronizacao_min=20}
          ui=setmetatable({}, {__index=function(_,kind)
            return function(props,children) return {kind=kind,props=props,children=children or {}} end
          end})
          noctalia={pluginDir=function() return "." end, tr=function(k) return k end,
            trp=function(k) return k end, nowMs=function() return 1 end,
            state={set=function(k,v) if k=="preferencias" then changed=v end end},
            json={decode=function(s) return s=="ok" and {credenciais={cpf=false,senha=false},
              preferencias=prefs} or nil end},
            runAsync=function(argv,cb) if argv[3]=="configurar" then saved=argv end;
              cb({stdout="ok"}); return true end}
          panel={render=function(node) tree=node end,close=function() end}
          dofile(PATH); onOpen()
          local found={}
          local function visit(node)
            if node.kind=="toggle" then found.toggle=node.props.checked end
            if node.kind=="slider" then found[node.props.max]=node.props.value end
            if node.kind=="scroll" then found.scroll=true end
            for _,child in ipairs(node.children) do visit(child) end
          end
          visit(tree)
          assert(found.toggle and found[15]==8 and found[30]==12 and found[60]==20 and found.scroll)
          onLembretes("false"); onsincronizacao_min("10"); onSalvarPreferencias()
          assert(saved and changed and changed.sincronizacao_min==10)
          local args=table.concat(saved," ")
          assert(args:find("%-%-lembretes=false") and args:find("%-%-sincronizacao%-min=10"))
        '''.replace("PATH", '"' + caminho + '"')
        resultado = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_widget_tick_local_e_sincronizacao_separada(self):
        caminho = str(Path(__file__).with_name("widget.luau"))
        script = r'''
          local now = 600000
          local chamadas = {local_tick=0, rede=0}
          local watchers = {}
          local textos = {}
          local prefs = {lembretes=false, antecedencia=5, atraso=10, sincronizacao_min=5}
          noctalia = {
            pluginDir=function() return "." end, getConfig=function() return "8:48" end,
            nowMs=function() return now end, tr=function(k) return k end,
            state={get=function() return nil end, watch=function(k,fn) watchers[k]=fn end, set=function() end},
            json={decode=function(s)
              if s=="prefs" then return {preferencias=prefs} end
              return {estado="trabalhando", barra="3h00", restante_min=180,
                buscado_em=600, batidas={}, alertas={}}
            end},
            runAsync=function(argv, callback)
              if argv[3]=="preferencias" then callback({stdout="prefs"}); return true end
              local localOnly=false
              for _,arg in ipairs(argv) do if arg=="--somente-cache" then localOnly=true end end
              if localOnly then chamadas.local_tick=chamadas.local_tick+1 else chamadas.rede=chamadas.rede+1 end
              callback({stdout="result"}); return true
            end,
            setUpdateInterval=function(ms) assert(ms==60000) end,
          }
          barWidget={setText=function(s) textos[#textos+1]=s end,
            setColor=function() end, setTooltip=function() end}
          dofile(PATH)
          update()
          assert(chamadas.local_tick==1 and chamadas.rede==0)
          now=660000; update()
          assert(chamadas.local_tick==2 and chamadas.rede==0)
          now=900000; update()
          assert(chamadas.rede==1)
          now=960000; update()
          assert(chamadas.rede==1)
          prefs.sincronizacao_min=10
          watchers.preferencias(prefs)
          assert(chamadas.rede==1)
        '''.replace("PATH", '"' + caminho + '"')
        resultado = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
