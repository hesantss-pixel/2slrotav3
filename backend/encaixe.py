"""
Encaixe de coleta em rota que já está na rua (05/12/2026).

Entra uma coleta nova durante o dia. Para cada veículo em rota, este módulo procura a
posição na sequência que falta onde a coleta custa menos tempo a mais (inserção mais
barata), confere se cabe (kg e m³ a bordo em cada trecho), se o veículo chega dentro do
horário da coleta e se a viagem não passa da jornada. Devolve os veículos que servem,
do menor desvio para o maior. Quem decide é o operador: aqui não se grava nada.

Tempos em segundos desde a meia-noite; horários de entrada e saída em minutos desde a
meia-noite (o mesmo padrão dos horários marcados no resto do sistema).
"""
from __future__ import annotations

import vrp_solver as vs

MAX_VEICULOS = 40
MAX_RESTANTES = 120
FOLGA_KG = 0.5      # arredondamento de peso digitado
FOLGA_L = 1.0       # 1 litro de folga no m³ (3 casas decimais)


def _num(v, padrao=0.0) -> float:
    try:
        f = float(v)
        return f if f == f else padrao
    except (TypeError, ValueError):
        return padrao


def _janela(p: dict):
    ini, fim = p.get("janela_ini"), p.get("janela_fim")
    if ini is None or fim is None:
        return None
    try:
        ini, fim = int(ini), int(fim)
    except (TypeError, ValueError):
        return None
    return (ini * 60, fim * 60) if fim >= ini else None


def _simular(seq: list[dict], ini_s: int, dur, idx_pos: int, volta_idx: int | None):
    """Anda pela sequência (cada item com 'k' = índice na matriz). Devolve
    (chegadas em s, término em s). Espera a janela abrir; 15 min por parada."""
    t, prev, chegadas = ini_s, idx_pos, []
    for p in seq:
        t += dur[prev][p["k"]]
        j = p.get("_j")
        if j and t < j[0] and j[0] - t <= vs.ESPERA_MAX_S:
            t = j[0]
        chegadas.append(t)
        t += vs.SERVICE_TIME_S
        prev = p["k"]
    if volta_idx is not None:
        t += dur[prev][volta_idx]
    return chegadas, t


def _distancia(seq: list[dict], dist, idx_pos: int, volta_idx: int | None) -> int:
    d, prev = 0, idx_pos
    for p in seq:
        d += dist[prev][p["k"]]
        prev = p["k"]
    if volta_idx is not None:
        d += dist[prev][volta_idx]
    return d


def _pico(seq: list[dict], carga_ini: float, campo: str) -> float:
    """Maior carga a bordo ao longo da sequência: entrega tira, coleta põe."""
    c = pico = carga_ini
    for p in seq:
        v = _num(p.get(campo))
        c = c + v if p.get("tipo") == "coleta" else c - v
        pico = max(pico, c)
    return pico


