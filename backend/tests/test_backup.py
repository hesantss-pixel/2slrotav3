"""Cópia do banco (backup.py), envio de e-mail (correio.py) e a rota GET /backup (14/12/2026)."""
import base64
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import test_entrada_api  # noqa: E402,F401  (instala os substitutos e importa o main)
import main  # noqa: E402
import backup  # noqa: E402
import correio  # noqa: E402


class BancoREST:
    """Responde como o REST do Firebase: ler(path, shallow=...) e atualizar(path, dados)."""

    def __init__(self, dados):
        self.d = dados
        self.lidos = []
        self.gravados = []

    def ligado(self):
        return True

    def _no(self, path):
        from urllib.parse import unquote
        no = self.d
        for k in [unquote(p) for p in path.strip("/").split("/") if p]:
            if not isinstance(no, dict) or k not in no:
                return None
            no = no[k]
        return no

    def ler(self, path, **params):
        self.lidos.append(path)
        v = self._no(path)
        if params.get("shallow") == "true" and isinstance(v, dict):
            return {k: True for k in v}
        return json.loads(json.dumps(v))

    def atualizar(self, path, dados):
        self.gravados.append((path, dados))
        no = self.d
        for k in [p for p in path.strip("/").split("/") if p]:
            no = no.setdefault(k, {})
        for k, v in dados.items():
            if v is None:
                no.pop(k, None)
            else:
                no[k] = v


FOTO = "data:image/jpeg;base64," + "A" * 5000


def banco_exemplo():
    return {
        "acesso": {"u1": True},
        "empresas": {"emp1": {"info": {"nome": "Transp X"}, "pedidos_rota": {"1": {"nf": "1"}, "2": {"nf": "2"}}}},
        "entregador": {
            "tokA": {"eid": "emp1", "info": {"motorista": "Zé"}, "paradas": [{"nf": "1"}],
                     "fotos": {"0": FOTO}, "fotos_hod": {"saida": FOTO}, "baixas": {"0": {"status": "feito"}}},
            "tokB": {"eid": "emp1", "info": {"motorista": "Ana"}},
        },
        "nome com espaço": {"x": 1},
    }


class TestCopia(unittest.TestCase):
    def test_copia_tudo_menos_as_fotos_do_motorista(self):
        b = BancoREST(banco_exemplo())
        c = backup.copiar(b, trabalhadores=2)
        self.assertEqual(c["empresas"], banco_exemplo()["empresas"])
        self.assertEqual(c["acesso"], {"u1": True})
        self.assertEqual(c["nome com espaço"], {"x": 1})            # chave com espaço vai codificada na URL
        self.assertEqual(c["entregador"]["tokA"]["baixas"], {"0": {"status": "feito"}})
        self.assertEqual(c["entregador"]["tokA"]["info"], {"motorista": "Zé"})
        self.assertNotIn("fotos", c["entregador"]["tokA"])
        self.assertNotIn("fotos_hod", c["entregador"]["tokA"])
        self.assertEqual(c["entregador"]["tokB"], {"eid": "emp1", "info": {"motorista": "Ana"}})
        self.assertFalse(any("fotos" in p for p in b.lidos))          # as fotos nem são baixadas
        self.assertEqual(backup.resumo(c), {"nos": 4, "empresas": 1, "pedidos": 2, "links_motorista": 2})

    def test_trancar_e_destrancar(self):
        cru = backup.para_json(banco_exemplo())
        arq = backup.trancar(cru, "senha-forte-do-backup")
        self.assertTrue(arq.startswith(b"RV3B1"))
        self.assertNotIn(b"Transp X", arq)                             # nada legível no arquivo
        self.assertEqual(backup.destrancar(arq, "senha-forte-do-backup"), cru)
        with self.assertRaises(Exception):
            backup.destrancar(arq, "senha-errada")
        with self.assertRaises(ValueError):
            backup.trancar(cru, "")
        self.assertNotEqual(backup.trancar(cru, "x"), backup.trancar(cru, "x"))   # sal e nonce novos a cada vez


