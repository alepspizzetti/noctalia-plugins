import os
import contextlib
import io
import json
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
            ("11:00", ["08:00"], "5h00", "17:00"),
            ("12:30", ["08:00", "12:00"], "4h00", "17:00"),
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
                self.assertEqual(resultado["restante"], barra)
                self.assertEqual(resultado["saida_prevista"], saida)
        sem_periodos = pontomais.calcular([pontomais.parse_horario("08:00", self.agora.date())],
                                          pontomais.parse_horario("11:00", self.agora.date()), 480)
        self.assertEqual(sem_periodos["barra"], "5h00")
        self.assertEqual(sem_periodos["saida_prevista"], "16:00")

    def test_periodos_invalidos_nao_inventam_almoco_e_offline_preserva_semantica(self):
        inicio = pontomais.parse_horario("08:00", self.agora.date())
        agora = pontomais.parse_horario("11:00", self.agora.date())
        for periodos in (None, [], [{"entrada": "08:00", "saida": "12:00"},
                                   {"entrada": "11:00", "saida": "17:00"}]):
            with self.subTest(periodos=periodos):
                resultado = pontomais.calcular([inicio], agora, 480, periodos=periodos, offline=True)
                self.assertEqual(resultado["barra"], "5h00")
                self.assertEqual(resultado["saida_prevista"], "16:00")
        confirmado = self.cache_hoje()["periodos"]
        resultado = pontomais.calcular([inicio], agora, 480, periodos=confirmado, offline=True)
        self.assertEqual(resultado["barra"], "5h00")
        self.assertEqual(resultado["saida_prevista"], "17:00")

    def test_tick_local_nao_consulta_rede_e_preserva_offline(self):
        cache = self.cache_hoje()
        cache["sincronizacao_offline"] = True
        pontomais.salvar_cache(cache)
        with mock.patch.object(pontomais, "obter_batidas", side_effect=AssertionError("rede")), \
             mock.patch.object(pontomais, "consultar_historico", side_effect=AssertionError("historico")):
            resultado = pontomais.executar("8:48", 300, False, self.agora, somente_cache=True)
        self.assertEqual(resultado["barra"], "3h00")
        self.assertTrue(resultado["desatualizado"])

    def test_manifesto_declara_preferencias_na_engrenagem(self):
        import tomllib
        manifesto = tomllib.loads(Path(__file__).with_name("plugin.toml").read_text())
        campos = {item["key"]: item for item in manifesto["setting"]}
        self.assertEqual(set(campos), {"lembretes", "antecedencia", "atraso", "alertas", "sincronizacao_min", "idioma"})
        self.assertEqual((campos["alertas"]["type"], campos["alertas"]["default"]), ("string_list", []))
        self.assertEqual((campos["lembretes"]["type"], campos["sincronizacao_min"]["min"],
                          campos["sincronizacao_min"]["max"]), ("bool", 5, 60))
        self.assertEqual({opcao["value"] for opcao in campos["idioma"]["options"]},
                         {"system", "pt-BR", "en"})

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_idioma_forcado_e_sistema(self):
        caminho = str(Path(__file__).with_name("i18n.luau"))
        script = r'''
          local idioma="pt-BR"
          local sistema="en"
          noctalia={getConfig=function() return idioma end,
            pluginDir=function() return "." end,
            readFile=function(path) return path:match("pt%-BR") and "pt" or "en" end,
            json={decode=function(raw)
              return raw=="pt" and {painel={titulo="Ponto", login_ok={one="{count} batida"}}}
                or {painel={titulo="Punch", login_ok={one="{count} punch"}}}
            end},
            tr=function(k) return k=="backend.idioma" and sistema or "system" end,
            trp=function() return "system plural" end}
          assert(dofile(PATH).tr("painel.titulo")=="Ponto")
          assert(dofile(PATH).trp("painel.login_ok",1)=="1 batida")
          assert(dofile(PATH).backendIdioma=="pt-BR")
          idioma="en"
          assert(dofile(PATH).tr("painel.titulo")=="Punch")
          assert(dofile(PATH).backendIdioma=="en")
          idioma="system"
          assert(dofile(PATH).tr("painel.titulo")=="system")
          assert(dofile(PATH).backendIdioma=="en")
          sistema="pt-BR"
          assert(dofile(PATH).backendIdioma=="pt-BR")
        '''.replace("PATH", '"' + caminho + '"')
        resultado = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_backend_traduz_erros_sem_mudar_estado(self):
        import urllib.error
        for idioma, esperado in (("pt-BR", "Sem conexão com o Pontomais."),
                                  ("en", "Cannot connect to Pontomais.")):
            with self.subTest(idioma=idioma), mock.patch.object(pontomais, "IDIOMA", idioma), \
                 mock.patch.object(pontomais.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
                with self.assertRaises(pontomais.ErroRede) as erro:
                    pontomais.requisitar("GET", "/teste", {})
                self.assertEqual(str(erro.exception), esperado)
                self.assertEqual(pontomais.montar_erro(str(erro.exception))["estado"], "erro")

    def test_backend_cli_valida_idioma_e_notificacao_traduzida(self):
        self.assertEqual(pontomais.ler_argumentos(["--idioma", "en"]).idioma, "en")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            pontomais.ler_argumentos(["--idioma", "xx"])
        cache = self.cache_hoje(["08:00", "12:00", "13:00"])
        agora = datetime(2026, 12, 9, 17, 12)
        for idioma, esperado in (("pt-BR", "Confira sua batida de saída."),
                                  ("en", "Check your clock-out punch.")):
            with self.subTest(idioma=idioma), mock.patch.object(pontomais, "IDIOMA", idioma), \
                 mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
                pontomais.notificar_batida(cache, agora, True, 5, 10)
                self.assertEqual(enviar.call_args.args[0][-1], esperado)
            for marcador in pontomais.pasta_cache().glob("aviso-*"):
                marcador.unlink()

    def test_erro_em_cache_e_saida_cli_seguem_idioma_atual(self):
        cache = {"falha_login": {"mensagem": "Não autorizado pelo Pontomais (login ou sessão inválidos).",
                                 "em": self.agora.timestamp()}}
        with mock.patch.object(pontomais, "IDIOMA", "en"):
            with self.assertRaises(pontomais.ErroLogin) as erro:
                pontomais.garantir_batidas(cache, self.agora.date(), self.agora, 300, False)
            self.assertEqual(str(erro.exception), pontomais.mensagem("login_recusado"))
            saida = io.StringIO()
            with contextlib.redirect_stdout(saida):
                codigo = pontomais.main(["--idioma", "en", "--jornada", "invalida"])
            self.assertEqual(codigo, 1)
            resultado = json.loads(saida.getvalue())
            self.assertEqual(resultado["estado"], "erro")
            self.assertIn("Invalid workload", resultado["erro"])
            self.assertNotIn("Jornada inválida", resultado["erro"])

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_painel_direito_apenas_credenciais(self):
        caminho = str(Path(__file__).with_name("panel.luau"))
        script = r'''
          local tree
          ui=setmetatable({}, {__index=function(_,kind)
            return function(props,children) return {kind=kind,props=props,children=children or {}} end
          end})
          noctalia={pluginDir=function() return "." end, tr=function(k) return k end,
            trp=function(k) return k end, nowMs=function() return 1 end,
            state={set=function() end},
            json={decode=function(s) return s=="ok" and {credenciais={cpf=false,senha=false},
              } or nil end},
            runAsync=function(argv,cb) cb({stdout="ok"}); return true end}
          panel={render=function(node) tree=node end,close=function() end}
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, trp=noctalia.trp, backendIdioma="pt-BR"} end
          dofile(PATH); onOpen()
          local found={}
          local function visit(node)
            if node.kind=="toggle" or node.kind=="slider" then found.preference=true end
            if node.kind=="input" then found.inputs=(found.inputs or 0)+1 end
            if node.kind=="scroll" then found.scroll=true end
            for _,child in ipairs(node.children) do visit(child) end
          end
          visit(tree)
          assert(found.inputs==2 and found.scroll and not found.preference)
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
          local prefs = {lembretes=true, antecedencia=10, atraso=10, sincronizacao_min=9}
          noctalia = {
            pluginDir=function() return "." end, getConfig=function(k) return prefs[k] or "8:48" end,
            nowMs=function() return now end, tr=function(k) return k end,
            state={get=function() return nil end, watch=function(k,fn) watchers[k]=fn end, set=function() end},
            json={encode=function() return "[]" end, decode=function(s)
              return {estado="trabalhando", barra="3h00", restante_min=180,
                buscado_em=600, batidas={}, alertas={}}
            end},
            runAsync=function(argv, callback)
              local args=table.concat(argv," ")
              assert(args:find("%-%-lembretes=true") and args:find("%-%-antecedencia=10")
                and args:find("%-%-atraso=10") and args:find("%-%-ttl=540"))
              local localOnly=false
              for _,arg in ipairs(argv) do if arg=="--somente-cache" then localOnly=true end end
              if localOnly then chamadas.local_tick=chamadas.local_tick+1 else chamadas.rede=chamadas.rede+1 end
              callback({stdout="result"}); return true
            end,
            setUpdateInterval=function(ms) assert(ms==60000) end,
          }
          barWidget={setText=function(s) textos[#textos+1]=s end,
            setColor=function() end, setTooltip=function() end}
          package.preload["./i18n.luau"]=function() return {tr=noctalia.tr, trp=noctalia.trp, backendIdioma="pt-BR"} end
          dofile(PATH)
          update()
          assert(chamadas.local_tick==1 and chamadas.rede==0)
          now=660000; update()
          assert(chamadas.local_tick==2 and chamadas.rede==0)
          now=1140000; update()
          assert(chamadas.rede==1)
          now=1200000; update()
          assert(chamadas.rede==1)
        '''.replace("PATH", '"' + caminho + '"')
        resultado = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
