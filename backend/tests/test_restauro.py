"""Voltar uma cópia do banco, ensaio de restauração, cópia das fotos e aviso de falha (25/12/2026).
Usa um banco local por HTTP (rtdb_local.py) com o cliente de verdade (entrada.Banco)."""
import ast
import io
import json
import os
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import test_entrada_api  # noqa: E402,F401  (instala os substitutos e importa o main)
from test_backup import CorreioFalso  # noqa: E402
from rtdb_local import BancoLocal  # noqa: E402
import backup  # noqa: E402
import correio  # noqa: E402
import entrada  # noqa: E402
import main  # noqa: E402
import restauro  # noqa: E402
import seguranca  # noqa: E402

AGORA = datetime(2026, 12, 25, 7, 0, tzinfo=timezone.utc)      # 4h em Brasília
MS = int(AGORA.timestamp() * 1000)


def foto(n, tam=3000):
    return "data:image/jpeg;base64," + (f"{n:04d}" * (tam // 4))


def exemplo():
    return {
        "acesso": {"ana": True, "bia": True},
        "membros": {"ana": "emp1", "bia": "emp2", "caio": "emp1"},
        "aceites": {"ana": {"contrato_1": {"doc": "contrato", "em": 1}}},
        "empresas": {
            "emp1": {"info": {"nome": "Transportadora Exemplo"}, "aceite_contrato": {"1-0": {"uid": "ana", "em": 1}},
                     "pedidos_rota": {"100": {"nf": "100", "peso": 12.5, "cidade": "São Paulo", "itens": [{"d": "cx"}, {"d": "sc"}]},
                                      "C_101": {"nf": "101", "urgente": False}},
                     "rotas_confirmadas": {"r1": {"paradas": [{"nf": "100"}], "token": "tokA"}}},
            "emp2": {"info": {"nome": "Outra"}, "pedidos_rota": {"7": {"nf": "7"}}},
        },
        "entregador": {
            "tokA": {"eid": "emp1", "expira": MS + 86400000, "paradas": [{"nf": "100"}, {"nf": "101"}],
                     "baixas": {"0": {"status": "feito", "hora": 111, "temFoto": True}},
                     "hodometro": {"ini": {"km": 10, "hora": 90, "temFoto": True}},
                     "fotos": {"0": foto(1)}, "fotos_hod": {"ini": foto(2)}},
            "tokB": {"eid": "emp2", "expira": MS - 1000, "paradas": [{"nf": "7"}],
                     "baixas": {"0": {"status": "feito", "hora": 50, "temFoto": True}}, "fotos": {"0": foto(3)}},
            "tokC": {"eid": "emp1", "expira": MS - 1000, "paradas": [{"nf": "9"}]},
        },
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.srv = BancoLocal()
        self.srv.__enter__()
        self.addCleanup(self.srv.__exit__)
        self.srv.semear(exemplo())
        self.b = entrada.Banco(self.srv.url, self.srv.segredo)

    def copia(self):
        """A cópia como chega por e-mail: trancada e aberta de novo."""
        return restauro.abrir(backup.trancar(backup.para_json(backup.copiar(self.b)), "s"), ["errada", "s"])[1]


class TestAbrir(unittest.TestCase):
    def test_senha_do_servidor_ou_digitada(self):
        arq = backup.trancar(b'{"empresas":{"e":{"x":1}}}', "antiga")
        self.assertEqual(restauro.abrir(arq, ["nova", "antiga"])[0], "dados")
        for arquivo, senhas, trecho in ((arq, ["nova", ""], "Senha errada"), (b"PK\x03\x04", ["x"], "não é uma cópia"),
                                        (backup.trancar(b'{"a":1}', "s"), ["s"], "não tem dados")):
            with self.assertRaises(restauro.ErroRestauro) as e:
                restauro.abrir(arquivo, senhas)
            self.assertIn(trecho, str(e.exception))

    def test_diferencas_ignora_formato_mas_nao_valor(self):
        self.assertEqual(restauro.diferencas({"a": [1, None, 3], "v": {}}, {"a": {"0": 1, "2": 3}}), [])
        self.assertEqual(restauro.diferencas({"a": {"b": 1, "c": 2}}, {"a": {"b": 9, "d": 2}}), ["a/b", "a/c", "a/d"])
        self.assertEqual(restauro.diferencas({"a": True}, {"a": 1}), ["a"])      # em Python True == 1


class TestVoltarEmpresa(Base):
    def test_volta_uma_empresa_sem_tocar_nas_outras(self):
        c = self.copia()
        # depois da cópia: emp1 perde os pedidos e um link; emp2 continua trabalhando
        self.b.atualizar("", {"empresas/emp1/pedidos_rota": None, "empresas/emp1/pedidos_rota_x": {"lixo": 1},
                              "entregador/tokC": None, "membros/ana": None, "empresas/emp2/pedidos_rota/8": {"nf": "8"},
                              "entregador/tokA/baixas/1": {"status": "feito", "hora": 222}})
        r = restauro.voltar_empresa(self.b, c, "emp1")
        d = self.srv.dados()
        self.assertEqual(restauro.diferencas(d["empresas"]["emp1"], exemplo()["empresas"]["emp1"]), [])
        self.assertTrue(r["conferido"])
        self.assertEqual((r["pedidos"], r["rotas"], r["links"]), (2, 1, 1))       # tokC voltou
        self.assertIn("tokC", d["entregador"])
        self.assertIn("1", d["entregador"]["tokA"]["baixas"])                       # link vivo não é trocado
        self.assertIn("8", d["empresas"]["emp2"]["pedidos_rota"])                   # a outra empresa segue como está
        self.assertNotIn("ana", d["membros"])                                       # acesso não volta sozinho
        self.assertEqual(r["sem_acesso"], 1)

    def test_grava_tudo_de_uma_vez_ou_nada(self):
        c = self.copia()
        antes = self.srv.dados()
        self.srv.falhar = lambda m, p: 500 if m == "PATCH" else None
        with self.assertRaises(entrada.ErroBanco):
            restauro.voltar_empresa(self.b, c, "emp1")
        self.assertEqual(self.srv.dados(), antes)
        self.srv.falhar = None
        self.srv.pedidos.clear()
        restauro.voltar_empresa(self.b, c, "emp1")
        self.assertEqual([p for p in self.srv.pedidos if p[0] == "PATCH"], [("PATCH", "")])

    def test_empresa_que_nao_esta_na_copia(self):
        with self.assertRaises(restauro.ErroRestauro):
            restauro.voltar_empresa(self.b, self.copia(), "emp9")

    def test_copia_de_uma_empresa_serve_para_voltar_atras(self):
        antes = self.srv.dados()
        so = restauro.copia_da_empresa(self.b, "emp1")
        self.assertEqual(set(so["empresas"]), {"emp1"})
        self.assertEqual(set(so["entregador"]), {"tokA", "tokC"})
        self.assertNotIn("fotos", so["entregador"]["tokA"])
        self.b.atualizar("", {"empresas/emp1": {"info": {"nome": "outra versão"}}})
        restauro.voltar_empresa(self.b, so, "emp1")
        self.assertEqual(self.srv.dados(), antes)

    def test_resumo_mostra_copia_e_hoje(self):
        c = self.copia()
        self.b.atualizar("", {"empresas/emp1/pedidos_rota/100": None})
        r = {e["eid"]: e for e in restauro.resumo_empresas(self.b, c)}
        self.assertEqual((r["emp1"]["copia"]["pedidos"], r["emp1"]["hoje"]["pedidos"]), (2, 1))
        self.assertEqual(r["emp1"]["nome"], "Transportadora Exemplo")


class TestEnsaio(Base):
    def setUp(self):
        super().setUp()
        self.dsrv = BancoLocal("segredo-teste")
        self.dsrv.__enter__()
        self.addCleanup(self.dsrv.__exit__)
        self.d = entrada.Banco(self.dsrv.url, self.dsrv.segredo)

    def test_ensaio_completo_limpa_no_fim_e_nao_toca_na_producao(self):
        antes = self.srv.dados()
        r = restauro.ensaiar(self.b, self.d, "s", AGORA)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["empresas"], r["pedidos"], r["links_motorista"], r["fotos"]), (2, 3, 3, 3))
        self.assertEqual(self.dsrv.dados(), {})
        self.assertEqual(self.srv.dados(), antes)
        self.assertNotIn("PATCH", {m for m, _ in self.srv.pedidos})
        self.assertIn("total", r["segundos"])

    def test_recusa_producao_e_projeto_com_dados(self):
        r = restauro.ensaiar(self.b, entrada.Banco(self.srv.url.upper().replace("HTTP", "http"), self.srv.segredo), "s", AGORA)
        self.assertIn("produção", r["erro"])
        self.assertEqual(self.srv.dados(), restauro.igualar(exemplo()))
        self.dsrv.semear({"loja": {"x": 1}})
        r = restauro.ensaiar(self.b, self.d, "s", AGORA)
        self.assertIn("já tem dados", r["erro"])
        self.assertEqual(self.dsrv.dados(), {"loja": {"x": 1}})
        self.assertIn("ENSAIO_FIREBASE_URL", restauro.ensaiar(self.b, entrada.Banco("", ""), "s")["erro"])

    def test_ensaio_que_caiu_no_meio_pode_ser_refeito(self):
        self.dsrv.semear({restauro.MARCA_ENSAIO: {"em": 1}, "empresas": {"velha": {"x": 1}}})
        self.assertTrue(restauro.ensaiar(self.b, self.d, "s", AGORA)["ok"])
        self.assertEqual(self.dsrv.dados(), {})

    def test_restauracao_errada_reprova(self):
        """Se um campo se perder na volta, o ensaio tem de acusar (e limpar o projeto de teste)."""
        original = restauro._gravar_tudo

        def perde(destino, dados):
            original(destino, dados)
            destino.atualizar("empresas/emp1/pedidos_rota/100", {"peso": 99})
        with mock.patch.object(restauro, "_gravar_tudo", perde):
            r = restauro.ensaiar(self.b, self.d, "s", AGORA)
        self.assertFalse(r["ok"])
        self.assertEqual(r["diferencas"], ["empresas/emp1/pedidos_rota/100/peso"])
        self.assertEqual(self.dsrv.dados(), {})


class TestFotos(Base):
    def fazer(self, c=None, agora=AGORA, alarme=None):
        c = c or CorreioFalso()
        return backup.fazer_fotos(self.b, c, "dono@gmail.com", "s", agora, alarme), c

    def test_cada_foto_vai_uma_vez(self):
        est, c = self.fazer()
        self.assertTrue(est["ok"], est)
        self.assertEqual((est["fotos"], est["partes"], len(c.envios)), (3, 1, 1))
        tipo, d = restauro.abrir(c.envios[0][3][0][1], ["s"])
        self.assertEqual(tipo, "fotos")
        self.assertEqual(d["entregador"]["tokA"], {"eid": "emp1", "fotos": {"0": foto(1)}, "fotos_hod": {"ini": foto(2)}})
        self.srv.pedidos.clear()
        est, c = self.fazer()
        self.assertEqual((est["ok"], est["fotos"], c.envios), (True, 0, []))
        lidas = [p for _, p in self.srv.pedidos if re.search(r"/fotos(_hod)?/", p)]
        self.assertEqual(lidas, [])                                                 # não baixa a mesma foto de novo

    def test_baixa_corrigida_manda_a_foto_nova(self):
        self.fazer()
        self.b.atualizar("entregador/tokA", {"fotos/0": foto(9), "baixas/0/hora": 333})
        est, c = self.fazer()
        self.assertEqual(est["fotos"], 1)
        self.assertEqual(restauro.abrir(c.envios[0][3][0][1], ["s"])[1]["entregador"]["tokA"]["fotos"]["0"], foto(9))

    def test_link_vencido_sai_da_lista_so_depois_de_copiado(self):
        self.fazer()                                                                # tokC (vencido, sem foto) já sai
        m = self.srv.dados()["seguranca"]["backup_fotos"]
        self.assertTrue(m["tokC"]["fim"])
        self.assertNotIn("fim", m["tokB"])
        self.fazer()
        m = self.srv.dados()["seguranca"]["backup_fotos"]
        self.assertTrue(m["tokB"]["fim"])
        self.assertNotIn("fim", m["tokA"])                                          # link que ainda vale continua olhado

    def test_email_que_falha_nao_marca_como_copiada(self):
        est, _ = self.fazer(CorreioFalso(ok=False))
        self.assertFalse(est["ok"])
        self.assertIn("403", est["erro"])
        self.assertNotIn("backup_fotos", self.srv.dados().get("seguranca", {}))
        self.assertEqual(self.fazer()[0]["fotos"], 3)

    def test_divide_em_arquivos_e_continua_depois(self):
        with mock.patch.object(backup, "PARTE_FOTOS", 3500), mock.patch.object(backup, "MAX_PARTES", 2):
            est, c = self.fazer()
            self.assertEqual((est["ok"], est["fotos"], est["partes"], est["pendentes"]), (False, 2, 2, 1))
            self.assertEqual(len({e[4] for e in c.envios}), 2)                      # chave única diferente por arquivo
            est, _ = self.fazer()
        self.assertEqual((est["ok"], est["fotos"], est["pendentes"]), (True, 1, 0))

    def test_voltar_so_as_que_faltam(self):
        _, c = self.fazer()
        d = restauro.abrir(c.envios[0][3][0][1], ["s"])[1]
        self.b.atualizar("", {"entregador/tokA/fotos": None, "entregador/tokA/fotos_hod/ini": foto(8), "entregador/tokB": None})
        self.assertEqual(restauro.voltar_fotos(self.b, d), {"voltaram": 1, "ja_existiam": 1, "sem_link": 1})
        a = self.srv.dados()["entregador"]
        self.assertEqual((a["tokA"]["fotos"]["0"], a["tokA"]["fotos_hod"]["ini"]), (foto(1), foto(8)))
        self.assertNotIn("tokB", a)


class TestAviso(Base):
    def setUp(self):
        super().setUp()
        self.antes = dict(backup._rodando)
        self.addCleanup(lambda: backup._rodando.update(self.antes))
        backup._rodando.update(ligado=True, ultimo_ok=0.0, desde=AGORA.timestamp(), falhou=False)

    def alarme(self, c):
        a = seguranca.Alarme(self.b, c, "dono@gmail.com")
        real = a.registrar
        a.registrar = lambda *x, **k: real(*x, **{**k, "em_segundo_plano": False})
        return a

    def test_falha_manda_email_uma_vez_e_aparece_em_acessos(self):
        class SoAlerta(CorreioFalso):       # o anexo não passa, o e-mail simples passa
            def enviar(self, para, assunto, texto, anexos=None, chave_unica=""):
                super().enviar(para, assunto, texto, anexos, chave_unica)
                return (False, "Resend recusou (HTTP 413)") if anexos else (True, "ok")
        c = SoAlerta()
        a = self.alarme(c)
        for h in (0, 1.1, 2.2):
            backup._uma_volta(self.b, c, "dono@gmail.com", "s", 3, a, AGORA + timedelta(hours=h))
        avisos = [e for e in c.envios if not e[3]]
        self.assertEqual(len(avisos), 1)
        self.assertIn("a cópia do banco falhou", avisos[0][1])
        self.assertIn("HTTP 413", avisos[0][2])
        self.assertNotIn("Se foi você", avisos[0][2])
        ev = [e for m in self.srv.dados()["seguranca"]["eventos"].values() for e in m.values()]
        self.assertEqual({(e["tipo"], e["o_que"]) for e in ev}, {("copia_falhou", "dados"), ("copia_falhou", "fotos do motorista")})
        self.assertEqual(backup.situacao(AGORA), "falhou")

    def test_banco_fora_do_ar_avisa_depois_de_30_horas(self):
        c = CorreioFalso()
        a = self.alarme(c)
        self.srv.falhar = lambda m, p: 503
        backup._uma_volta(self.b, c, "d@x.com", "s", 3, a, AGORA + timedelta(hours=5))
        self.assertEqual(c.envios, [])
        backup._uma_volta(self.b, c, "d@x.com", "s", 3, a, AGORA + timedelta(hours=31))
        backup._uma_volta(self.b, c, "d@x.com", "s", 3, a, AGORA + timedelta(hours=32))
        self.assertEqual(len(c.envios), 1)
        self.assertIn("sem cópia do banco há mais de um dia", c.envios[0][1])
        self.assertEqual(backup.situacao(AGORA + timedelta(hours=32)), "atrasada")

    def test_dia_bom_nao_avisa(self):
        c = CorreioFalso()
        backup._uma_volta(self.b, c, "d@x.com", "s", 3, self.alarme(c), AGORA)
        self.assertEqual([e[3][0][0] for e in c.envios], ["rotav3-backup-2026-12-25.rv3", "rotav3-fotos-2026-12-25-1.rv3"])
        self.assertEqual(backup.situacao(AGORA), "em dia")
        self.assertNotIn("eventos", self.srv.dados()["seguranca"])
        # a cópia de amanhã leva as marcas das fotos e o banco inteiro
        self.assertIn("backup_fotos", backup.copiar(self.b)["seguranca"])

    def test_banco_vazio_nao_passa_por_copia_boa(self):
        self.srv.semear({"acesso": {"ana": True}})
        c = CorreioFalso()
        est = backup.fazer_automatico(self.b, c, "d@x.com", "s", AGORA, self.alarme(c))
        self.assertFalse(est["ok"])
        self.assertEqual([e[3] for e in c.envios], [None])          # vai o aviso, não um arquivo vazio
        self.assertIn("sem nenhuma empresa", c.envios[0][2])

    def test_desligada_avisa_o_que_falta(self):
        c = CorreioFalso()
        a = self.alarme(c)
        backup.iniciar(entrada.Banco("https://x.firebaseio.com", ""), c, "dono@gmail.com", "", 3, alarme=mock.Mock(registrar=a.registrar))
        self.assertIn("desligada", c.envios[0][1])
        self.assertIn("FIREBASE_SECRET", c.envios[0][2])
        self.assertIn("BACKUP_SENHA", c.envios[0][2])
        self.assertEqual(backup.situacao(), "desligada")

    def test_status_mostra_sem_expor_dado(self):
        s = main.status()
        self.assertIn(s["copia_do_banco"], ("em dia", "falhou", "atrasada", "desligada", "aguardando a primeira"))

    def test_resend_409_e_email_que_ja_saiu(self):
        def c(nome):
            r = mock.Mock(status_code=409)
            r.json.return_value = {"name": nome, "message": "x"}
            return correio.Correio("re_x", sessao=mock.Mock(post=mock.Mock(return_value=r)))
        self.assertTrue(c("invalid_idempotent_request").enviar("d@x.com", "a", "b", chave_unica="k")[0])
        self.assertFalse(c("concurrent_idempotent_requests").enviar("d@x.com", "a", "b", chave_unica="k")[0])


class Arq:
    def __init__(self, b):
        self.file = io.BytesIO(b)


class TestRotas(Base):
    def setUp(self):
        super().setUp()
        antes = (main.BANCO, main.ALARME, main.BACKUP_SENHA)
        self.addCleanup(lambda: [setattr(main, n, v) for n, v in zip(("BANCO", "ALARME", "BACKUP_SENHA"), antes)])
        main.BANCO, main.ALARME, main.BACKUP_SENHA = self.b, mock.Mock(), "s"
        main.auth_firebase._uso.clear()
        self.req = type("R", (), {"headers": {"x-real-ip": "200.1.1.1"}, "client": None})()
        self.rv3 = backup.trancar(backup.para_json(backup.copiar(self.b)), "s")

    def rota(self, m, c):
        return main.app.rotas[(m, c)]

    def test_conferir_e_voltar(self):
        self.b.atualizar("", {"empresas/emp1/pedidos_rota": None})
        r = self.rota("POST", "/backup/conferir")(Arq(self.rv3), None, main.ADMIN_UID)
        self.assertEqual(r["empresas"][0]["hoje"]["pedidos"], 0)
        voltar = self.rota("POST", "/backup/voltar")
        for emp, conf in (("emp1", ""), (None, ""), ("emp1", "emp2")):
            with self.assertRaises(main.HTTPException) as e:
                voltar(self.req, Arq(self.rv3), emp, conf, None, main.ADMIN_UID)
            self.assertEqual(e.exception.status_code, 422)
        self.assertNotIn("pedidos_rota", self.srv.dados()["empresas"]["emp1"])        # sem confirmar, nada muda
        r = voltar(self.req, Arq(self.rv3), "emp1", "emp1", None, main.ADMIN_UID)
        self.assertTrue(r["conferido"])
        self.assertEqual(len(self.srv.dados()["empresas"]["emp1"]["pedidos_rota"]), 2)
        self.assertEqual(main.ALARME.registrar.call_args[0][0], "copia_voltada")

    def test_baixar_empresa_trancada(self):
        r = self.rota("GET", "/backup/empresa")("emp2", main.ADMIN_UID)
        self.assertEqual(set(restauro.abrir(r.body, ["s"])[1]["empresas"]), {"emp2"})
        self.assertIn("rotav3-antes-emp2-", r.headers["Content-Disposition"])
        for eid, st in (("../acesso", 422), ("nada", 404)):
            with self.assertRaises(main.HTTPException) as e:
                self.rota("GET", "/backup/empresa")(eid, main.ADMIN_UID)
            self.assertEqual(e.exception.status_code, st)

    def test_so_o_administrador(self):
        fonte = open(main.__file__, encoding="utf-8").read()
        for rota in re.findall(r'@app\.\w+\("(/backup[^"]*)"\)\ndef \w+\((.*?)\):\n', fonte, re.S):
            self.assertIn("Depends(exigir_admin)", rota[1], rota[0])
        self.assertEqual(len(re.findall(r'@app\.\w+\("/backup', fonte)), 5)

    def test_ensaio_sem_projeto_de_teste_explica(self):
        with self.assertRaises(main.HTTPException) as e:
            self.rota("POST", "/backup/ensaio")(main.ADMIN_UID)
        self.assertIn("ENSAIO_FIREBASE_URL", e.exception.detail)
        self.assertIn("ENSAIO_FIREBASE_SECRET", main._SEGREDOS)


class TestDependencias(unittest.TestCase):
    """Todo import do servidor precisa estar no requirements.txt: biblioteca que vem de carona em
    outra some sem aviso (foi o caso da cryptography, que tranca a cópia do banco)."""
    PACOTE = {"dotenv": "python-dotenv", "fastapi": "fastapi"}
    OPCIONAIS = {"pyodbc"}       # TOTVS: só na rede do cliente; totvs_sync.py trata a falta

    def test_imports_declarados(self):
        pasta = os.path.dirname(AQUI)
        req = {re.split(r"[\[<>=!~; ]", ln.strip())[0].lower() for ln in open(os.path.join(pasta, "requirements.txt"), encoding="utf-8")
               if ln.strip() and not ln.startswith("#")}
        nossos = {f[:-3] for f in os.listdir(pasta) if f.endswith(".py")}
        faltam = {}
        for f in sorted(nossos):
            for no in ast.walk(ast.parse(open(os.path.join(pasta, f + ".py"), encoding="utf-8").read())):
                mods = [a.name for a in no.names] if isinstance(no, ast.Import) else \
                    [no.module] if isinstance(no, ast.ImportFrom) and no.module and not no.level else []
                for m in {x.split(".")[0] for x in mods}:
                    if m in sys.stdlib_module_names or m in nossos or m in self.OPCIONAIS:
                        continue
                    if self.PACOTE.get(m, m).lower() not in req:
                        faltam.setdefault(m, f)
        self.assertEqual(faltam, {})


if __name__ == "__main__":
    unittest.main()