class CorreioFalso:
    def __init__(self, ok=True):
        self.ok, self.envios = ok, []

    def ligado(self):
        return True

    def meio(self):
        return "resend"

    def enviar(self, para, assunto, texto, anexos=None, chave_unica=""):
        self.envios.append((para, assunto, texto, anexos, chave_unica))
        return (True, "ok") if self.ok else (False, "Resend recusou (HTTP 403)")


class TestAutomatico(unittest.TestCase):
    def test_manda_trancado_e_grava_estado(self):
        b, c = BancoREST(banco_exemplo()), CorreioFalso()
        agora = datetime(2026, 12, 14, 6, 30, tzinfo=timezone.utc)     # 3h30 em Brasília
        est = backup.fazer_automatico(b, c, "dono@gmail.com", "senha-forte", agora)
        self.assertTrue(est["ok"])
        para, assunto, texto, anexos, chave = c.envios[0]
        self.assertEqual(para, "dono@gmail.com")
        self.assertIn("2026-12-14", assunto)
        self.assertEqual(anexos[0][0], "rotav3-backup-2026-12-14.rv3")
        self.assertEqual(chave, "rotav3-backup-2026-12-14")            # o mesmo dia não sai duas vezes
        dados = json.loads(backup.destrancar(anexos[0][1], "senha-forte"))
        self.assertEqual(dados["empresas"]["emp1"]["info"]["nome"], "Transp X")
        self.assertNotIn("fotos", dados["entregador"]["tokA"])
        auto = b.d["seguranca"]["backup"]["auto"]
        self.assertEqual(auto["dia"], "2026-12-14")
        self.assertTrue(auto["ok"])
        self.assertEqual(auto["pedidos"], 2)

    def test_quando_fazer(self):
        b = BancoREST({})
        cedo = datetime(2026, 12, 14, 5, 0, tzinfo=timezone.utc)       # 2h em Brasília
        depois = datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)     # 4h
        self.assertFalse(backup.precisa_fazer(b, cedo, 3))
        self.assertTrue(backup.precisa_fazer(b, depois, 3))
        b.d = {"seguranca": {"backup": {"auto": {"dia": "2026-12-14", "ok": True, "em": depois.timestamp() * 1000}}}}
        self.assertFalse(backup.precisa_fazer(b, depois, 3))            # já fez hoje
        b.d["seguranca"]["backup"]["auto"]["ok"] = False
        self.assertFalse(backup.precisa_fazer(b, depois, 3))            # falhou agora: espera 1 hora
        uma_hora = datetime(2026, 12, 14, 8, 1, tzinfo=timezone.utc)
        self.assertTrue(backup.precisa_fazer(b, uma_hora, 3))
        amanha = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)
        b.d["seguranca"]["backup"]["auto"]["ok"] = True
        self.assertTrue(backup.precisa_fazer(b, amanha, 3))

    def test_falha_no_envio_fica_registrada(self):
        b = BancoREST(banco_exemplo())
        est = backup.fazer_automatico(b, CorreioFalso(ok=False), "dono@gmail.com", "s", datetime(2026, 12, 14, 7, tzinfo=timezone.utc))
        self.assertFalse(est["ok"])
        self.assertIn("403", b.d["seguranca"]["backup"]["auto"]["erro"])

    def test_desligado_diz_o_que_falta(self):
        b = BancoREST({})
        with mock.patch.object(backup.threading, "Thread") as th:
            r = backup.iniciar(b, CorreioFalso(), "dono@gmail.com", "", 3)
            self.assertFalse(r["ligado"])
            self.assertIn("BACKUP_SENHA", r["motivo"])
            th.assert_not_called()                                     # sem senha, não manda dado de cliente aberto
            cfg = b.d["seguranca"]["backup"]["config"]
            self.assertFalse(cfg["ligado"])
            self.assertEqual(cfg["para"], "do***@gmail.com")             # o e-mail aparece mascarado
            r = backup.iniciar(b, CorreioFalso(), "dono@gmail.com", "s", 3)
            self.assertTrue(r["ligado"])
            th.assert_called_once()


