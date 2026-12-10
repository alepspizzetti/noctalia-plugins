import os
import stat
import tempfile
import unittest
from datetime import date, datetime
from unittest import mock

import pontomais


class MelhoriasTest(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        ambiente = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.pasta.name})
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
