"""Rotas da entrada automática (main.py), chamadas direto, sem servidor.
O FastAPI não instala no ambiente de testes: um substituto mínimo faz o papel dele
(decoradores, Depends, HTTPException). A lógica das rotas é a de verdade."""
import asyncio
import io
import os
import sys
import types
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)


def _instalar_substitutos():
    if "fastapi" in sys.modules and getattr(sys.modules["fastapi"], "_substituto", False):
        return
    fa = types.ModuleType("fastapi")
    fa._substituto = True

    class HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    class FastAPI:
        def __init__(self, *a, **k):
            self.rotas = {}

        def add_middleware(self, *a, **k):
            pass

        def middleware(self, _tipo):
            def deco(f):
                self.mws = getattr(self, "mws", []) + [f]
                return f
            return deco

        def on_event(self, _ev):
            return lambda f: f

        def _reg(self, metodo, caminho):
            def deco(f):
                self.rotas[(metodo, caminho)] = f
                return f
            return deco

        def get(self, caminho, **k):
            return self._reg("GET", caminho)

        def post(self, caminho, **k):
            return self._reg("POST", caminho)

    fa.FastAPI, fa.HTTPException = FastAPI, HTTPException
    fa.Depends = lambda f=None: ("Depends", f)
    fa.Header = lambda *a, **k: None
    fa.File = fa.Form = lambda *a, **k: None
    fa.Request = object
    fa.UploadFile = object
    cors = types.ModuleType("fastapi.middleware.cors")
    cors.CORSMiddleware = object
    respostas = types.ModuleType("fastapi.responses")

    class JSONResponse:
        def __init__(self, content, status_code=200):
            self.content, self.status_code, self.headers = content, status_code, {}
    respostas.JSONResponse = JSONResponse

    class Response:
        def __init__(self, content=b"", media_type=None, headers=None, status_code=200):
            self.body, self.media_type, self.status_code = content, media_type, status_code
            self.headers = dict(headers or {})
    respostas.Response = Response
    sys.modules.update({"fastapi": fa, "fastapi.middleware": types.ModuleType("fastapi.middleware"),
                        "fastapi.middleware.cors": cors, "fastapi.responses": respostas})
    ga = types.ModuleType("groq_agent")
    ga.GroqChat = object
    ga.consulta_unica = ga.analisar_rotas_geradas = lambda *a, **k: ""
    ga.conferir_assistente = lambda: "ok"
    sys.modules["groq_agent"] = ga
    import fake_ortools
    fake_ortools.instalar()


_instalar_substitutos()
import main  # noqa: E402
import entrada  # noqa: E402
from test_entrada import FakeBanco, nfe, CH1  # noqa: E402

HTTPException = sys.modules["fastapi"].HTTPException


class FakeRequest:
    def __init__(self, corpo=b"", tipo="application/xml"):
        self.corpo = corpo
        self.headers = {"content-type": tipo, "content-length": str(len(corpo))}

    async def body(self):
        return self.corpo


