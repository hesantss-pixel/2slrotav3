"""
vrp_solver.py — Motor de roteirização (OR-Tools VRP) do ROTAV3
------------------------------------------------
Resolve Vehicle Routing Problem com:
  - Capacidade por peso (kg) e, quando o veículo tem baú medido, por volume (m³)
  - Limite de paradas por veículo
  - Limite de 8 horas por viagem (estrada + 15 min por parada + espera)
  - Janela de horário por pedido (agendados): chegar entre janela_ini e janela_fim
  - Penalidade por pedido não atendido (solução parcial)
  - Suporte a múltiplos veículos
  - Coletas e entregas na mesma viagem (entregas primeiro, coletas depois)

Dependências:
    pip install ortools requests

Referência: Google OR-Tools VRP Docs
https://developers.google.com/optimization/routing/vrp
"""

import math
import os
import threading
import time
import requests
import logging
from typing import TypedDict, Optional

logger = logging.getLogger(__name__)

# ── Tipos ──────────────────────────────────────────────────────────────────────

class Pedido(TypedDict, total=False):
    id: str            # chave do pedido no banco (pode ser diferente do número da NF)
    nf: str
    tipo: str          # "entrega" (padrão) ou "coleta"
    dest: str
    cidade: str
    peso: float        # kg
    m3: float          # volume em m³ (opcional; sem ele o pedido não ocupa volume)
    itens: int
    urgente: bool
    agendado: bool
    dataAgendada: str  # "YYYY-MM-DD" ou ""
    lat: float
    lng: float

class Veiculo(TypedDict, total=False):
    id: str
    nome: str
    capKg: float
    capM3: float       # volume útil do baú em m³ (opcional; sem ele o volume não limita)
    maxPed: int
    custoFixo: int     # custo de usar o veículo (em segundos de rota); com a frota do dia, o motor
                       # usa o mínimo de veículos e, entre os que levam, o menor. 0 = sem custo fixo
    compCm: float      # comprimento do baú por dentro (cm); peça maior só vai em veículo que comporte.
                       # Sem valor (ou carroceria aberta) = não limita

class RotaResultado(TypedDict):
    veiculo: str
    pedidos: list[Pedido]
    km: float
    mins: int
    peso_total: float
    itens_total: int
    entregas: int
    coletas: int
    carga_maxima_kg: int
    sequencia_coords: list[dict]  # [{lat, lng}] para desenhar no mapa

# ── Constantes ─────────────────────────────────────────────────────────────────

# Servidor de rotas. O padrão é o servidor público de demonstração do OSRM, que é de uso
# não comercial, aceita no máximo 1 consulta por segundo e não tem garantia de ficar no
# ar. Com servidor próprio, troca-se OSRM_URL (o endereço completo do serviço /table) e
# OSRM_LIMIT no Railway, sem mexer no código.
OSRM_URL   = (os.getenv("OSRM_URL", "").strip() or "https://router.project-osrm.org/table/v1/driving").rstrip("/")


def _num_env(nome: str, padrao: float) -> float:
    try:
        v = float(os.getenv(nome, "").strip() or padrao)
        return v if v > 0 else padrao
    except ValueError:
        return padrao


OSRM_TIMEOUT = _num_env("OSRM_TIMEOUT", 10)
# Traçado pelas ruas (serviço /route do mesmo servidor). Rotas com mais paradas que
# OSRM_ROUTE_MAX vão em partes e as partes são emendadas.
OSRM_ROUTE_URL = (os.getenv("OSRM_ROUTE_URL", "").strip()
                  or OSRM_URL.replace("/table/", "/route/")).rstrip("/")
OSRM_ROUTE_MAX = max(2, int(_num_env("OSRM_ROUTE_MAX", 50)))
# O servidor público pede no máximo 1 consulta por segundo e um User-Agent que diga quem
# consulta (https://routing.openstreetmap.de/about.html). A espera só vale para ele.
OSRM_PUBLICO = "router.project-osrm.org"
try:
    OSRM_INTERVALO = max(0.0, float(os.getenv("OSRM_INTERVALO", "").strip() or 1.0))
except ValueError:
    OSRM_INTERVALO = 1.0
OSRM_HEADERS = {"User-Agent": "ROTAV3/3.9 (roteirizacao de entregas; https://www.rotav3.com.br)"}
_vez_lock = threading.Lock()
_ultima_consulta = 0.0


def _esperar_vez(url: str) -> None:
    """No servidor público, garante 1 consulta por segundo somando todos os usuários."""
    global _ultima_consulta
    if OSRM_PUBLICO not in url or OSRM_INTERVALO <= 0:
        return
    with _vez_lock:
        espera = _ultima_consulta + OSRM_INTERVALO - time.monotonic()
        if espera > 0:
            time.sleep(espera)
        _ultima_consulta = time.monotonic()
# Centro de distribuição padrão; a tela manda o da conta em "deposito".
DEPOT      = {"lat": -23.424492, "lng": -46.387695, "nome": "Centro de distribuição"}
OSRM_LIMIT = max(2, int(_num_env("OSRM_LIMIT", 100)))   # máximo de pontos por chamada (o público aceita 100)
# O servidor público recusa matriz com mais de OSRM_LIMIT² células (100 × 100 =
# 10.000). Acima de OSRM_LIMIT pontos a matriz é pedida em blocos, com os
# parâmetros sources/destinations do /table, e emendada aqui. Cada bloco é uma
# consulta, e no servidor público elas saem de uma em uma por segundo — por isso
# o teto: acima dele a rota demoraria demais e o km sai em linha reta, avisado.
OSRM_MAX_BLOCOS = max(1, int(_num_env("OSRM_MAX_BLOCOS", 20)))

