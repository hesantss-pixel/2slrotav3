"""Encaixe de coleta em rota na rua: escolhe o veículo e a posição de menor desvio,
respeitando carga a bordo (kg e m³), horário da coleta e jornada."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import vrp_solver as vs   # noqa: E402
import encaixe            # noqa: E402

KM = 1 / 111.0   # ~1 km em graus de latitude


def reta(pts):
    d, t = vs._haversine_matrix(pts)
    return d, t, "Haversine:teste"


def ponto(km_norte, km_leste=0.0):
    return {"lat": -23.5 + km_norte * KM, "lng": -46.6 + km_leste * KM}


def veic(vid, onde, restantes, carga=0, cap=1000, cap_m3=0, carga_m3=0, inicio=8 * 60, saida=None, volta=False):
    return {"id": vid, **onde, "inicio_min": inicio, "saida_min": saida if saida is not None else inicio,
            "carga_kg": carga, "carga_m3": carga_m3, "cap_kg": cap, "cap_m3": cap_m3, "volta": volta,
            "restantes": restantes}


def parada(onde, tipo="entrega", peso=100, **kw):
    return {**onde, "tipo": tipo, "peso": peso, **kw}


class TestEncaixe(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(vs, "build_distance_matrix", side_effect=reta)
        p.start()
        self.addCleanup(p.stop)

    def test_escolhe_o_veiculo_mais_perto_e_a_posicao_certa(self):
        coleta = {**ponto(10), "peso": 50}
        perto = veic("perto", ponto(8), [parada(ponto(9)), parada(ponto(12))])
        longe = veic("longe", ponto(-20), [parada(ponto(-22))])
        r = encaixe.sugerir(coleta, [longe, perto])
        self.assertEqual(r["opcoes"][0]["id"], "perto")
        self.assertEqual(r["opcoes"][0]["depois_de"], 0)        # entre a parada 9 km e a de 12 km
        self.assertEqual(r["total_que_servem"], 2)
        self.assertEqual(r["fonte_distancia"], "Haversine:teste")

    def test_veiculo_cheio_fica_de_fora(self):
        coleta = {**ponto(10), "peso": 300}
        cheio = veic("cheio", ponto(10), [parada(ponto(11), tipo="coleta", peso=100)], carga=800, cap=1000)
        outro = veic("outro", ponto(30), [])
        r = encaixe.sugerir(coleta, [cheio, outro])
        self.assertEqual([o["id"] for o in r["opcoes"]], ["outro"])
        self.assertEqual(r["descartados"]["sem_espaco"], 1)

    def test_m3_tambem_conta(self):
        coleta = {**ponto(5), "peso": 10, "m3": 2.0}
        bau_cheio = veic("bau", ponto(5), [], carga=100, cap=3000, cap_m3=10, carga_m3=9.5)
        r = encaixe.sugerir(coleta, [bau_cheio])
        self.assertEqual(r["opcoes"], [])
        self.assertEqual(r["descartados"]["sem_espaco"], 1)

    def test_entrega_feita_abre_espaco_para_a_coleta(self):
        # sai cheio de entregas: a coleta só cabe depois da primeira entrega
        coleta = {**ponto(1), "peso": 200}
        v = veic("v", ponto(0), [parada(ponto(2), peso=300), parada(ponto(4), peso=700)], carga=1000, cap=1000)
        r = encaixe.sugerir(coleta, [v])
        op = r["opcoes"][0]
        self.assertGreaterEqual(op["depois_de"], 0)
        self.assertTrue(op["antes_de_entregas"] or op["depois_de"] == 1)
        self.assertLessEqual(op["sobra_kg"], 100)

    def test_horario_da_coleta(self):
        # a coleta fecha às 8h10 e o veículo está a 40 km (1 h a 40 km/h)
        coleta = {**ponto(40), "peso": 10, "janela_ini": 8 * 60, "janela_fim": 8 * 60 + 10}
        v = veic("v", ponto(0), [], inicio=8 * 60)
        r = encaixe.sugerir(coleta, [v])
        self.assertEqual(r["opcoes"], [])
        self.assertEqual(r["descartados"]["fora_do_horario"], 1)

    def test_jornada_de_10h(self):
        coleta = {**ponto(20), "peso": 10}
        cansado = veic("cansado", ponto(0), [], inicio=17 * 60 + 50, saida=8 * 60)   # saiu às 8h
        r = encaixe.sugerir(coleta, [cansado])
        self.assertEqual(r["opcoes"], [])
        self.assertEqual(r["descartados"]["jornada"], 1)
        r = encaixe.sugerir(coleta, [cansado], jornada_s=12 * 3600)
        self.assertEqual(len(r["opcoes"]), 1)

    def test_prefere_nao_atrasar_parada_com_horario(self):
        # o veículo A está mais perto, mas encaixar a coleta atrasa a parada marcada dele
        coleta = {**ponto(10, 10), "peso": 10}
        marcada = parada(ponto(2), janela_ini=8 * 60, janela_fim=8 * 60 + 10)
        a = veic("A", ponto(0), [marcada], inicio=8 * 60)
        b = veic("B", ponto(14, 10), [], inicio=8 * 60)
        r = encaixe.sugerir(coleta, [a, b])
        self.assertEqual(r["opcoes"][0]["id"], "B")
        self.assertEqual(r["opcoes"][0]["atrasa"], [])

    def test_desvio_e_termino(self):
        coleta = {**ponto(5), "peso": 10}
        v = veic("v", ponto(0), [parada(ponto(10))], inicio=9 * 60)
        op = encaixe.sugerir(coleta, [v])["opcoes"][0]
        self.assertEqual(op["depois_de"], -1)                 # passa na coleta a caminho da entrega
        self.assertEqual(op["desvio_min"], 15)               # só os 15 min da parada (está no caminho)
        self.assertLess(op["chegada_coleta_min"], op["termino_min"])
        self.assertEqual(op["termino_min"] - op["termino_antes_min"], 15)

    def test_limite_de_veiculos(self):
        coleta = {**ponto(1), "peso": 1}
        with self.assertRaises(ValueError):
            encaixe.sugerir(coleta, [veic(str(i), ponto(0), []) for i in range(encaixe.MAX_VEICULOS + 1)])


if __name__ == "__main__":
    unittest.main()


class TestRotaSugerirColeta(unittest.TestCase):
    """O endpoint confere lat/lng e devolve as opções do módulo."""
    def test_endpoint(self):
        try:
            from fastapi.testclient import TestClient
            import main
        except Exception as e:   # pragma: no cover - ambiente sem httpx
            self.skipTest(f"sem cliente de teste: {e}")
        main.app.dependency_overrides[main.exigir_login_ou_demo] = lambda: ("u1", "empresa")
        self.addCleanup(main.app.dependency_overrides.clear)
        c = TestClient(main.app)
        with mock.patch.object(vs, "build_distance_matrix", side_effect=reta):
            r = c.post("/sugerir-coleta", json={"coleta": {**ponto(1), "peso": 10},
                                                 "veiculos": [veic("v", ponto(0), [])]})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["opcoes"][0]["id"], "v")
            r = c.post("/sugerir-coleta", json={"coleta": {"peso": 10}, "veiculos": []})
            self.assertEqual(r.status_code, 422)
            r = c.post("/sugerir-coleta", json={"coleta": {**ponto(1)}, "veiculos": [{"id": "x", "lat": 999, "lng": 0}]})
            self.assertEqual(r.status_code, 422)