class TesteRotasEntrada(unittest.TestCase):
    def setUp(self):
        self.b = FakeBanco({"membros": {"u1": "e1"}, "empresas": {"e1": {"pedidos_rota": {}}}})
        main.BANCO = self.b
        main.auth_firebase.AUTH_REQUIRED = False      # exigir_login devolve "teste-local"
        main.entrada_email.estado["ligado"] = True
        main.EMAIL_USUARIO = "pedidos.rotav3@gmail.com"
        entrada._uso.clear()
        self.chave = entrada.gerar_chave(self.b, "e1")

    def tearDown(self):
        main.auth_firebase.AUTH_REQUIRED = True
        main.entrada_email.estado["ligado"] = False

    def test_chave_api(self):
        self.assertEqual(main.exigir_chave_api("Bearer " + self.chave), "e1")
        for ruim in [None, "", "Bearer ", "Bearer rv3_errada_" + "x" * 30, self.chave]:
            with self.assertRaises(HTTPException) as c:
                main.exigir_chave_api(ruim)
            self.assertEqual(c.exception.status_code, 401)
        main.BANCO = FakeBanco()
        main.BANCO.segredo = ""
        with self.assertRaises(HTTPException) as c:
            main.exigir_chave_api("Bearer " + self.chave)
        self.assertEqual(c.exception.status_code, 503)

    def test_limite_por_hora(self):
        entrada._uso["e1"] = [__import__("time").time()] * 600
        with self.assertRaises(HTTPException) as c:
            main.exigir_chave_api("Bearer " + self.chave)
        self.assertEqual(c.exception.status_code, 429)

    def test_xml_no_corpo(self):
        r = asyncio.run(main.entrada_xml(FakeRequest(nfe().encode()), "entrega", "e1"))
        self.assertEqual((r["novos"], r["origem"]), (1, "api"))
        self.assertIn(CH1, self.b.d["empresas"]["e1"]["pedidos_rota"])
        r = asyncio.run(main.entrada_xml(FakeRequest(nfe().encode()), "coleta", "e1"))
        self.assertIn("C_" + CH1, self.b.d["empresas"]["e1"]["pedidos_rota"])
        with self.assertRaises(HTTPException) as c:
            asyncio.run(main.entrada_xml(FakeRequest(b"<a/>"), "entrega", "e1"))
        self.assertEqual(c.exception.status_code, 422)
        self.assertIn("não é o XML", c.exception.detail)
        with self.assertRaises(HTTPException) as c:
            asyncio.run(main.entrada_xml(FakeRequest(b""), "entrega", "e1"))
        self.assertEqual(c.exception.status_code, 400)
        with self.assertRaises(HTTPException) as c:
            asyncio.run(main.entrada_xml(FakeRequest(nfe().encode()), "outro", "e1"))
        self.assertEqual(c.exception.status_code, 422)

    def test_json(self):
        body = main.EntradaPedidos(pedidos=[{"nf": "10", "cidade": "Guarulhos", "peso": 5},
                                            {"nf": "", "cidade": "x", "peso": 1}])
        r = main.entrada_pedidos(body, "e1")
        self.assertEqual(r["novos"], 1)
        self.assertTrue(r["erros"][0].startswith("pedido 2:"))
        with self.assertRaises(HTTPException) as c:
            main.entrada_pedidos(main.EntradaPedidos(pedidos=[{"nf": ""}]), "e1")
        self.assertEqual(c.exception.status_code, 422)

    def test_tela_gera_e_consulta(self):
        self.b.d["membros"]["teste-local"] = "e1"            # login desligado no teste: uid "teste-local"
        eid = main.exigir_empresa("Bearer qualquer")
        self.assertEqual(eid, "e1")
        nova = main.integracao_gerar(main.GerarRequest(qual="chave"), eid)["chave"]
        self.assertIsNone(entrada.eid_da_chave(self.b, self.chave))   # a antiga parou de valer
        end = main.integracao_gerar(main.GerarRequest(qual="email"), eid)["enderecos"]
        self.assertTrue(end["entregas"].startswith("pedidos.rotav3+") and end["coletas"].endswith("-coleta@gmail.com"))
        main.entrada_pedidos(main.EntradaPedidos(pedidos=[{"nf": "11", "cidade": "Guarulhos", "peso": 5}]), "e1")
        info = main.integracao(eid)
        self.assertEqual(info["chave"]["inicio"], nova[:10])
        self.assertNotIn(nova, str(info))
        self.assertEqual(info["email"]["enderecos"], end)
        self.assertEqual(info["recebimentos"][0]["nfs_novas"], ["11"])
        with self.assertRaises(HTTPException) as c:
            main.integracao_gerar(main.GerarRequest(qual="outra"), eid)
        self.assertEqual(c.exception.status_code, 422)

    def test_usuario_sem_empresa(self):
        with self.assertRaises(HTTPException) as c:
            main.exigir_empresa("Bearer qualquer")
        self.assertEqual(c.exception.status_code, 403)

    def test_email_desligado_no_servidor(self):
        self.b.d["membros"]["teste-local"] = "e1"
        main.entrada_email.estado["ligado"] = False
        with self.assertRaises(HTTPException) as c:
            main.integracao_gerar(main.GerarRequest(qual="email"), "e1")
        self.assertEqual(c.exception.status_code, 503)
        self.assertEqual(main.integracao("e1")["email"]["enderecos"], {})

    def test_status_mostra_o_que_esta_ligado(self):
        st = main.status()
        # a versão vem de um lugar só (main.VERSAO) e o /status diz qual código está no ar
        self.assertEqual(st["versao"], main.VERSAO)
        self.assertRegex(st["versao"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(st["codigo"], "local")   # fora do Railway não existe commit publicado
        self.assertEqual(st["entrada_automatica"], {"api": True, "email": True})
        self.assertRegex(st["python"], r"^3\.\d+$")   # só major.minor
        self.assertEqual(st["componentes"], {"motor_de_rotas": "ok", "assistente": "ok", "leitura_de_nf": "ok"})
        # geocodificação do Google: diz se a chave existe, nunca a chave
        with mock.patch.dict(os.environ, {"GOOGLE_GEOCODING_KEY": "segredo-de-teste"}):
            st = main.status()
            self.assertEqual(st["geocodificacao_google"], "ligada")
            self.assertNotIn("segredo-de-teste", str(st))
        with mock.patch.dict(os.environ, {"GOOGLE_GEOCODING_KEY": ""}):
            self.assertEqual(main.status()["geocodificacao_google"], "sem chave")

    def test_geocode_google_fora_responde_503(self):
        # recusa ou limite do Google não pode virar "não achou" (a tela marcaria o pedido como
        # revisado e não tentaria de novo)
        with mock.patch.dict(os.environ, {"GOOGLE_GEOCODING_KEY": "segredo-de-teste"}), \
             mock.patch.object(main.geocode_google, "geocodificar", side_effect=main.geocode_google.GoogleIndisponivel("REQUEST_DENIED")):
            with self.assertRaises(HTTPException) as c:
                main.geocode(main.GeocodeRequest(rua="Rua A", numero="1", cidade="Guarulhos", uf="SP"), ("u1", "cliente"))
        self.assertEqual(c.exception.status_code, 503)
        self.assertNotIn("segredo", str(c.exception.detail))
        with mock.patch.dict(os.environ, {"GOOGLE_GEOCODING_KEY": "segredo-de-teste"}), \
             mock.patch.object(main.geocode_google, "geocodificar", return_value=None):
            self.assertEqual(main.geocode(main.GeocodeRequest(rua="Rua A", numero="1", cidade="Guarulhos", uf="SP"), ("u1", "cliente")),
                             {"configurado": True, "resultado": None})

    def test_health_responde_sem_tocar_em_nada(self):
        # o Railway chama /health antes de trocar de deploy: não pode depender de banco
        # nem de serviço externo, e não devolve nada da operação
        main._componentes = None
        with mock.patch.object(main.req_lib, "get") as g, mock.patch.object(main.req_lib, "post") as p:
            self.assertEqual(main.health(), {"ok": True})
        g.assert_not_called()
        p.assert_not_called()

    def test_segredo_do_banco_nao_vaza_em_erro_nem_em_log(self):
        segredo = "SEGREDOdoBANCO123456"
        url = f"https://x.firebaseio.com/empresas/e/pedidos.json?auth={segredo}"
        erro = main.req_lib.ConnectionError(f"Max retries exceeded with url: {url}")
        with mock.patch.dict(os.environ, {"FIREBASE_SECRET": segredo}):
            self.assertNotIn(segredo, main.sem_segredo(f"falhou: {erro}"))
            # resposta da API
            with mock.patch.object(main, "_carregar_pedidos_firebase", side_effect=erro):
                with self.assertRaises(HTTPException) as c:
                    main.listar_pedidos(uid="admin")
            self.assertNotIn(segredo, str(c.exception.detail))
            # log, inclusive o traceback
            import logging
            saida = io.StringIO()
            h = logging.StreamHandler(saida)
            h.addFilter(main._FiltroSegredo())
            lg = logging.getLogger("teste_segredo")
            lg.addHandler(h)
            try:
                try:
                    raise erro
                except Exception as e:
                    lg.exception("Erro no /pedidos: %s", e)
            finally:
                lg.removeHandler(h)
            texto = saida.getvalue()
            self.assertIn("Max retries", texto)
            self.assertIn("Traceback", texto)
            self.assertNotIn(segredo, texto)

    def test_health_recusa_deploy_com_motor_quebrado(self):
        # biblioteca atualizada que quebra o OR-Tools: o Railway precisa ver 503 e manter o
        # deploy anterior, em vez de o erro aparecer só quando alguém pedir uma rota
        main._componentes = None
        try:
            with mock.patch.object(main, "conferir_motor", return_value=False):
                with self.assertRaises(main.HTTPException) as c:
                    main.health()
            self.assertEqual(c.exception.status_code, 503)
            self.assertEqual(c.exception.detail, {"falhou": ["motor_de_rotas"]})
        finally:
            main._componentes = None

    def test_assistente_sem_chave_nao_bloqueia_deploy(self):
        main._componentes = None
        try:
            with mock.patch.object(main, "conferir_assistente", return_value="sem chave"):
                self.assertEqual(main.health(), {"ok": True})
        finally:
            main._componentes = None


if __name__ == "__main__":
    unittest.main()


class TesteTracadoNaApi(unittest.TestCase):
    """O /avaliar e o /tracado devolvem a linha pelas ruas; o /solve, uma por rota."""

    QUEM = ("u1", "completo")

    def test_avaliar_pede_o_tracado_do_cd_ate_a_ultima_parada(self):
        medida = {"km": 10.0, "mins": 30, "chegada_min": [None], "fonte_distancia": "OSRM", "passa_da_jornada": False}
        for volta, fim in ((False, []), (True, [(-23.4, -46.3)])):
            with mock.patch.object(main, "avaliar_sequencia", return_value=dict(medida)) as av, \
                    mock.patch.object(main, "tracado_rota", return_value="abc") as t:
                r = main.avaliar(main.AvaliarRequest(pedidos=[{"lat": -23.5, "lng": -46.5}], volta=volta,
                                                     deposito={"lat": -23.4, "lng": -46.3, "nome": "CD"}), self.QUEM)
            self.assertEqual(r["tracado"], "abc")
            self.assertEqual(av.call_args.args[3], volta)
            pts = t.call_args.args[0]
            self.assertEqual([(p["lat"], p["lng"]) for p in pts], [(-23.4, -46.3), (-23.5, -46.5)] + fim, volta)

    def test_avaliar_sem_osrm_nao_espera_o_tracado(self):
        medida = {"km": 10.0, "mins": 30, "chegada_min": [None], "fonte_distancia": "Haversine:indisponivel",
                  "passa_da_jornada": False}
        with mock.patch.object(main, "avaliar_sequencia", return_value=dict(medida)), \
                mock.patch.object(main, "tracado_rota") as t:
            r = main.avaliar(main.AvaliarRequest(pedidos=[{"lat": -23.5, "lng": -46.5}]), self.QUEM)
        self.assertIsNone(r["tracado"])
        t.assert_not_called()

    def test_tracado_valida_os_pontos(self):
        for pontos in ([{"lat": -23.4, "lng": -46.3}],
                       [{"lat": -23.4, "lng": -46.3}, {"lat": 123, "lng": -46.3}],
                       [{"lat": -23.4}, {"lat": -23.5, "lng": -46.5}],
                       [{"lat": -23.4, "lng": -46.3}] * (main.MAX_PARADAS_AVALIAR + 3)):
            with self.assertRaises(HTTPException) as c:
                main.tracado(main.TracadoRequest(pontos=pontos), self.QUEM)
            self.assertEqual(c.exception.status_code, 422)
        with mock.patch.object(main, "tracado_rota", return_value=None):
            r = main.tracado(main.TracadoRequest(pontos=[{"lat": -23.4, "lng": -46.3}, {"lat": -23.5, "lng": -46.5}]),
                             self.QUEM)
        self.assertEqual(r, {"tracado": None})

    def test_solve_devolve_tracado_por_rota_so_com_osrm(self):
        rota = {"veiculo": "Fiorino", "veiculo_id": "v1", "pedidos": [{"nf": "1"}], "km": 5, "mins": 20,
                "sequencia_coords": [{"lat": -23.4, "lng": -46.3}, {"lat": -23.5, "lng": -46.5},
                                     {"lat": -23.4, "lng": -46.3}]}
        corpo = main.SolveRequest(veiculos=[{"id": "v1", "nome": "Fiorino", "capKg": 600, "maxPed": 10}],
                                  pedidos=[{"nf": "1", "lat": -23.5, "lng": -46.5, "peso": 10}])
        for fonte, esperado, chamadas in (("OSRM", "linha", 1), ("Haversine:indisponivel", None, 0)):
            res = {"routes": [dict(rota)], "nao_alocados": [], "fonte_distancia": fonte, "solver_status": "ok"}
            with mock.patch.object(main, "solve_vrp", return_value=res), \
                    mock.patch.object(main, "tracado_rota", return_value="linha") as t:
                r = main.solve(corpo, self.QUEM)
            self.assertEqual(r["routes"][0]["tracado"], esperado, fonte)
            self.assertEqual(t.call_count, chamadas, fonte)


class TesteKmRastroNaApi(unittest.TestCase):
    QUEM = ("u1", "completo")

    def test_poucos_pontos_e_erro_de_dados(self):
        with self.assertRaises(HTTPException) as c:
            main.km_rastro_rota(main.KmRastroRequest(pontos=[{"lat": 1, "lng": 1, "t": 1}]), self.QUEM)
        self.assertEqual(c.exception.status_code, 422)
        with mock.patch.object(main.km_rastro, "calcular", side_effect=ValueError("No máximo 6000 pontos por rota.")):
            with self.assertRaises(HTTPException) as c:
                main.km_rastro_rota(main.KmRastroRequest(pontos=[{}, {}]), self.QUEM)
        self.assertEqual(c.exception.status_code, 422)

    def test_resultado_e_falha_sem_texto_interno(self):
        r = {"km_total": 3.0, "km_medido": 3.0, "km_estimado": 0, "cobertura": 1.0}
        with mock.patch.object(main.km_rastro, "calcular", return_value=r):
            self.assertEqual(main.km_rastro_rota(main.KmRastroRequest(pontos=[{}, {}]), self.QUEM), r)
        with mock.patch.object(main.km_rastro, "calcular", side_effect=RuntimeError("segredo interno")):
            with self.assertRaises(HTTPException) as c:
                main.km_rastro_rota(main.KmRastroRequest(pontos=[{}, {}]), self.QUEM)
        self.assertEqual(c.exception.status_code, 500)
        self.assertNotIn("segredo", c.exception.detail)