# Velocidade média estimada para fallback Haversine: 40 km/h
SPEED_KMH = 40

# Tempo de serviço por parada: 15 min (900 s)
SERVICE_TIME_S = 900

# Jornada da viagem: SEM LIMITE desde 02/12/2026 (pedido do Henrique). A viagem fecha pela
# capacidade (kg e m³) e pelo limite de paradas, se houver. O motor ainda precisa de um
# horizonte para a dimensão de tempo: uma semana, que nenhuma rota do dia alcança.
# As funções aceitam jornada_s para quem quiser um limite (os testes usam 8 h).
JORNADA_S = 8 * 3600
SEM_JORNADA_S = 7 * 24 * 3600
# Espera máxima numa parada (para cumprir janela)
ESPERA_MAX_S = 3 * 3600

# Penalidade por pedido não atendido — valor alto para forçar atendimento
# quando há capacidade; OR-Tools vai dropar só se realmente impossível.
# Mínimo; no modelo vale também 100 vezes o trecho mais caro da matriz.
PENALTY = 100_000

# Custo de cada trecho para o motor escolher a ordem: o TEMPO (s) manda, e cada
# metro soma CUSTO_METRO_S segundos, para não trocar 1 minuto por um desvio grande
# (com 0,02: 5 km a mais custam 100 s). Antes o custo era só a distância.
try:
    CUSTO_METRO_S = max(0.0, float(os.getenv("CUSTO_METRO_S", "").strip() or 0.02))
except ValueError:
    CUSTO_METRO_S = 0.02

# Fator de tempo: o OSRM calcula tempos de via livre, sem trânsito. A empresa
# calibra com as próprias rotas (tempo real ÷ planejado) e o motor multiplica os
# tempos do OSRM por esse fator. Limites para um valor errado não estragar a rota.
FATOR_TEMPO_MIN, FATOR_TEMPO_MAX = 0.5, 3.0


def _fator_valido(f) -> float:
    try:
        f = float(f)
    except (TypeError, ValueError):
        return 1.0
    if f != f:   # NaN
        return 1.0
    return min(FATOR_TEMPO_MAX, max(FATOR_TEMPO_MIN, f))


def _aplicar_fator(dur_mx: list[list[int]], fonte: str, fator: float) -> list[list[int]]:
    """Multiplica os tempos do OSRM pelo fator da empresa. Na linha reta (40 km/h)
    o fator não entra: é outra estimativa, já pessimista."""
    if fonte != "OSRM" or fator == 1.0:
        return dur_mx
    return [[int(round(d * fator)) for d in linha] for linha in dur_mx]

# ── Distâncias ─────────────────────────────────────────────────────────────────

_motor_ok: bool | None = None


def conferir_motor() -> bool:
    """Resolve um problema mínimo (3 pontos, sem rede) com as mesmas chamadas do motor.

    Serve para o /health: se uma atualização de biblioteca quebrar o OR-Tools ou o
    protobuf, o Railway recusa o deploy novo e mantém o anterior no ar, em vez de o
    erro aparecer só quando alguém pedir uma rota. O resultado fica guardado."""
    global _motor_ok
    if _motor_ok is not None:
        return _motor_ok
    try:
        from ortools.constraint_solver import routing_enums_pb2
        from ortools.constraint_solver import pywrapcp
        mx = [[0, 5, 9], [5, 0, 4], [9, 4, 0]]
        manager = pywrapcp.RoutingIndexManager(3, 2, 0)
        routing = pywrapcp.RoutingModel(manager)
        cb = routing.RegisterTransitCallback(
            lambda a, b: mx[manager.IndexToNode(a)][manager.IndexToNode(b)])
        routing.SetArcCostEvaluatorOfAllVehicles(cb)
        routing.AddDimension(cb, 0, 100, True, "Teste")
        # frota do dia: o veículo 1 custa caro e o nó 2 só pode ir no veículo 0
        routing.SetFixedCostOfVehicle(1, 0)
        routing.SetFixedCostOfVehicle(1000, 1)
        routing.SetAllowedVehiclesForIndex([0], manager.NodeToIndex(2))
        params = pywrapcp.DefaultRoutingSearchParameters()
        params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        params.local_search_metaheuristic = (
            routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH)
        params.time_limit.seconds = 1
        params.log_search = False
        sol = routing.SolveWithParameters(params)
        visitados, idx = 0, routing.Start(0)
        while sol and not routing.IsEnd(idx) and visitados < 10:
            visitados += 1
            idx = sol.Value(routing.NextVar(idx))
        _motor_ok = bool(sol) and visitados == 3
        if not _motor_ok:
            logger.error("Motor de rotas: o teste de 3 pontos não montou a rota (%s paradas)", visitados)
    except Exception:
        logger.exception("Motor de rotas não carregou")
        _motor_ok = False
    return _motor_ok