def sugerir(coleta: dict, veiculos: list[dict], fator_tempo: float = 1.0,
            jornada_s: int | None = None, quantos: int = 3) -> dict:
    """
    coleta:   {lat, lng, peso, m3?, janela_ini?, janela_fim?}
    veiculos: [{id, lat, lng, inicio_min, saida_min, carga_kg, carga_m3, cap_kg, cap_m3?,
                volta, deposito?{lat,lng}, restantes:[{lat,lng,tipo,peso,m3?,janela_ini?,janela_fim?}]}]
      lat/lng:    onde o veículo está agora (ou a melhor estimativa)
      inicio_min: hora em que ele sai desse ponto (agora, ou a saída do CD se ainda não saiu)
      carga_*:    o que está a bordo agora
    """
    if len(veiculos) > MAX_VEICULOS:
        raise ValueError(f"No máximo {MAX_VEICULOS} veículos por consulta.")
    jornada = int(jornada_s) if jornada_s and jornada_s > 0 else vs.JORNADA_S
    pontos = [{"lat": _num(coleta["lat"]), "lng": _num(coleta["lng"])}]
    prep = []
    for v in veiculos:
        rest = list(v.get("restantes") or [])
        if len(rest) > MAX_RESTANTES:
            raise ValueError(f"No máximo {MAX_RESTANTES} paradas restantes por veículo.")
        e = {"v": v, "pos": len(pontos)}
        pontos.append({"lat": _num(v["lat"]), "lng": _num(v["lng"])})
        e["rest"] = []
        for p in rest:
            e["rest"].append({**p, "k": len(pontos), "_j": _janela(p)})
            pontos.append({"lat": _num(p["lat"]), "lng": _num(p["lng"])})
        e["volta"] = None
        if v.get("volta"):
            dep = v.get("deposito") or vs.DEPOT
            e["volta"] = len(pontos)
            pontos.append({"lat": _num(dep["lat"]), "lng": _num(dep["lng"])})
        prep.append(e)

    dist, dur, fonte = vs.build_distance_matrix(pontos)
    dur = vs._aplicar_fator(dur, fonte, vs._fator_valido(fator_tempo))

    peso_c, m3_c = _num(coleta.get("peso")), _num(coleta.get("m3"))
    nova = {"k": 0, "tipo": "coleta", "peso": peso_c, "m3": m3_c, "_j": _janela(coleta)}
    opcoes, fora = [], {"sem_espaco": 0, "fora_do_horario": 0, "jornada": 0}

    for e in prep:
        v, rest = e["v"], e["rest"]
        ini_s = int(_num(v.get("inicio_min")) * 60)
        saida_s = int(_num(v.get("saida_min"), _num(v.get("inicio_min"))) * 60)
        cap_kg, cap_m3 = _num(v.get("cap_kg")), _num(v.get("cap_m3"))
        carga_kg, carga_m3 = _num(v.get("carga_kg")), _num(v.get("carga_m3"))
        _, fim_base = _simular(rest, ini_s, dur, e["pos"], e["volta"])
        km_base = _distancia(rest, dist, e["pos"], e["volta"])
        melhor, cabe, no_horario = None, False, False
        for k in range(len(rest) + 1):
            seq = rest[:k] + [nova] + rest[k:]
            if cap_kg > 0 and _pico(seq, carga_kg, "peso") > cap_kg + FOLGA_KG:
                continue
            if cap_m3 > 0 and m3_c > 0 and _pico(seq, carga_m3, "m3") * 1000 > cap_m3 * 1000 + FOLGA_L:
                continue
            cabe = True
            chegadas, fim = _simular(seq, ini_s, dur, e["pos"], e["volta"])
            cheg_c = chegadas[k]
            if nova["_j"] and cheg_c > nova["_j"][1]:
                continue
            no_horario = True
            if fim - saida_s > jornada:
                continue
            atrasa = [i for i, p in enumerate(rest)
                      if p["_j"] and chegadas[i if i < k else i + 1] > p["_j"][1]]
            cand = {
                "id": v.get("id"),
                "depois_de": k - 1,                 # -1: antes da próxima parada
                "desvio_min": max(0, round((fim - fim_base) / 60)),
                "desvio_km": round(max(0, _distancia(seq, dist, e["pos"], e["volta"]) - km_base) / 1000, 1),
                "chegada_coleta_min": round(cheg_c / 60),
                "termino_min": round(fim / 60),
                "termino_antes_min": round(fim_base / 60),
                "sobra_kg": round(cap_kg - _pico(seq, carga_kg, "peso"), 1) if cap_kg > 0 else None,
                "sobra_m3": round(cap_m3 - _pico(seq, carga_m3, "m3"), 3) if cap_m3 > 0 else None,
                "antes_de_entregas": any(p.get("tipo") != "coleta" for p in rest[k:]),
                "atrasa": atrasa,
            }
            chave = (len(atrasa), cand["desvio_min"], cand["desvio_km"])
            if melhor is None or chave < melhor[0]:
                melhor = (chave, cand)
        if melhor:
            opcoes.append(melhor[1])
        else:
            fora["sem_espaco" if not cabe else "fora_do_horario" if not no_horario else "jornada"] += 1

    opcoes.sort(key=lambda c: (len(c["atrasa"]), c["desvio_min"], c["desvio_km"], c["termino_min"]))
    return {"opcoes": opcoes[:max(1, quantos)], "total_que_servem": len(opcoes),
            "descartados": fora, "fonte_distancia": fonte}
