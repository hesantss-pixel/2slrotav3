"""Registro de acesso (Marco Civil, 6 meses) e IP do aceite (backend/registros.py)."""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import registros as rg  # noqa: E402


class BancoFalso:
    def __init__(self, dados=None):
        self.dados = dados or {}
        self.patches = []

    def _no(self, path, criar=False):
        no = self.dados
        for k in [p for p in path.split("/") if p]:
            if k not in no:
                if not criar:
                    return None
                no[k] = {}
            no = no[k]
        return no

    def ler(self, path):
        return self._no(path)

    def atualizar(self, path, dados):
        self.patches.append((path, dados))
        no = self._no(path, criar=True)
        for k, v in dados.items():
            if v is None:
                no.pop(k, None)
            elif isinstance(v, dict) and isinstance(no.get(k), dict):
                no[k].update(v)
            else:
                no[k] = v


class TestIp(unittest.TestCase):
    def test_usa_x_real_ip_e_guarda_o_xff(self):
        ip, xff = rg.ip_da_requisicao({"X-Real-IP": "200.1.2.3", "X-Forwarded-For": "9.9.9.9, 200.1.2.3"}, "10.0.0.1")
        self.assertEqual((ip, xff), ("200.1.2.3", "9.9.9.9, 200.1.2.3"))

    def test_sem_x_real_ip_usa_o_primeiro_do_xff(self):
        self.assertEqual(rg.ip_da_requisicao({"x-forwarded-for": "200.1.2.3, 10.1.1.1"})[0], "200.1.2.3")

    def test_sem_cabecalho_usa_o_cliente(self):
        self.assertEqual(rg.ip_da_requisicao({}, "10.0.0.1"), ("10.0.0.1", ""))


class TestAcesso(unittest.TestCase):
    def test_grava_no_mes_com_hora_do_servidor(self):
        b = BancoFalso()
        agora = datetime(2027, 3, 10, 12, 0, tzinfo=timezone.utc)
        onde = rg.registrar_acesso(b, "uid-ana", "completo", "200.1.2.3", "200.1.2.3", "Mozilla", agora)
        mes, chave = onde.split("/")
        reg = b.dados["registros_acesso"]["2027-03"][chave]
        self.assertEqual(mes, "2027-03")
        self.assertEqual(reg["em"], {".sv": "timestamp"})
        self.assertEqual((reg["uid"], reg["papel"], reg["ip"], reg["ua"]), ("uid-ana", "completo", "200.1.2.3", "Mozilla"))

    def test_apaga_o_que_passa_de_6_meses(self):
        b = BancoFalso({"registros_acesso": {"2026-08": {"a": {}}, "2026-09": {"b": {}}, "2026-10": {"c": {}}}})
        rg.registrar_acesso(b, "u", "completo", "1.1.1.1", "", "", datetime(2027, 4, 2, tzinfo=timezone.utc))
        # abril/2027: fica de outubro/2026 em diante (6 meses antes + o atual)
        self.assertEqual(sorted(b.dados["registros_acesso"]), ["2026-10", "2027-04"])

    def test_mes_antes_vira_o_ano(self):
        agora = datetime(2027, 1, 15, tzinfo=timezone.utc)
        self.assertEqual(rg.mes_antes(agora, 7), "2026-06")
        self.assertEqual(rg.mes_antes(agora, 1), "2026-12")
        self.assertEqual(rg.mes_antes(agora, 13), "2025-12")


class TestAceite(unittest.TestCase):
    def test_completa_o_ip_dos_aceites_do_usuario(self):
        b = BancoFalso({"aceites": {"uid-ana": {"usuario_1-0": {"doc": "usuario"}, "contrato_1-0": {"doc": "contrato"}}}})
        n = rg.completar_aceites(b, "uid-ana", ["usuario_1-0", "contrato_1-0"], "200.1.2.3", "200.1.2.3", "Mozilla")
        self.assertEqual(n, 2)
        reg = b.dados["aceites"]["uid-ana"]["usuario_1-0"]
        self.assertEqual((reg["ip"], reg["ua_servidor"], reg["ip_em"]), ("200.1.2.3", "Mozilla", {".sv": "timestamp"}))

    def test_nao_troca_ip_ja_gravado_nem_cria_registro(self):
        b = BancoFalso({"aceites": {"uid-ana": {"usuario_1-0": {"doc": "usuario", "ip": "1.1.1.1"}}}})
        self.assertEqual(rg.completar_aceites(b, "uid-ana", ["usuario_1-0", "contrato_1-0"], "9.9.9.9", "", ""), 0)
        self.assertEqual(b.dados["aceites"]["uid-ana"]["usuario_1-0"]["ip"], "1.1.1.1")
        self.assertNotIn("contrato_1-0", b.dados["aceites"]["uid-ana"])
        self.assertEqual(b.patches, [])

    def test_so_mexe_nos_registros_do_proprio_usuario(self):
        b = BancoFalso({"aceites": {"uid-bia": {"usuario_1-0": {"doc": "usuario"}}}})
        self.assertEqual(rg.completar_aceites(b, "uid-ana", ["usuario_1-0"], "9.9.9.9", "", ""), 0)
        self.assertNotIn("ip", b.dados["aceites"]["uid-bia"]["usuario_1-0"])

    def test_chave_estranha_e_recusada(self):
        b = BancoFalso()
        for ruim in ["../acesso/x", "usuario_1/0", "contrato", "outra_1-0", 5]:
            with self.assertRaises(ValueError):
                rg.completar_aceites(b, "uid-ana", [ruim], "1.1.1.1", "", "")


if __name__ == "__main__":
    unittest.main()
