"""Valide toda entrada (14/12/2026): limites nos modelos dos pedidos ao servidor."""
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import test_entrada_api  # noqa: E402,F401
import main  # noqa: E402
from pydantic import ValidationError  # noqa: E402

V = {"id": "v1", "nome": "Van", "capKg": 1500, "maxPed": 30}


class TestLimites(unittest.TestCase):
    def ruim(self, modelo, **campos):
        with self.assertRaises(ValidationError):
            modelo(**campos)

    def test_o_que_a_tela_manda_continua_valendo(self):
        main.SolveRequest(veiculos=[V] * 40, time_limit_s=30, pedidos=[{"nf": str(i)} for i in range(2000)],
                          deposito={"lat": -23.4, "lng": -46.5, "nome": "CD"}, hora_saida=420, fator_tempo=1.2)
        main.SolveRequest(veiculos=[{**V, "maxPed": 500}], time_limit_s=10)
        main.AvaliarRequest(pedidos=[{"lat": 1, "lng": 1}] * 100, hora_saida=1439)
        main.ChatRequest(mensagem="oi", cap_kg=1500)

    def test_fora_do_limite_e_recusado(self):
        self.ruim(main.SolveRequest, veiculos=[V], time_limit_s=3600)          # prenderia o servidor uma hora
        self.ruim(main.SolveRequest, veiculos=[V], time_limit_s=0)
        self.ruim(main.SolveRequest, veiculos=[{**V, "capKg": -5}])
        self.ruim(main.SolveRequest, veiculos=[{**V, "nome": "x" * 500}])
        self.ruim(main.SolveRequest, veiculos=[V] * 41)
        self.ruim(main.SolveRequest, veiculos=[V], hora_saida=-1)
        self.ruim(main.SolveRequest, veiculos=[V], pedidos=[{}] * 10001)
        self.ruim(main.Deposito, lat=123, lng=0)
        self.ruim(main.Deposito, lat=0, lng=-200)
        self.ruim(main.AvaliarRequest, pedidos=[{}] * 1001)
        self.ruim(main.KmRastroRequest, pontos=[{}] * 20001)
        self.ruim(main.TracadoRequest, pontos=[{}] * 1001)
        self.ruim(main.SugerirColetaRequest, coleta={}, veiculos=[{}] * 201)
        self.ruim(main.RegistroRequest, tipo="x" * 21)
        self.ruim(main.RegistroRequest, tipo="acesso", aparelho="a" * 41)
        self.ruim(main.GerarRequest, qual="x" * 11)
        self.ruim(main.EntradaPedidos, pedidos=[{}] * 5001)
        self.ruim(main.ChatRequest, mensagem="x" * 2001)



class TestUploads(unittest.TestCase):
    def test_conteudo_tem_de_bater_com_a_extensao(self):
        import io
        import zipfile
        import nf_parser as nf
        nf.conferir_conteudo("a.pdf", b"%PDF-1.7\n...")
        nf.conferir_conteudo("a.xml", b"\xef\xbb\xbf  <?xml version='1.0'?><nfeProc/>")
        nf.conferir_conteudo("a.csv", "nf;cidade\n1;São Paulo".encode())
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/workbook.xml", "<workbook/>")
        nf.conferir_conteudo("a.xlsx", buf.getvalue())
        for nome, conteudo in [("a.pdf", b"MZ\x90\x00 executavel"), ("a.xml", b"MZ\x90\x00"), ("a.xlsx", b"%PDF-1.4"),
                               ("a.csv", b"\x00\x01\x02binario"), ("a.xlsx", b"PK\x03\x04 quebrado")]:
            with self.assertRaises(ValueError, msg=nome):
                nf.conferir_conteudo(nome, conteudo)
        # zip-bomba: pouco no disco, enorme aberto
        bomba = io.BytesIO()
        with zipfile.ZipFile(bomba, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/worksheets/sheet1.xml", b"0" * (210 * 1024 * 1024))
        self.assertLess(len(bomba.getvalue()), 2 * 1024 * 1024)
        with self.assertRaises(ValueError):
            nf.conferir_conteudo("a.xlsx", bomba.getvalue())
        r = nf.parse_many([("nota.pdf", b"<html>nao sou pdf</html>")])
        self.assertEqual(r["pedidos"], [])
        self.assertIn("não é um PDF", r["erros"][0]["erro"])


if __name__ == "__main__":
    unittest.main()
