"""Bloqueio de quem erra muito, alerta de algo estranho, cabeçalhos e duas etapas do
administrador (12/12/2026): backend/seguranca.py, o middleware de main.py e auth_firebase."""
import asyncio
import base64
import json
import os
import sys
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import test_entrada_api  # noqa: E402,F401  (instala os substitutos e importa o main)
import main  # noqa: E402
import seguranca  # noqa: E402
import auth_firebase as af  # noqa: E402
from test_registros import BancoFalso  # noqa: E402


class BancoLigado(BancoFalso):
    def ligado(self):
        return True


class Req:
    def __init__(self, caminho, ip="200.1.2.3", ua="Mozilla/5.0 teste"):
        self.headers = {"content-length": "0", "x-real-ip": ip, "user-agent": ua}
        self.url = type("U", (), {"path": caminho})()
        self.client = None


class Resp:
    def __init__(self, status=200):
        self.status_code = status
        self.headers = {}


def rodar(caminho, status=200, ip="200.1.2.3"):
    mw = main.app.mws[0]

    async def prox(_req):
        return Resp(status)
    return asyncio.run(mw(Req(caminho, ip), prox))


class TestVigia(unittest.TestCase):
    def test_bloqueia_na_trigesima_falha_e_solta_depois(self):
        v = seguranca.Vigia(limite=30, janela=600, bloqueio=900)
        t0 = 1_000_000.0
        for i in range(29):
            self.assertEqual(v.falhou("1.1.1.1", t0 + i), 0)
        self.assertEqual(v.bloqueado("1.1.1.1", t0 + 30), 0)
        self.assertEqual(v.falhou("1.1.1.1", t0 + 30), 30)       # avisa uma vez só
        self.assertGreater(v.bloqueado("1.1.1.1", t0 + 31), 800)
        self.assertEqual(v.falhou("1.1.1.1", t0 + 32), 0)         # bloqueado: não conta de novo
        self.assertEqual(v.bloqueado("2.2.2.2", t0 + 31), 0)      # outro IP não é afetado
        self.assertEqual(v.bloqueado("1.1.1.1", t0 + 30 + 901), 0)

    def test_falhas_antigas_saem_da_conta(self):
        v = seguranca.Vigia(limite=3, janela=60, bloqueio=60)
        v.falhou("9.9.9.9", 0)
        v.falhou("9.9.9.9", 10)
        self.assertEqual(v.falhou("9.9.9.9", 100), 0)              # as duas primeiras já passaram de 60 s
        self.assertEqual(v.bloqueado("9.9.9.9", 101), 0)

    def test_sem_ip_nao_faz_nada(self):
        v = seguranca.Vigia(limite=1)
        self.assertEqual(v.falhou("", 0), 0)
        self.assertEqual(v.bloqueado("", 0), 0)


class TestMiddleware(unittest.TestCase):
    def setUp(self):
        self.vigia_antigo, self.alarme_antigo = main.VIGIA, main.ALARME
        main.VIGIA = seguranca.Vigia(limite=5, janela=600, bloqueio=900)
        self.eventos = []
        main.ALARME = mock.Mock()
        main.ALARME.registrar.side_effect = lambda tipo, dados, **k: self.eventos.append((tipo, dados))

    def tearDown(self):
        main.VIGIA, main.ALARME = self.vigia_antigo, self.alarme_antigo

    def test_ip_que_erra_muito_recebe_429_e_gera_evento(self):
        for _ in range(5):
            self.assertEqual(rodar("/solve", 401).status_code, 401)
        r = rodar("/solve", 200)
        self.assertEqual(r.status_code, 429)
        self.assertIn("Retry-After", r.headers)
        self.assertIn("Strict-Transport-Security", r.headers)
        self.assertEqual(len(self.eventos), 1)
        tipo, dados = self.eventos[0]
        self.assertEqual(tipo, "ip_bloqueado")
        self.assertEqual(dados["ip"], "200.1.2.3")
        self.assertEqual(dados["falhas"], 5)
        self.assertEqual(rodar("/solve", 200, ip="200.9.9.9").status_code, 200)   # outro IP segue normal
        self.assertEqual(rodar("/health", 200).status_code, 200)                  # health sempre livre

    def test_respostas_certas_e_403_nao_contam(self):
        for _ in range(20):
            rodar("/solve", 200)
            rodar("/pedidos", 403)
        self.assertEqual(rodar("/solve", 200).status_code, 200)
        self.assertEqual(self.eventos, [])

    def test_cabecalhos_novos(self):
        r = rodar("/status", 200)
        self.assertEqual(r.headers["Strict-Transport-Security"], "max-age=31536000; includeSubDomains")
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
        self.assertIn("camera=()", r.headers["Permissions-Policy"])
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertNotIn("Content-Security-Policy", rodar("/docs", 200).headers)   # /docs precisa de scripts


