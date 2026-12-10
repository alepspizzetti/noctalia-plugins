import os
import tempfile
import shutil
import subprocess
from pathlib import Path
import unittest
from datetime import datetime
from unittest import mock

import pontomais


class AlertasTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.temp.name, "XDG_CONFIG_HOME": self.temp.name, "XDG_STATE_HOME": self.temp.name})
        env.start()
        self.addCleanup(env.stop)
        self.agora = datetime(2026, 12, 9, 17, 15)
        self.cache = {"dia": "2026-12-09", "banco_min": 180,
                      "batidas": ["08:00", "12:00", "13:00"],
                      "periodos": [{"entrada": "08:00", "saida": "12:00"},
                                   {"entrada": "13:00", "saida": "17:00"}]}

    def test_gramatica_limiares_igualdade_e_duplicatas(self):
        regras, erros = pontomais.validar_alertas(["banco <= -02:00", "banco >= +03:00",
                                                     "banco >= +03:00", "entrada +5m", "saida +10m"])
        self.assertEqual(erros, [])
        self.assertEqual(len(regras), 4)
        self.assertEqual(regras[0], ("banco", "<=", -120))
        self.assertEqual(regras[1], ("banco", ">=", 180))
        self.assertEqual(pontomais.validar_alertas([]), ([], []))
        self.assertTrue(pontomais.condicao_banco(regras[1], 180))
        self.assertFalse(pontomais.condicao_banco(regras[0], -119))
        self.assertTrue(pontomais.condicao_banco(regras[0], -120))

    def test_regras_invalidas_e_limites(self):
        for entrada in (["os.system('x')"], ["banco >= +00:00"], ["saida +61m"],
                        ["entrada -5m"], ["x" * 65], ["entrada +5m"] * 13):
            with self.subTest(entrada=entrada):
                _, erros = pontomais.validar_alertas(entrada)
                self.assertTrue(erros)

    def test_banco_persistencia_rearme_e_edicao(self):
        regra = ("banco", ">=", 180)
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.notificar_banco(self.cache, [regra], 180, fresco=True)
            pontomais.salvar_cache(self.cache)
            recarregado = pontomais.carregar_cache()
            pontomais.notificar_banco(recarregado, [regra], 180, fresco=True)
            pontomais.notificar_banco(recarregado, [regra], 179, fresco=True)
            pontomais.notificar_banco(recarregado, [regra], 180, fresco=True)
            self.assertEqual(enviar.call_count, 2)
            pontomais.notificar_banco(recarregado, [("banco", ">=", 240)], 180, fresco=True)
            pontomais.notificar_banco(recarregado, [], 300, fresco=True)
            self.assertEqual(enviar.call_count, 2)

    def test_banco_sem_saldo_fresco_nao_notifica_nem_rearma(self):
        regra = ("banco", ">=", 180)
        with mock.patch.object(pontomais.subprocess, "run") as enviar:
            for saldo, fresco in ((180, False), (None, True), (180, False)):
                pontomais.notificar_banco(self.cache, [regra], saldo, fresco)
            enviar.assert_not_called()

    def test_banco_negativo_cruza_e_rearma(self):
        regra = ("banco", "<=", -120)
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            for saldo in (-119, -120, -150, -119, -121):
                pontomais.notificar_banco(self.cache, [regra], saldo, True)
            self.assertEqual(enviar.call_count, 2)

    def test_batida_personalizada_sem_padrao(self):
        regra = ("saida", "+", 10)
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.notificar_alertas_batida(self.cache, datetime(2026, 12, 9, 17, 9), [regra], False)
            enviar.assert_not_called()
            pontomais.notificar_alertas_batida(self.cache, self.agora, [regra], False)
            pontomais.notificar_alertas_batida(self.cache, self.agora, [regra], False)
            self.assertEqual(enviar.call_count, 1)

    def test_batida_dedupe_com_padrao_e_sem_dados(self):
        regra = ("saida", "+", 10)
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.notificar_batida(self.cache, self.agora, True, 5, 10)
            pontomais.notificar_alertas_batida(self.cache, self.agora, [regra], False)
            self.assertEqual(enviar.call_count, 1)
            self.cache["batidas"].append("17:00")
            pontomais.notificar_alertas_batida(self.cache, self.agora, [regra], False)
            self.assertEqual(enviar.call_count, 1)
            self.cache["batidas"].pop()
            pontomais.notificar_alertas_batida(self.cache, self.agora, [regra], True)
            self.cache["periodos"] = None
            pontomais.notificar_alertas_batida(self.cache, self.agora, [regra], False)
            self.assertEqual(enviar.call_count, 1)

    def test_executar_consulta_fresca_e_tick_local(self):
        self.cache["sessao"] = {"token": "sintetico"}
        pontomais.salvar_cache(self.cache)
        with mock.patch.object(pontomais, "obter_batidas", return_value=self.cache["batidas"]), \
             mock.patch.object(pontomais, "consultar_dia", return_value={"jornada_min": 480, "periodos": self.cache["periodos"], "totais": {"estado": "processando"}}), \
             mock.patch.object(pontomais, "consultar_banco_e_status", return_value=(180, {})), \
             mock.patch.object(pontomais, "consultar_historico", return_value=[]), \
             mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.executar("8:48", 300, True, self.agora, alertas=["banco >= +03:00"])
            pontomais.executar("8:48", 300, False, self.agora, somente_cache=True, alertas=["banco >= +03:00"])
            self.assertEqual(enviar.call_count, 1)

    def test_regra_invalida_retorna_erro_sem_executar_texto(self):
        regras, erros = pontomais.validar_alertas(["saida +10m", "python: os.system('x')"])
        self.assertEqual(regras, [("saida", "+", 10)])
        self.assertEqual(len(erros), 1)
        self.assertIn("2", erros[0])

    def test_crud_estruturado_migracao_e_reinicio(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.temp.name, "XDG_STATE_HOME": self.temp.name}):
            settings = pontomais.arquivo_settings()
            settings.parent.mkdir(parents=True, exist_ok=True)
            original = '[plugin_settings."alepspizzetti/pontomais"]\nalertas = ["banco >= +03:00", "saida +10m", "regra antiga"]\n'
            settings.write_text(original)
            preferencias = pontomais.arquivo_regras().parent / "preferencias.json"
            preferencias.parent.mkdir(parents=True, exist_ok=True)
            preferencias.write_bytes(b'{"lembretes": true}\n')
            regras = pontomais.carregar_regras()
            self.assertEqual(len(regras), 3)
            self.assertEqual(regras[0]["gatilho"], "banco_acima")
            self.assertEqual(regras[2]["origem"], "regra antiga")
            self.assertEqual(pontomais.backup_settings().read_text(), original)
            self.assertEqual((pontomais.backup_settings().parent / "preferencias.json.pre-alert-editor").read_bytes(), preferencias.read_bytes())
            nova = {"id": "nova", "gatilho": "entrada_ausente", "minutos": 5, "acao": "painel", "ativo": True}
            pontomais.salvar_regras(regras + [nova])
            self.assertEqual(pontomais.carregar_regras()[-1], nova)
            pontomais.salvar_regras([nova])
            self.assertEqual(pontomais.carregar_regras(), [nova])

    def test_acoes_distintas_latch_offline_e_erro(self):
        regras = [{"id": "um", "gatilho": "banco_acima", "minutos": 180, "acao": "painel", "ativo": True},
                  {"id": "dois", "gatilho": "banco_acima", "minutos": 180, "acao": "notificacao", "ativo": True}]
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.avaliar_regras_banco(self.cache, regras, 180, True)
            self.assertEqual(len(self.cache["avisos_painel"]), 1)
            self.assertEqual(enviar.call_count, 1)
            pontomais.avaliar_regras_banco(self.cache, regras, 180, False)
            pontomais.avaliar_regras_banco(self.cache, regras, 180, True)
            self.assertEqual(enviar.call_count, 1)
            pontomais.avaliar_regras_banco(self.cache, regras, 179, True)
            pontomais.avaliar_regras_banco(self.cache, regras, 180, True)
            self.assertEqual(enviar.call_count, 2)
        with self.assertRaises(pontomais.ErroPontomais):
            pontomais.validar_regras([{"id": "x", "gatilho": "banco_acima", "minutos": "180", "acao": "shell", "ativo": True}])

    def test_batida_estruturada_sem_escala_offline_e_reinicio(self):
        regras = [{"id": "saida", "gatilho": "saida_ausente", "minutos": 10, "acao": "painel", "ativo": True}]
        pontomais.avaliar_regras_batida(self.cache, self.agora, regras, True)
        self.assertNotIn("avisos_painel", self.cache)
        escala = self.cache.pop("periodos")
        pontomais.avaliar_regras_batida(self.cache, self.agora, regras, False)
        self.assertNotIn("avisos_painel", self.cache)
        self.cache["periodos"] = escala
        pontomais.avaliar_regras_batida(self.cache, self.agora, regras, False)
        self.assertEqual(len(pontomais.carregar_cache()["avisos_painel"]), 1)
        recarregado = pontomais.carregar_cache()
        pontomais.avaliar_regras_batida(recarregado, self.agora, regras, False)
        self.assertEqual(len(recarregado["avisos_painel"]), 1)
        recarregado["batidas"].append("17:00")
        pontomais.avaliar_regras_batida(recarregado, self.agora, regras, False)
        self.assertEqual(len(recarregado["avisos_painel"]), 1)

    def test_regras_equivalentes_nao_duplicam_acao(self):
        regras = [{"id": chave, "gatilho": "banco_acima", "minutos": 180, "acao": "notificacao", "ativo": True} for chave in ("a", "b")]
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.avaliar_regras_banco(self.cache, regras, 180, True)
            enviar.assert_called_once()

    def test_erro_de_gravacao_preserva_regras(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.temp.name}):
            primeira = [{"id": "a", "gatilho": "banco_acima", "minutos": 60, "acao": "painel", "ativo": True}]
            pontomais.salvar_regras(primeira)
            with self.assertRaises(pontomais.ErroPontomais):
                pontomais.salvar_regras([{"id": "a", "gatilho": "saida_ausente", "minutos": 61, "acao": "painel", "ativo": True}])
            self.assertEqual(pontomais.carregar_regras(), primeira)

    def test_edicao_rearma_nova_condicao(self):
        primeira = {"id": "a", "gatilho": "banco_acima", "minutos": 180, "acao": "notificacao", "ativo": True}
        pontomais.salvar_regras([primeira])
        with mock.patch.object(pontomais.subprocess, "run", return_value=mock.Mock(returncode=0)) as enviar:
            pontomais.avaliar_regras_banco(self.cache, [primeira], 180, True)
            editada = {**primeira, "minutos": 120}
            pontomais.salvar_regras([editada])
            recarregado = pontomais.carregar_cache()
            pontomais.avaliar_regras_banco(recarregado, [editada], 180, True)
            self.assertEqual(enviar.call_count, 2)

    @unittest.skipUnless(shutil.which("lua"), "Lua não instalado")
    def test_editor_visual_cria_edita_desativa_e_remove(self):
        caminho = str(Path(__file__).with_name("alertas.luau"))
        script = r'''
          local tree, stored, sent
          ui = setmetatable({}, {__index=function(_, kind) return function(props, children)
            return {kind=kind, props=props or {}, children=children or {}}
          end end})
          panel = {render=function(t) tree=t end, close=function() end}
          local function find(kind, label, node)
            node=node or tree
            if node.kind==kind and (not label or node.props.text==label) then return node end
            for _,child in ipairs(node.children or {}) do
              local found=find(kind,label,child); if found then return found end
            end
          end
          stored = {}
          noctalia = {
            pluginDir=function() return "." end, nowMs=function() return 1234 end,
            state={set=function() end},
            json={encode=function(v) sent=v; return "encoded" end,
              decode=function(v) return v=="saved" and {regras=stored} or {regras=stored} end},
            runAsync=function(argv,callback)
              if argv[3]=="alertas-salvar" then stored=sent; callback({stdout="saved"})
              else callback({stdout="list"}) end
              return true
            end,
          }
          package.preload["./i18n.luau"]=function() return {
            tr=function(key) return key end, backendIdioma="pt-BR"} end
          dofile(PATH)
          onOpen()
          find("button","editor.criar").props.onClick()
          find("select").props.onChange("3")
          find("input").props.onChange("10")
          local selects={}
          local function collect(node)
            if node.kind=="select" then table.insert(selects,node) end
            for _,child in ipairs(node.children or {}) do collect(child) end
          end
          collect(tree)
          selects[2].props.onChange("1")
          find("button","editor.salvar").props.onClick()
          assert(#stored==1 and stored[1].gatilho=="saida_ausente" and stored[1].acao=="painel" and stored[1].minutos==10)
          find("toggle").props.onChange("false")
          assert(stored[1].ativo==false)
          find("button","editor.editar").props.onClick()
          find("input").props.onChange("15")
          find("button","editor.salvar").props.onClick()
          assert(stored[1].minutos==15)
          find("button","editor.remover").props.onClick()
          assert(#stored==0)
        '''.replace("PATH", '"' + caminho + '"')
        resultado = subprocess.run(["lua", "-"], input=script, text=True, capture_output=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)


if __name__ == "__main__":
    unittest.main()