def _haversine_m(a: dict, b: dict) -> float:
    """Distância em metros entre dois pontos lat/lng."""
    R = 6_371_000
    lat1, lat2 = math.radians(a["lat"]), math.radians(b["lat"])
    dlat = lat2 - lat1
    dlng = math.radians(b["lng"] - a["lng"])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _haversine_matrix(points: list[dict]) -> tuple[list[list[int]], list[list[int]]]:
    """Matriz de distância/duração por Haversine (fallback sem internet)."""
    n = len(points)
    dist = [[0] * n for _ in range(n)]
    dur  = [[0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                d = _haversine_m(points[i], points[j])
                dist[i][j] = int(d)
                dur[i][j]  = int(d / (SPEED_KMH * 1000 / 3600))
    return dist, dur


def build_distance_matrix(points: list[dict]) -> tuple[list[list[int]], list[list[int]], str]:
    """
    Constrói matriz de distâncias reais via OSRM.
    Fallback automático para Haversine se OSRM indisponível.
    Retorna (dist_matrix, duration_matrix, fonte).
    """
    n = len(points)
    if n <= OSRM_LIMIT:
        try:
            dist, dur = _osrm_table(points)
            return dist, dur, "OSRM"
        except Exception as exc:
            logger.warning("OSRM indisponível (%s) — usando Haversine", exc)
            d, t = _haversine_matrix(points)
            return d, t, "Haversine:indisponivel"

    # Mais pontos do que cabem numa consulta: tenta em blocos.
    plano = _plano_de_blocos(n)
    if plano is None:
        logger.warning("%d pontos: mais blocos do que o teto (%d) — usando Haversine",
                       n, OSRM_MAX_BLOCOS)
        d, t = _haversine_matrix(points)
        return d, t, "Haversine:limite"
    try:
        dist, dur = _matriz_em_blocos(points, plano)
        return dist, dur, "OSRM"
    except Exception as exc:
        logger.warning("Matriz em blocos falhou (%s) — usando Haversine", exc)
        d, t = _haversine_matrix(points)
        return d, t, "Haversine:indisponivel"


def _osrm_table(points: list[dict], origens: list[int] | None = None,
                destinos: list[int] | None = None) -> tuple[list[list[int]], list[list[int]]]:
    """Uma consulta ao /table. Sem origens/destinos, devolve a matriz inteira.
    Com eles, devolve só o retângulo pedido (os índices são da lista `points`)."""
    coords = ";".join(f"{p['lng']:.5f},{p['lat']:.5f}" for p in points)
    params = {"annotations": "distance,duration"}
    if origens is not None:
        params["sources"] = ";".join(str(i) for i in origens)
    if destinos is not None:
        params["destinations"] = ";".join(str(i) for i in destinos)
    _esperar_vez(OSRM_URL)
    resp = requests.get(f"{OSRM_URL}/{coords}", params=params,
                        headers=OSRM_HEADERS, timeout=OSRM_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "Ok":
        raise ValueError(f"OSRM code: {data.get('code')}")
    dist = [[int(v or 0) for v in linha] for linha in data["distances"]]
    dur  = [[int(v or 0) for v in linha] for linha in data["durations"]]
    return dist, dur


def _plano_de_blocos(n: int) -> int | None:
    """Quantas origens por consulta, mandando todos os pontos como destino.
    None quando daria mais consultas que o teto."""
    celulas = OSRM_LIMIT * OSRM_LIMIT
    por_vez = max(1, celulas // n)
    blocos = math.ceil(n / por_vez)
    return por_vez if blocos <= OSRM_MAX_BLOCOS else None


def _matriz_em_blocos(points: list[dict], por_vez: int) -> tuple[list[list[int]], list[list[int]]]:
    """Monta a matriz inteira com várias consultas, cada uma pedindo algumas
    linhas (origens) contra todos os pontos (destinos)."""
    n = len(points)
    dist = [[0] * n for _ in range(n)]
    dur  = [[0] * n for _ in range(n)]
    for ini in range(0, n, por_vez):
        origens = list(range(ini, min(ini + por_vez, n)))
        d, t = _osrm_table(points, origens=origens, destinos=list(range(n)))
        if len(d) != len(origens) or any(len(linha) != n for linha in d):
            raise ValueError("OSRM devolveu um bloco do tamanho errado")
        for k, i in enumerate(origens):
            dist[i] = d[k]
            dur[i]  = t[k]
    return dist, dur


# ── Traçado pelas ruas ─────────────────────────────────────────────────────────
#
# O /table só devolve números (km e tempo entre cada par de pontos). O desenho da
# rota no mapa vem do /route: as paradas na ordem escolhida e, de volta, a linha
# pelas ruas, codificada em polyline6 (Google Encoded Polyline com 6 casas decimais).

def polyline6_decode(texto: str) -> list[tuple[float, float]]:
    pontos, i, lat, lng = [], 0, 0, 0
    while i < len(texto):
        for eixo in (0, 1):
            res, desloc = 0, 0
            while True:
                b = ord(texto[i]) - 63
                i += 1
                res |= (b & 0x1F) << desloc
                desloc += 5
                if b < 0x20:
                    break
            delta = ~(res >> 1) if res & 1 else res >> 1
            if eixo == 0:
                lat += delta
            else:
                lng += delta
        pontos.append((lat / 1e6, lng / 1e6))
    return pontos


def polyline6_encode(pontos: list[tuple[float, float]]) -> str:
    saida, ant_lat, ant_lng = [], 0, 0
    for lat, lng in pontos:
        ilat, ilng = int(round(lat * 1e6)), int(round(lng * 1e6))
        for delta in (ilat - ant_lat, ilng - ant_lng):
            v = ~(delta << 1) if delta < 0 else delta << 1
            while v >= 0x20:
                saida.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            saida.append(chr(v + 63))
        ant_lat, ant_lng = ilat, ilng
    return "".join(saida)


_cache_tracado: dict[str, str] = {}
_CACHE_MAX = 500


def _route_osrm(pontos: list[dict]) -> str:
    coords = ";".join(f"{p['lng']:.5f},{p['lat']:.5f}" for p in pontos)
    _esperar_vez(OSRM_ROUTE_URL)
    resp = requests.get(
        f"{OSRM_ROUTE_URL}/{coords}",
        params={"overview": "full", "geometries": "polyline6", "steps": "false"},
        headers=OSRM_HEADERS,
        timeout=OSRM_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError(f"OSRM code: {data.get('code')}")
    geo = data["routes"][0].get("geometry")
    if not isinstance(geo, str) or not geo:
        raise ValueError("OSRM sem geometria")
    return geo


def tracado_rota(pontos: list[dict]) -> str | None:
    """Linha pelas ruas passando pelos pontos NA ORDEM dada (o primeiro e o último são
    o centro de distribuição). Devolve polyline6, ou None se o servidor de rotas não
    responder — aí a tela desenha a linha reta tracejada, com aviso."""
    pts = [{"lat": float(p["lat"]), "lng": float(p["lng"])} for p in pontos
           if p is not None and p.get("lat") is not None and p.get("lng") is not None]
    if len(pts) < 2:
        return None
    chave = ";".join(f"{p['lat']:.5f},{p['lng']:.5f}" for p in pts)
    if chave in _cache_tracado:
        return _cache_tracado[chave]
    try:
        if len(pts) <= OSRM_ROUTE_MAX:
            geo = _route_osrm(pts)
        else:
            # em partes: o último ponto de uma parte é o primeiro da seguinte
            linha: list[tuple[float, float]] = []
            passo = OSRM_ROUTE_MAX - 1
            for ini in range(0, len(pts) - 1, passo):
                parte = polyline6_decode(_route_osrm(pts[ini:ini + OSRM_ROUTE_MAX]))
                linha += parte[1:] if linha else parte
            geo = polyline6_encode(linha)
    except Exception as exc:
        logger.warning("Traçado pelas ruas indisponível (%s)", exc)
        return None
    if len(_cache_tracado) >= _CACHE_MAX:
        _cache_tracado.pop(next(iter(_cache_tracado)))
    _cache_tracado[chave] = geo
    return geo


# ── Coletas e entregas ─────────────────────────────────────────────────────────
#
# Cada pedido é uma ENTREGA (leva do centro de distribuição até o destinatário)
# ou uma COLETA (busca no remetente e traz para o centro de distribuição).
# Pedido sem "tipo" é entrega (era assim antes desta versão).
#
# Na mesma viagem, o veículo sai com todas as entregas, faz as entregas e só
# depois começa as coletas. Assim a carga a bordo nunca passa da capacidade:
# na saída é o peso das entregas e, no fim, o peso das coletas.

def _tipo(p: dict) -> str:
    return "coleta" if str(p.get("tipo", "")).strip().lower() == "coleta" else "entrega"


def _kg(p: dict) -> int:
    """Peso inteiro em kg, arredondado para cima (nunca subestima a carga)."""
    try:
        return max(0, int(math.ceil(float(p.get("peso") or 0))))
    except (TypeError, ValueError):
        return 0


def _litros(p: dict) -> int:
    """Volume inteiro em litros (dm³), arredondado para cima. Sem medida = 0."""
    try:
        return max(0, int(math.ceil(round(float(p.get("m3") or 0) * 1000, 6))))
    except (TypeError, ValueError):
        return 0


def _maior_cm(p: dict) -> float:
    try:
        return max(0.0, float(p.get("maiorCm") or 0))
    except (TypeError, ValueError):
        return 0.0


def _prioridade(p: dict) -> int:
    """0 (normal) a 3: reentrega na fila e pedido urgente."""
    try:
        return min(3, max(0, int(p.get("prioridade") or 0)))
    except (TypeError, ValueError):
        return 0


def _comp_cm(v: dict) -> float | None:
    try:
        c = float(v.get("compCm") or 0)
    except (TypeError, ValueError):
        return None
    return c if c > 0 else None


def _cap_litros(v: dict) -> int | None:
    """Volume útil do veículo em litros, arredondado para baixo; None = sem baú medido."""
    try:
        c = float(v.get("capM3") or 0)
    except (TypeError, ValueError):
        return None
    return int(math.floor(round(c * 1000, 6))) if c > 0 else None


def _perfil(pedidos_em_ordem: list[dict], medida) -> tuple[int, int, int]:
    carga = sum(medida(p) for p in pedidos_em_ordem if _tipo(p) == "entrega")
    saida = maxima = carga
    for p in pedidos_em_ordem:
        carga += medida(p) if _tipo(p) == "coleta" else -medida(p)
        maxima = max(maxima, carga)
    return saida, carga, maxima


def perfil_carga(pedidos_em_ordem: list[dict]) -> dict:
    """Carga a bordo ao longo da viagem, na ordem das paradas."""
    saida, retorno, maxima = _perfil(pedidos_em_ordem, _kg)
    return {"saida_kg": saida, "retorno_kg": retorno, "maxima_kg": maxima}


def perfil_volume(pedidos_em_ordem: list[dict]) -> dict:
    """Volume a bordo (litros) ao longo da viagem, na ordem das paradas."""
    saida, retorno, maxima = _perfil(pedidos_em_ordem, _litros)
    return {"saida_l": saida, "retorno_l": retorno, "maxima_l": maxima}


def _entrega_depois_de_coleta(pedidos_em_ordem: list[dict]) -> bool:
    viu_coleta = False
    for p in pedidos_em_ordem:
        if _tipo(p) == "coleta":
            viu_coleta = True
        elif viu_coleta:
            return True
    return False


def _janela_s(p: dict, saida_min: int | None):
    """Janela do pedido em segundos a partir da saída do CD, ou None.
    janela_ini / janela_fim chegam em minutos desde a meia-noite do dia da rota."""
    if saida_min is None or p.get("janela_ini") is None or p.get("janela_fim") is None:
        return None
    try:
        ini, fim = int(p["janela_ini"]), int(p["janela_fim"])
    except (TypeError, ValueError):
        return None
    if fim < ini:
        return None
    return ((ini - saida_min) * 60, (fim - saida_min) * 60)


def _sem_volta(dist_mx: list[list[int]], dur_mx: list[list[int]]) -> None:
    """Rota aberta: a viagem termina na última parada. Zera o custo de qualquer ponto
    até o CD (índice 0), e assim o motor não escolhe a ordem pensando na volta, e km,
    tempo e jornada param na última parada."""
    for i in range(1, len(dist_mx)):
        dist_mx[i][0] = 0
        dur_mx[i][0] = 0


def _horarios(seq: list[int], dur_mx: list[list[int]], janelas: list) -> tuple[list[int], int]:
    """Chegada em cada parada (segundos desde a saída, esperando a janela abrir
    quando preciso) e a hora de volta ao CD."""
    t, prev, chegadas = 0, 0, []
    for n in seq:
        t += dur_mx[prev][n]
        j = janelas[n - 1]
        if j and t < j[0]:
            t = j[0]
        chegadas.append(t)
        t += SERVICE_TIME_S
        prev = n
    if seq:
        t += dur_mx[prev][0]
    return chegadas, t


MAX_PARADAS_AVALIAR = 100


def avaliar_sequencia(
    pedidos: list[dict],
    deposito: dict | None = None,
    saida_min: int | None = None,
    volta: bool = False,
    fator_tempo: float = 1.0,
    jornada_s: int | None = None,
) -> dict:
    """
    Km, tempo e chegada em cada parada para uma ordem JÁ DEFINIDA (a rota que o
    usuário ajustou à mão). Não reordena nada: só mede.

    Retorna {km, mins, chegada_min:[...], fonte_distancia, passa_da_jornada}.
    chegada_min fica None quando não há hora de saída.
    """
    if not pedidos:
        return {"km": 0.0, "mins": 0, "chegada_min": [], "fonte_distancia": "—", "passa_da_jornada": False}
    if len(pedidos) > MAX_PARADAS_AVALIAR:
        raise ValueError(f"No máximo {MAX_PARADAS_AVALIAR} paradas por rota.")
    dep = deposito if deposito and deposito.get("lat") is not None and deposito.get("lng") is not None else DEPOT
    points = [{"lat": float(dep["lat"]), "lng": float(dep["lng"])}]
    for p in pedidos:
        points.append({"lat": float(p["lat"]), "lng": float(p["lng"])})
    dist_mx, dur_mx, fonte = build_distance_matrix(points)
    dur_mx = _aplicar_fator(dur_mx, fonte, _fator_valido(fator_tempo))
    if not volta:
        _sem_volta(dist_mx, dur_mx)
    seq = list(range(1, len(points)))
    janelas = [_janela_s(p, saida_min) for p in pedidos]
    chegadas, volta_s = _horarios(seq, dur_mx, janelas)
    return {
        "km": _calc_km(seq, dist_mx),
        "mins": max(_calc_mins(seq, dur_mx), math.ceil(volta_s / 60)),
        "chegada_min": [saida_min + int(round(t / 60)) if saida_min is not None else None for t in chegadas],
        "fonte_distancia": fonte,
        "passa_da_jornada": bool(jornada_s) and volta_s > jornada_s,
    }


def _rotas_dentro_da_regra(routes: list[dict], veiculos: list[dict]) -> bool:
    caps = {v["id"]: int(v["capKg"]) for v in veiculos}
    caps_l = {v["id"]: _cap_litros(v) for v in veiculos}
    maxp = {v["id"]: int(v["maxPed"]) for v in veiculos}
    for r in routes:
        peds = r["pedidos"]
        if perfil_carga(peds)["maxima_kg"] > caps.get(r["veiculo_id"], 0):
            return False
        cap_l = caps_l.get(r["veiculo_id"])
        if cap_l is not None and perfil_volume(peds)["maxima_l"] > cap_l:
            return False
        if len(peds) > maxp.get(r["veiculo_id"], 0) or _entrega_depois_de_coleta(peds):
            return False
    return True


# ── OR-Tools VRP ───────────────────────────────────────────────────────────────

STATUS_MAP = {
    0: "não encontrada",
    1: "ótima",
    2: "viável",
    3: "inviável",
    4: "sem modelo",
}


def solve_vrp(
    pedidos: list[Pedido],
    veiculos: list[Veiculo],
    time_limit_s: int = 30,
    deposito: dict | None = None,
    saida_min: int | None = None,
    volta: bool = False,
    fator_tempo: float = 1.0,
    jornada_s: int | None = None,
) -> dict:
    """
    Resolve VRP com OR-Tools.

    Parâmetros
    ----------
    pedidos      : lista de pedidos pendentes com lat/lng (e "tipo": entrega | coleta)
    veiculos     : lista de veículos disponíveis
    time_limit_s : tempo máximo do solver em segundos
    deposito     : {lat, lng, nome} de onde as rotas saem (padrão: DEPOT)
    saida_min    : hora de saída do CD em minutos desde a meia-noite (ex.: 420 = 07:00).
                   Com ela, os pedidos com janela_ini/janela_fim respeitam o horário.
    volta        : True = a rota volta ao CD no fim (km, tempo e traçado contam a volta).
                   Padrão False: a rota termina na última parada.
    fator_tempo  : multiplica os tempos do OSRM (calibração da empresa; 1.0 = sem ajuste).

    Retorna
    -------
    {
        "routes": [RotaResultado, ...],
        "nao_alocados": [nf, ...],
        "fora_da_janela": [nf, ...],   # janela impossível para esta saída (não entraram)
        "fonte_distancia": "OSRM" | "Haversine:limite" | "Haversine:indisponivel",
        "solver_status": str,
        "regra_carga": "so_entregas" | "so_coletas" | "entregas_antes_das_coletas"
                       | "soma_entregas_e_coletas",
    }
    """
    # Import tardio para não travar se OR-Tools não estiver instalado
    try:
        from ortools.constraint_solver import routing_enums_pb2
        from ortools.constraint_solver import pywrapcp
    except ImportError as e:
        raise RuntimeError(
            "OR-Tools não instalado. Execute: pip install ortools"
        ) from e

    # Janela que não dá para cumprir com esta saída (já passou, ou abre depois
    # do fim da jornada) fica de fora antes de montar o modelo.
    jornada = int(jornada_s) if jornada_s and jornada_s > 0 else SEM_JORNADA_S
    fora_janela: list[str] = []
    if saida_min is not None:
        cabem = []
        for p in pedidos:
            j = _janela_s(p, saida_min)
            if j and (j[1] < 0 or j[0] > jornada - SERVICE_TIME_S):
                fora_janela.append(p["nf"])
            else:
                cabem.append(p)
        pedidos = cabem

    # Peça maior que o baú de TODOS os veículos (nenhum de carroceria aberta): não entra no modelo
    # (no OR-Tools, "nenhum veículo permitido" quer dizer "todos").
    maior_que_bau: list[str] = []
    comps = [_comp_cm(v) for v in veiculos]
    if comps and all(c is not None for c in comps):
        maior = max(comps)
        cabem = []
        for p in pedidos:
            if _maior_cm(p) > maior:
                maior_que_bau.append(p["nf"])
            else:
                cabem.append(p)
        pedidos = cabem

    if not pedidos:
        return {"routes": [], "nao_alocados": list(fora_janela) + maior_que_bau, "fora_da_janela": fora_janela,
                "maior_que_bau": maior_que_bau, "fonte_distancia": "—", "solver_status": "vazio", "regra_carga": "—"}

    dep = deposito if deposito and deposito.get("lat") is not None and deposito.get("lng") is not None else DEPOT

    # Pontos: depósito (índice 0) + pedidos
    points = [{"lat": float(dep["lat"]), "lng": float(dep["lng"])}] + [{"lat": p["lat"], "lng": p["lng"]} for p in pedidos]
    dist_mx, dur_mx, fonte = build_distance_matrix(points)
    dur_mx = _aplicar_fator(dur_mx, fonte, _fator_valido(fator_tempo))
    if not volta:
        _sem_volta(dist_mx, dur_mx)

    tipos = [_tipo(p) for p in pedidos]
    janelas = [_janela_s(p, saida_min) for p in pedidos]
    misto = "coleta" in tipos and "entrega" in tipos

    def rodar(modo: str, limite: int) -> dict:
        return _resolver(pywrapcp, routing_enums_pb2, pedidos, tipos, janelas, saida_min,
                         veiculos, dep, dist_mx, dur_mx, limite, modo, volta, jornada=jornada)

    if not misto:
        res = rodar("simples", time_limit_s)
        regra = "so_coletas" if tipos[0] == "coleta" else "so_entregas"
    else:
        try:
            res = rodar("ordem", time_limit_s)
            if not _rotas_dentro_da_regra(res["routes"], veiculos):
                raise ValueError("rota mista fora da regra de carga")
            regra = "entregas_antes_das_coletas"
        except Exception as exc:
            # Plano B, sempre seguro: soma entregas + coletas na capacidade
            # (a carga a bordo nunca passa dessa soma, em qualquer ordem).
            logger.warning("Rota mista: usando a soma das cargas (%s)", exc)
            res = rodar("simples", min(time_limit_s, 15))
            regra = "soma_entregas_e_coletas"

    res["fonte_distancia"] = fonte
    res["regra_carga"] = regra
    res["nao_alocados"] = res["nao_alocados"] + fora_janela + maior_que_bau
    res["fora_da_janela"] = fora_janela
    res["maior_que_bau"] = maior_que_bau
    return res


def _resolver(pywrapcp, routing_enums_pb2, pedidos, tipos, janelas, saida_min, veiculos,
              dep, dist_mx, dur_mx, time_limit_s, modo, volta=False, jornada=SEM_JORNADA_S) -> dict:
    """Monta e resolve o modelo. modo: "simples" (uma soma de peso) ou
    "ordem" (entregas e coletas separadas, entregas antes das coletas)."""
    n_nodes = len(pedidos) + 1
    n_veics = len(veiculos)

    # ── Cria modelo ───────────────────────────────────────────────────────────
    manager = pywrapcp.RoutingIndexManager(n_nodes, n_veics, 0)
    routing = pywrapcp.RoutingModel(manager)

    # ── Custo de cada trecho: tempo + um pouco de distância ───────────────────
    custo_mx = [[dur_mx[i][j] + int(round(CUSTO_METRO_S * dist_mx[i][j])) for j in range(n_nodes)]
                for i in range(n_nodes)]
    penalidade = max(PENALTY, 100 * max((max(linha) for linha in custo_mx), default=0))

    def custo_cb(from_idx, to_idx):
        i = manager.IndexToNode(from_idx)
        j = manager.IndexToNode(to_idx)
        return custo_mx[i][j]

    transit_cb_idx = routing.RegisterTransitCallback(custo_cb)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    # ── Callback de duração: estrada + atendimento na parada de onde sai ──────
    # (assim o tempo acumulado num nó é a hora de CHEGADA nele)
    def dur_cb(from_idx, to_idx):
        i = manager.IndexToNode(from_idx)
        j = manager.IndexToNode(to_idx)
        return dur_mx[i][j] + (SERVICE_TIME_S if i != 0 else 0)

    dur_cb_idx = routing.RegisterTransitCallback(dur_cb)

    # ── Dimensão tempo ────────────────────────────────────────────────────────
    routing.AddDimension(
        dur_cb_idx,
        ESPERA_MAX_S,  # espera máxima numa parada (janela ainda não abriu)
        jornada,       # jornada da viagem (sem limite: uma semana)
        True,
        "Tempo",
    )
    tempo = routing.GetDimensionOrDie("Tempo")
    for node in range(1, n_nodes):
        j = janelas[node - 1]
        if j:
            tempo.CumulVar(manager.NodeToIndex(node)).SetRange(max(0, j[0]), min(j[1], jornada))

    # ── Capacidade (peso) ─────────────────────────────────────────────────────
    caps = [int(v["capKg"]) for v in veiculos]

    def demanda(filtro):
        def cb(idx):
            node = manager.IndexToNode(idx)
            if node == 0 or (filtro and tipos[node - 1] != filtro):
                return 0
            return _kg(pedidos[node - 1])
        return routing.RegisterUnaryTransitCallback(cb)

    if modo == "ordem":
        # Peso das entregas (o que sai carregado) e das coletas (o que volta):
        # cada um cabe na capacidade.
        routing.AddDimensionWithVehicleCapacity(demanda("entrega"), 0, caps, True, "PesoEntregas")
        routing.AddDimensionWithVehicleCapacity(demanda("coleta"), 0, caps, True, "PesoColetas")
        # "Fase" conta as coletas já feitas; uma entrega só acontece com zero coletas antes.
        fase_cb = routing.RegisterUnaryTransitCallback(
            lambda idx: 1 if manager.IndexToNode(idx) != 0 and tipos[manager.IndexToNode(idx) - 1] == "coleta" else 0
        )
        routing.AddDimension(fase_cb, 0, n_nodes, True, "Fase")
        fase = routing.GetDimensionOrDie("Fase")
        for node in range(1, n_nodes):
            if tipos[node - 1] == "entrega":
                fase.CumulVar(manager.NodeToIndex(node)).SetRange(0, 0)
    else:
        routing.AddDimensionWithVehicleCapacity(demanda(None), 0, caps, True, "Peso")

    # ── Capacidade (volume) ───────────────────────────────────────────────────
    # Só entra quando algum veículo tem baú medido e algum pedido tem m³.
    # Veículo sem baú medido não é limitado por volume. Mesma regra do peso:
    # no modo "ordem", entregas e coletas cabem cada uma no baú.
    caps_l = [_cap_litros(v) for v in veiculos]
    total_l = sum(_litros(p) for p in pedidos)
    if total_l and any(c is not None for c in caps_l):
        caps_vol = [c if c is not None else total_l for c in caps_l]

        def volume(filtro):
            def cb(idx):
                node = manager.IndexToNode(idx)
                if node == 0 or (filtro and tipos[node - 1] != filtro):
                    return 0
                return _litros(pedidos[node - 1])
            return routing.RegisterUnaryTransitCallback(cb)

        if modo == "ordem":
            routing.AddDimensionWithVehicleCapacity(volume("entrega"), 0, caps_vol, True, "VolumeEntregas")
            routing.AddDimensionWithVehicleCapacity(volume("coleta"), 0, caps_vol, True, "VolumeColetas")
        else:
            routing.AddDimensionWithVehicleCapacity(volume(None), 0, caps_vol, True, "Volume")

    # ── Limite de paradas por veículo ─────────────────────────────────────────
    count_cb_idx = routing.RegisterUnaryTransitCallback(
        lambda idx: 0 if manager.IndexToNode(idx) == 0 else 1
    )
    routing.AddDimensionWithVehicleCapacity(
        count_cb_idx,
        0,
        [int(v["maxPed"]) for v in veiculos],
        True,
        "Paradas",
    )

    # ── Frota do dia: custo de usar cada veículo e quem leva peça comprida ─────
    for v_idx, v in enumerate(veiculos):
        cf = int(v.get("custoFixo") or 0)
        if cf > 0:
            routing.SetFixedCostOfVehicle(cf, v_idx)
    comps = [_comp_cm(v) for v in veiculos]
    if any(c is not None for c in comps):
        for node in range(1, n_nodes):
            mc = _maior_cm(pedidos[node - 1])
            if mc <= 0:
                continue
            ok = [k for k, c in enumerate(comps) if c is None or mc <= c]
            if ok and len(ok) < n_veics:
                routing.SetAllowedVehiclesForIndex(ok, manager.NodeToIndex(node))

    # ── Penalidade por pedido não atendido ────────────────────────────────────
    # Reentrega e urgente (prioridade 1 a 3) custam mais para ficar de fora: quando não cabe
    # tudo, o motor deixa para depois um pedido novo antes de uma reentrega.
    for node in range(1, n_nodes):
        routing.AddDisjunction([manager.NodeToIndex(node)], penalidade * (1 + 2 * _prioridade(pedidos[node - 1])))

    # ── Parâmetros do solver ──────────────────────────────────────────────────
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.seconds = time_limit_s
    params.log_search = False

    # ── Solve ─────────────────────────────────────────────────────────────────
    solution = routing.SolveWithParameters(params)

    if not solution:
        return {
            "routes": [],
            "nao_alocados": [p["nf"] for p in pedidos],
            "solver_status": STATUS_MAP.get(routing.status(), "desconhecido"),
        }

    # ── Extrai rotas ──────────────────────────────────────────────────────────
    routes: list[RotaResultado] = []
    alocados: set[int] = set()

    for v_idx, veiculo in enumerate(veiculos):
        idx = routing.Start(v_idx)
        seq: list[int] = []  # índices de pedido (base-1 em points)

        while not routing.IsEnd(idx):
            node = manager.IndexToNode(idx)
            if node != 0:
                seq.append(node)
                alocados.add(node)
            idx = solution.Value(routing.NextVar(idx))

        if not seq:
            continue

        chegadas, volta_s = _horarios(seq, dur_mx, janelas)
        peds_rota = []
        for n, t in zip(seq, chegadas):
            p = dict(pedidos[n - 1])
            if saida_min is not None:
                p["chegada_min"] = saida_min + int(round(t / 60))
            peds_rota.append(p)
        carga = perfil_carga(peds_rota)
        vol = perfil_volume(peds_rota)

        # Coordenadas para polilinha no mapa
        coords = [{"lat": float(dep["lat"]), "lng": float(dep["lng"])}]
        coords += [{"lat": p["lat"], "lng": p["lng"]} for p in peds_rota]
        if volta:
            coords += [{"lat": float(dep["lat"]), "lng": float(dep["lng"])}]

        routes.append({
            "veiculo": veiculo["nome"],
            "veiculo_id": veiculo["id"],
            "pedidos": peds_rota,
            "km": _calc_km(seq, dist_mx),
            "mins": max(_calc_mins(seq, dur_mx), math.ceil(volta_s / 60)),
            "peso_total": sum(p["peso"] for p in peds_rota),
            "itens_total": sum(p["itens"] for p in peds_rota),
            "entregas": sum(1 for p in peds_rota if _tipo(p) == "entrega"),
            "coletas": sum(1 for p in peds_rota if _tipo(p) == "coleta"),
            "peso_entregas": sum(p["peso"] for p in peds_rota if _tipo(p) == "entrega"),
            "peso_coletas": sum(p["peso"] for p in peds_rota if _tipo(p) == "coleta"),
            "carga_saida_kg": carga["saida_kg"],
            "carga_maxima_kg": carga["maxima_kg"],
            "m3_total": round(sum(_litros(p) for p in peds_rota) / 1000, 3),
            "m3_entregas": round(sum(_litros(p) for p in peds_rota if _tipo(p) == "entrega") / 1000, 3),
            "m3_coletas": round(sum(_litros(p) for p in peds_rota if _tipo(p) == "coleta") / 1000, 3),
            "carga_saida_m3": round(vol["saida_l"] / 1000, 3),
            "carga_maxima_m3": round(vol["maxima_l"] / 1000, 3),
            "sequencia_coords": coords,
            "volta": bool(volta),
        })

    nao_alocados = [
        pedidos[n - 1]["nf"]
        for n in range(1, n_nodes)
        if n not in alocados
    ]

    routes.sort(key=lambda r: len(r["pedidos"]), reverse=True)

    return {
        "routes": routes,
        "nao_alocados": nao_alocados,
        "solver_status": STATUS_MAP.get(routing.status(), "desconhecido"),
    }


def _calc_km(seq: list[int], dist_mx: list[list[int]]) -> float:
    if not seq:
        return 0.0
    km = dist_mx[0][seq[0]] / 1000
    for i in range(len(seq) - 1):
        km += dist_mx[seq[i]][seq[i + 1]] / 1000
    km += dist_mx[seq[-1]][0] / 1000
    return round(km, 1)


def _calc_mins(seq: list[int], dur_mx: list[list[int]]) -> int:
    if not seq:
        return 0
    secs = dur_mx[0][seq[0]]
    for i in range(len(seq) - 1):
        secs += dur_mx[seq[i]][seq[i + 1]]
    secs += dur_mx[seq[-1]][0]
    secs += len(seq) * SERVICE_TIME_S
    return math.ceil(secs / 60)
