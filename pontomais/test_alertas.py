import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import pontomais


class AlertasTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.temp.name})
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


if __name__ == "__main__":
    unittest.main()