class TestCorreio(unittest.TestCase):
    def _resp(self, status, corpo=None):
        r = mock.Mock(status_code=status)
        r.json.return_value = corpo or {}
        return r

    def test_resend_manda_por_https_com_anexo(self):
        s = mock.Mock()
        s.post.return_value = self._resp(200, {"id": "x"})
        c = correio.Correio("re_chave", "", "robo@gmail.com", "senha", sessao=s)
        self.assertEqual(c.meio(), "resend")
        ok, _ = c.enviar("dono@gmail.com", "Assunto", "Texto", [("a.rv3", b"\x00\x01")], chave_unica="k1")
        self.assertTrue(ok)
        url = s.post.call_args[0][0]
        kw = s.post.call_args[1]
        self.assertEqual(url, "https://api.resend.com/emails")
        self.assertEqual(kw["headers"]["Authorization"], "Bearer re_chave")
        self.assertEqual(kw["headers"]["Idempotency-Key"], "k1")
        self.assertEqual(kw["json"]["from"], "ROTAV3 <onboarding@resend.dev>")
        self.assertEqual(kw["json"]["to"], ["dono@gmail.com"])
        self.assertEqual(base64.b64decode(kw["json"]["attachments"][0]["content"]), b"\x00\x01")

    def test_resend_recusa_vira_motivo(self):
        s = mock.Mock()
        s.post.return_value = self._resp(403, {"message": "You can only send testing emails to your own email address"})
        ok, motivo = correio.Correio("re_chave", sessao=s).enviar("outro@x.com", "a", "b")
        self.assertFalse(ok)
        self.assertIn("403", motivo)
        self.assertIn("own email", motivo)

    def test_anexo_grande_demais_nem_tenta(self):
        s = mock.Mock()
        ok, motivo = correio.Correio("re_chave", sessao=s).enviar("d@x.com", "a", "b", [("g", b"0" * (31 * 1024 * 1024))])
        self.assertFalse(ok)
        s.post.assert_not_called()

    def test_sem_nada_configurado(self):
        c = correio.Correio()
        self.assertFalse(c.ligado())
        self.assertIn("RESEND_API_KEY", c.enviar("d@x.com", "a", "b")[1])

    def test_smtp_bloqueado_explica(self):
        with mock.patch.object(correio.smtplib, "SMTP_SSL", side_effect=TimeoutError()):
            ok, motivo = correio.Correio("", "", "robo@gmail.com", "senha").enviar("d@x.com", "a", "b")
        self.assertFalse(ok)
        self.assertIn("Resend", motivo)

    def test_segredos_novos_saem_do_log(self):
        self.assertIn("RESEND_API_KEY", main._SEGREDOS)
        self.assertIn("BACKUP_SENHA", main._SEGREDOS)


class TestRotaBackup(unittest.TestCase):
    def test_admin_baixa_json_e_vira_alerta(self):
        rota = main.app.rotas[("GET", "/backup")]
        antes = (main.BANCO, main.ALARME)
        main.BANCO = BancoREST(banco_exemplo())
        main.ALARME = mock.Mock()
        try:
            req = type("R", (), {"headers": {"x-real-ip": "200.1.1.1", "user-agent": "Chrome"}, "client": None})()
            r = rota(req, main.ADMIN_UID)
            dados = json.loads(r.body if hasattr(r, "body") else r.content)
            self.assertEqual(dados["empresas"]["emp1"]["info"]["nome"], "Transp X")
            self.assertNotIn("fotos", dados["entregador"]["tokA"])
            self.assertIn('filename="rotav3-backup-', r.headers["Content-Disposition"])
            main.ALARME.registrar.assert_called_once()
            self.assertEqual(main.ALARME.registrar.call_args[0][0], "backup_baixado")
            self.assertEqual(main.BANCO.d["seguranca"]["backup"]["manual"]["ip"], "200.1.1.1")
        finally:
            main.BANCO, main.ALARME = antes


if __name__ == "__main__":
    unittest.main()