class TestAlarme(unittest.TestCase):
    def test_grava_evento_no_mes_e_apaga_meses_velhos(self):
        b = BancoLigado({"seguranca": {"eventos": {"2026-08": {"x": 1}, "2026-09": {"y": 1}, "2026-10": {"z": 1}}}})
        a = seguranca.Alarme(b)
        agora = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
        self.assertTrue(a.registrar("ip_bloqueado", {"ip": "1.2.3.4", "falhas": 30}, agora=agora, em_segundo_plano=False))
        mes = b.dados["seguranca"]["eventos"]["2026-12"]
        (ev,) = mes.values()
        self.assertEqual(ev["tipo"], "ip_bloqueado")
        self.assertEqual(ev["ip"], "1.2.3.4")
        self.assertEqual(ev["falhas"], 30)
        self.assertEqual(ev["em"], {".sv": "timestamp"})
        eventos = b.dados["seguranca"]["eventos"]
        self.assertNotIn("2026-08", eventos)       # 4 meses atrás: sai
        self.assertNotIn("2026-07", eventos)
        self.assertIn("2026-09", eventos)          # 3 meses atrás: fica

    def test_mesmo_evento_nao_repete_em_10_minutos(self):
        b = BancoLigado()
        a = seguranca.Alarme(b)
        t = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
        self.assertTrue(a.registrar("ip_bloqueado", {"ip": "1.2.3.4"}, agora=t, em_segundo_plano=False))
        self.assertFalse(a.registrar("ip_bloqueado", {"ip": "1.2.3.4"}, agora=t, em_segundo_plano=False))
        self.assertTrue(a.registrar("ip_bloqueado", {"ip": "5.6.7.8"}, agora=t, em_segundo_plano=False))
        depois = datetime(2026, 12, 12, 15, 11, tzinfo=timezone.utc)
        self.assertTrue(a.registrar("ip_bloqueado", {"ip": "1.2.3.4"}, agora=depois, em_segundo_plano=False))
        self.assertEqual(len(b.dados["seguranca"]["eventos"]["2026-12"]), 3)

    def test_banco_fora_do_ar_nao_derruba(self):
        b = BancoLigado()
        b.atualizar = mock.Mock(side_effect=RuntimeError("fora do ar"))
        seguranca.Alarme(b).registrar("ip_bloqueado", {"ip": "1"}, em_segundo_plano=False)   # não levanta

    def test_email_so_com_tudo_configurado_e_um_por_10_minutos(self):
        t = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
        enviados = []

        class CorreioFalso:
            def __init__(self, ligado=True):
                self._l = ligado

            def ligado(self):
                return self._l

            def enviar(self, para, assunto, texto, anexos=None, chave_unica=""):
                enviados.append((para, assunto, texto))
                return True, "ok"
        seguranca.Alarme(BancoLigado()).registrar("ip_bloqueado", {"ip": "1"}, agora=t, em_segundo_plano=False)
        seguranca.Alarme(BancoLigado(), CorreioFalso(False), "dono@gmail.com").registrar("ip_bloqueado", {"ip": "1"}, agora=t, em_segundo_plano=False)
        seguranca.Alarme(BancoLigado(), CorreioFalso(), "").registrar("ip_bloqueado", {"ip": "1"}, agora=t, em_segundo_plano=False)
        self.assertEqual(enviados, [])            # sem envio configurado ou sem destinatário: só grava
        a = seguranca.Alarme(BancoLigado(), CorreioFalso(), "dono@gmail.com")
        a.registrar("ip_bloqueado", {"ip": "1"}, agora=t, em_segundo_plano=False)
        a.registrar("ip_bloqueado", {"ip": "2"}, agora=t, em_segundo_plano=False)
        self.assertEqual(len(enviados), 1)        # um por tipo a cada 10 minutos
        para, assunto, texto = enviados[0]
        self.assertEqual(para, "dono@gmail.com")
        self.assertIn("IP bloqueado", assunto)
        self.assertIn("O IP 1 foi bloqueado", texto)

    def test_aparelho_novo_do_administrador(self):
        b = BancoLigado()
        a = seguranca.Alarme(b)
        a.registrar = mock.Mock(return_value=True)
        cod = "a1b2c3d4e5f60718293a4b5c"
        self.assertTrue(a.aparelho_admin(cod, "1.2.3.4", "Chrome no Android"))
        a.registrar.assert_called_once()
        self.assertEqual(a.registrar.call_args[0][0], "admin_aparelho_novo")
        self.assertEqual(len(b.dados["seguranca"]["aparelhos_admin"]), 1)
        (guardado,) = b.dados["seguranca"]["aparelhos_admin"].values()
        self.assertNotIn(cod, json.dumps(b.dados))          # guarda só o resumo (hash), não o código
        self.assertEqual(guardado["ip"], "1.2.3.4")
        self.assertFalse(a.aparelho_admin(cod, "9.9.9.9", "Chrome no Android"))   # já conhecido
        a.registrar.assert_called_once()
        for ruim in ("", "xyz", "A1B2C3D4E5F6071829", "../../acesso"):
            self.assertFalse(a.aparelho_admin(ruim, "1.2.3.4", "x"))
        a.registrar.assert_called_once()


class TestRegistroAparelho(unittest.TestCase):
    def test_so_o_administrador_confere_aparelho(self):
        rota = main.app.rotas[("POST", "/registro")]
        antigo_alarme, antigo_banco, antigo_reg = main.ALARME, main.BANCO, main.registros.registrar_acesso
        main.ALARME = mock.Mock()
        main.BANCO = mock.Mock()
        main.BANCO.ligado.return_value = True
        main.registros.registrar_acesso = mock.Mock()
        try:
            body = main.RegistroRequest(tipo="acesso", aparelho="a1b2c3d4e5f60718")
            req = Req("/registro")
            req.client = None
            rota(body, req, ("cliente-1", "completo"))
            main.ALARME.aparelho_admin.assert_not_called()
            rota(body, req, (main.ADMIN_UID, "completo"))
            main.ALARME.aparelho_admin.assert_called_once_with("a1b2c3d4e5f60718", "200.1.2.3", "Mozilla/5.0 teste")
            main.ALARME.aparelho_admin.side_effect = RuntimeError("banco")
            self.assertEqual(rota(body, req, (main.ADMIN_UID, "completo")), {"ok": True})   # alerta não derruba
        finally:
            main.ALARME, main.BANCO, main.registros.registrar_acesso = antigo_alarme, antigo_banco, antigo_reg


def token(uid, segundo_fator=None):
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    claims = {"user_id": uid, "sub": uid, "aud": "slog-pedidos", "iss": "https://securetoken.google.com/slog-pedidos",
              "exp": time.time() + 3600, "firebase": {"sign_in_provider": "password"}}
    if segundo_fator:
        claims["firebase"]["sign_in_second_factor"] = segundo_fator
    return "Bearer " + f"{b64({'alg': 'RS256'})}.{b64(claims)}.assinatura"


class TestDuasEtapasAdmin(unittest.TestCase):
    def setUp(self):
        af._cache.clear()
        self.antes = (af.AUTH_REQUIRED, af.ADMIN_EXIGE_2FA)
        af.AUTH_REQUIRED = True

    def tearDown(self):
        af.AUTH_REQUIRED, af.ADMIN_EXIGE_2FA = self.antes
        af._cache.clear()

    def _ok(self):
        r = mock.Mock(status_code=200, ok=True)
        r.json.return_value = True
        return r

    def test_desligado_nao_muda_nada(self):
        af.ADMIN_EXIGE_2FA = False
        with mock.patch.object(af.requests, "get", return_value=self._ok()):
            self.assertEqual(af.verificar_papel(token(af.ADMIN_UID)), (af.ADMIN_UID, "completo"))

    def test_ligado_recusa_admin_sem_codigo_e_aceita_com(self):
        af.ADMIN_EXIGE_2FA = True
        with mock.patch.object(af.requests, "get", return_value=self._ok()) as g:
            with self.assertRaises(af.AuthError) as c:
                af.verificar_papel(token(af.ADMIN_UID))
            self.assertEqual(c.exception.status, 403)     # 403: não conta para o bloqueio por IP
            g.assert_not_called()
            self.assertEqual(af.verificar_papel(token(af.ADMIN_UID, "totp")), (af.ADMIN_UID, "completo"))
            self.assertEqual(af.verificar_papel(token("cliente-1")), ("cliente-1", "completo"))   # clientes não


if __name__ == "__main__":
    unittest.main()
