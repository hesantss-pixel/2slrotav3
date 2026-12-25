"""Cópia do banco (backup) — 14/12/2026; fotos e aviso de falha em 25/12/2026.

O plano grátis do Firebase (Spark) não tem backup automático. Este módulo faz duas cópias por dia:

- DADOS: empresas, pedidos, rotas, acessos, aceites, registros. Tudo, menos as fotos.
- FOTOS do motorista (canhoto e painel), num arquivo à parte, só as que ainda não foram copiadas:
  cada foto é baixada do banco uma vez, e não todo dia (a cota do plano grátis é de 10 GB por mês).
  O que já foi fica marcado em seguranca/backup_fotos/<token>.
- Se uma cópia falha, atrasa ou está desligada, sai um alerta (seguranca.Alarme: Acessos e e-mail) e
  o /status mostra. Para voltar uma cópia: restauro.py e docs/restauracao.md.
- Cópia diária automática (BACKUP_HORA, padrão 3 h de Brasília) mandada por e-mail
  (correio.py) e TRANCADA com BACKUP_SENHA: AES-256-GCM, chave tirada da senha por PBKDF2-SHA256.
  Sem BACKUP_SENHA o servidor não manda a cópia por e-mail (são dados de clientes).
  O arquivo .rv3 abre na página Acessos do sistema ("Abrir cópia do e-mail"), que pede a
  senha e devolve o .json para importar no console do Firebase.
- Cópia na hora pela página Acessos (GET /backup, só o administrador): .json aberto, direto
  no aparelho dele, e um alerta de segurança registra quem baixou.

O estado fica em seguranca/backup (a tela do administrador lê; só o servidor grava).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

logger = logging.getLogger("backup")

PULAR = ("fotos", "fotos_hod")          # filhos de entregador/<token> que vão no arquivo das fotos
BRT = timezone(timedelta(hours=-3))     # Brasília (sem horário de verão desde 2019)
MAGICO = b"RV3B1"
ITERACOES = 310_000
TETO_EMAIL = 28 * 1024 * 1024           # 28 MB viram ~37 MB em base64: cabe no limite de 40 MB
PARTE_FOTOS = 24 * 1024 * 1024          # texto das fotos por arquivo (cabe com folga no TETO_EMAIL)
MAX_PARTES = 20                         # arquivos de fotos por vez; se virar rotina, é hora do Storage
ATRASO_HORAS = 30                       # sem cópia boa há mais que isto: alerta


def _seg(chave: str) -> str:
    return quote(str(chave), safe="")


def filhos(v) -> dict:
    """Filhos de um nó como dicionário. O Firebase devolve lista quando as chaves são 0, 1, 2…"""
    if isinstance(v, list):
        return {str(i): x for i, x in enumerate(v) if x is not None}
    return {str(k): x for k, x in v.items()} if isinstance(v, dict) else {}


def copiar(banco, trabalhadores: int = 8) -> dict:
    """Tudo do banco menos as fotos do motorista. Lê nó a nó (shallow) para pular as fotos."""
    raiz = banco.ler("", shallow="true") or {}
    if not isinstance(raiz, dict):
        return {}
    saida: dict = {}
    for k in raiz:
        if k != "entregador":
            saida[k] = banco.ler(_seg(k))
    if "entregador" in raiz:
        tokens = banco.ler("entregador", shallow="true") or {}

        def um(tok):
            base = f"entregador/{_seg(tok)}"
            filhos = banco.ler(base, shallow="true")
            if not isinstance(filhos, dict):
                return tok, filhos
            return tok, {c: banco.ler(f"{base}/{_seg(c)}") for c in filhos if c not in PULAR}

        with ThreadPoolExecutor(max_workers=max(1, trabalhadores)) as ex:
            saida["entregador"] = dict(ex.map(um, list(tokens) if isinstance(tokens, dict) else []))
    return saida


def para_json(dados: dict) -> bytes:
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def resumo(dados: dict) -> dict:
    emp = dados.get("empresas") if isinstance(dados.get("empresas"), dict) else {}
    pedidos = 0
    for e in emp.values():
        if isinstance(e, dict) and isinstance(e.get("pedidos_rota"), dict):
            pedidos += len(e["pedidos_rota"])
    if isinstance(dados.get("pedidos_rota"), dict):
        pedidos += len(dados["pedidos_rota"])
    return {"nos": len(dados), "empresas": len(emp), "pedidos": pedidos,
            "links_motorista": len(dados.get("entregador") or {}) if isinstance(dados.get("entregador"), dict) else 0}


def trancar(conteudo: bytes, senha: str) -> bytes:
    """gzip + AES-256-GCM. Formato: RV3B1 | sal (16) | nonce (12) | cifrado+etiqueta."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not senha:
        raise ValueError("sem senha")
    sal, nonce = os.urandom(16), os.urandom(12)
    chave = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, ITERACOES, 32)
    return MAGICO + sal + nonce + AESGCM(chave).encrypt(nonce, gzip.compress(conteudo, 9), MAGICO)


def destrancar(arquivo: bytes, senha: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if arquivo[:5] != MAGICO:
        raise ValueError("não é uma cópia do ROTAV3")
    sal, nonce, cifrado = arquivo[5:21], arquivo[21:33], arquivo[33:]
    chave = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, ITERACOES, 32)
    return gzip.decompress(AESGCM(chave).decrypt(nonce, cifrado, MAGICO))


def _dia(agora: datetime) -> str:
    return agora.astimezone(BRT).strftime("%Y-%m-%d")


def _avisar_falha(alarme, dia: str, o_que: str, motivo: str) -> None:
    """Uma vez por dia para o mesmo motivo (a cópia é tentada de novo a cada hora)."""
    if alarme is None:
        return
    try:
        alarme.registrar("copia_falhou", {"dia": dia, "o_que": o_que, "motivo": motivo}, repetir_apos=20 * 3600)
    except Exception as e:
        logger.warning("Aviso de falha da cópia não saiu: %s", type(e).__name__)


def fazer_automatico(banco, correio, para: str, senha: str, agora: datetime | None = None, alarme=None) -> dict:
    """Uma cópia dos dados: lê, tranca, manda por e-mail e grava o estado. Devolve o estado gravado."""
    agora = agora or datetime.now(timezone.utc)
    dia = _dia(agora)
    estado = {"dia": dia, "em": {".sv": "timestamp"}, "ok": False}
    try:
        dados = copiar(banco)
        cru = para_json(dados)
        arq = trancar(cru, senha)
        estado.update({"bytes": len(arq), "bytes_json": len(cru), **resumo(dados)})
        if not estado["empresas"]:      # banco vazio ou endereço errado: não é uma cópia boa
            estado["erro"] = "o banco respondeu sem nenhuma empresa"
        elif len(arq) > TETO_EMAIL:
            estado["erro"] = f"cópia de {len(arq) // 1048576} MB passa do limite do e-mail"
        else:
            texto = (f"Cópia do banco do ROTAV3 de {_dia_br(dia)}. As fotos do motorista vão em outro e-mail, "
                     f"quando há fotos novas.\n\n"
                     f"Empresas: {estado['empresas']} · pedidos: {estado['pedidos']} · "
                     f"links de motorista: {estado['links_motorista']}.\n\n"
                     "O arquivo está trancado com a senha do backup (BACKUP_SENHA). Para abrir: no sistema, "
                     "página Acessos → Cópia do banco.\n"
                     "Guarde as cópias dos últimos 30 dias e apague as mais antigas. As das fotos, guarde todas: "
                     "cada foto só vai uma vez.")
            ok, motivo = correio.enviar(para, f"ROTAV3: cópia do banco de {dia}", texto,
                                        [(f"rotav3-backup-{dia}.rv3", arq)], chave_unica=f"rotav3-backup-{dia}")
            estado["ok"] = ok
            if not ok:
                estado["erro"] = motivo
    except Exception as e:   # banco fora do ar, etc.: fica registrado e tenta de novo mais tarde
        estado["erro"] = f"falhou ao copiar o banco ({type(e).__name__})"
        logger.warning("Backup automático falhou: %s", type(e).__name__)
    _gravar_estado(banco, "auto", estado)
    if not estado["ok"]:
        _avisar_falha(alarme, dia, "dados", estado.get("erro", "sem detalhe"))
    return estado


def _dia_br(dia: str) -> str:
    return datetime.strptime(dia, "%Y-%m-%d").strftime("%d/%m/%Y")


def _gravar_estado(banco, qual: str, estado: dict) -> None:
    try:
        banco.atualizar("seguranca/backup", {qual: estado})
    except Exception as e:
        logger.warning("Estado do backup não gravado: %s", type(e).__name__)


# ── Fotos do motorista ────────────────────────────────────────────────────────

def fotos_novas(banco, agora: datetime, trabalhadores: int = 8) -> tuple[list[dict], list[str]]:
    """O que ainda não foi copiado: [{tok, eid, tipo, chave, hora}] (sem o conteúdo) e os links já
    vencidos com tudo copiado, que não precisam mais ser olhados.

    A marca de cada foto é a hora da baixa (ou do km do painel): o motorista que corrige a baixa
    troca a foto e a hora, então a foto nova também entra."""
    tokens = filhos(banco.ler("entregador", shallow="true"))
    marcas = filhos(banco.ler("seguranca/backup_fotos"))
    abertos = [t for t in tokens if not (isinstance(marcas.get(t), dict) and marcas[t].get("fim"))]
    agora_ms = agora.timestamp() * 1000

    def um(tok):
        base = f"entregador/{_seg(tok)}"
        tem = filhos(banco.ler(base, shallow="true"))
        marca = marcas.get(tok) if isinstance(marcas.get(tok), dict) else {}
        novas = []
        for tipo, no_hora, m in (("fotos", "baixas", "f"), ("fotos_hod", "hodometro", "h")):
            if tipo not in tem:
                continue
            horas = filhos(banco.ler(f"{base}/{no_hora}")) if no_hora in tem else {}
            ja = filhos(marca.get(m))
            for chave in filhos(banco.ler(f"{base}/{tipo}", shallow="true")):
                h = horas.get(chave)
                hora = h.get("hora") if isinstance(h, dict) and isinstance(h.get("hora"), (int, float)) else 0
                if ja.get(chave) != hora:
                    novas.append({"tok": tok, "tipo": tipo, "chave": chave, "hora": hora})
        if novas:
            eid = banco.ler(f"{base}/eid") if "eid" in tem else None
            for n in novas:
                n["eid"] = eid
            return novas, None
        expira = banco.ler(f"{base}/expira") if "expira" in tem else None
        return [], (tok if isinstance(expira, (int, float)) and expira < agora_ms else None)

    novas, prontos = [], []
    with ThreadPoolExecutor(max_workers=max(1, trabalhadores)) as ex:
        for n, p in ex.map(um, abertos):
            novas += n
            if p:
                prontos.append(p)
    return novas, prontos


def fazer_fotos(banco, correio, para: str, senha: str, agora: datetime | None = None, alarme=None) -> dict:
    """Manda as fotos ainda não copiadas, em arquivos de até PARTE_FOTOS. Só marca como copiada a foto
    cujo e-mail saiu: se falhar no meio, a próxima vez continua de onde parou."""
    agora = agora or datetime.now(timezone.utc)
    dia = _dia(agora)
    estado = {"dia": dia, "em": {".sv": "timestamp"}, "ok": False, "fotos": 0, "partes": 0, "bytes": 0}
    try:
        novas, prontos = fotos_novas(banco, agora)
        total = len(novas)
        estado["pendentes"] = total

        def mandar(lote: list[tuple[dict, str]]) -> None:
            ent: dict = {}
            for f, conteudo in lote:
                no = ent.setdefault(f["tok"], {"eid": f["eid"]} if f["eid"] else {})
                no.setdefault(f["tipo"], {})[f["chave"]] = conteudo
            arq = trancar(para_json({"tipo": "fotos", "dia": dia, "entregador": ent}), senha)
            n = estado["partes"] + 1
            # a chave única sai do conteúdo: repetir o mesmo lote não manda dois e-mails
            marca = hashlib.sha256("|".join(f"{f['tok']}/{f['tipo']}/{f['chave']}/{f['hora']}"
                                            for f, _ in lote).encode()).hexdigest()[:32]
            ok, motivo = correio.enviar(
                para, f"ROTAV3: fotos do motorista de {dia} (arquivo {n})",
                f"{len(lote)} fotos novas do motorista (canhoto e painel), copiadas em {_dia_br(dia)}.\n\n"
                "Cada foto vai uma vez só: guarde este e-mail. O arquivo está trancado com a senha do backup "
                "e abre na página Acessos → Cópia do banco.",
                [(f"rotav3-fotos-{dia}-{n}.rv3", arq)], chave_unica=f"rotav3-fotos-{marca}")
            if not ok:
                raise RuntimeError(motivo)
            estado.update(partes=n, fotos=estado["fotos"] + len(lote), bytes=estado["bytes"] + len(arq))
            estado["pendentes"] = total - estado["fotos"]
            banco.atualizar("seguranca/backup_fotos", {
                f"{f['tok']}/{'f' if f['tipo'] == 'fotos' else 'h'}/{f['chave']}": f["hora"] for f, _ in lote})

        lote, peso = [], 0
        for f in novas:
            conteudo = banco.ler(f"entregador/{_seg(f['tok'])}/{f['tipo']}/{_seg(f['chave'])}")
            if not isinstance(conteudo, str):       # apagada entre a lista e a leitura
                total -= 1
                estado["pendentes"] = total - estado["fotos"]
                continue
            if lote and peso + len(conteudo) > PARTE_FOTOS:
                mandar(lote)
                lote, peso = [], 0
                if estado["partes"] >= MAX_PARTES:
                    break
            lote.append((f, conteudo))
            peso += len(conteudo)
        if lote:
            mandar(lote)
        if prontos:
            banco.atualizar("seguranca/backup_fotos", {f"{t}/fim": True for t in prontos})
        estado["ok"] = estado["pendentes"] == 0
        if not estado["ok"]:
            estado["erro"] = f"faltam {estado['pendentes']} fotos: passou de {MAX_PARTES} arquivos de uma vez, continua em uma hora"
    except RuntimeError as e:                       # o e-mail não saiu
        estado["erro"] = str(e)[:300]
    except Exception as e:
        estado["erro"] = f"falhou ao copiar as fotos ({type(e).__name__})"
        logger.warning("Cópia das fotos falhou: %s", type(e).__name__)
    _gravar_estado(banco, "fotos", estado)
    if not estado["ok"]:
        _avisar_falha(alarme, dia, "fotos do motorista", estado.get("erro", "sem detalhe"))
    return estado


def precisa_fazer(banco, agora: datetime, hora: int, qual: str = "auto") -> bool:
    """qual: "auto" (dados) ou "fotos"."""
    local = agora.astimezone(BRT)
    if local.hour < hora:
        return False
    try:
        ultimo = banco.ler(f"seguranca/backup/{qual}") or {}
    except Exception:
        return False        # banco fora do ar: _conferir_atraso avisa se durar
    if not isinstance(ultimo, dict) or ultimo.get("dia") != _dia(agora):
        return True
    # falhou hoje: tenta de novo, no máximo a cada hora
    if not ultimo.get("ok") and isinstance(ultimo.get("em"), (int, float)):
        return agora.timestamp() * 1000 - ultimo["em"] > 3600_000
    return False


_rodando = {"ligado": False, "motivo": "", "ultimo_ok": 0.0, "desde": 0.0, "falhou": False}


def situacao(agora: datetime | None = None) -> str:
    """Para o /status (público): só a situação, sem dado da operação.
    "desligada", "aguardando a primeira", "em dia", "falhou" ou "atrasada"."""
    if not _rodando["ligado"]:
        return "desligada"
    ts = (agora or datetime.now(timezone.utc)).timestamp()
    if ts - (_rodando["ultimo_ok"] or _rodando["desde"]) > ATRASO_HORAS * 3600:
        return "atrasada"
    if _rodando["falhou"]:
        return "falhou"
    return "em dia" if _rodando["ultimo_ok"] else "aguardando a primeira"


def _conferir_atraso(alarme, agora: datetime) -> bool:
    """O caso que a falha comum não pega: o banco não responde nem para dizer se a cópia de hoje saiu."""
    if situacao(agora) != "atrasada":
        return False
    base = _rodando["ultimo_ok"] or _rodando["desde"]
    if alarme is not None:
        # o dia na marca: um aviso por dia enquanto durar
        alarme.registrar("copia_atrasada", {"dia": _dia(agora), "horas": ATRASO_HORAS}, repetir_apos=20 * 3600)
    logger.warning("Sem cópia do banco há %d horas.", (agora.timestamp() - base) // 3600)
    return True


def _uma_volta(banco, correio, para: str, senha: str, hora: int, alarme, agora: datetime) -> None:
    """Uma passada do laço: faz o que falta de hoje e avisa se está atrasado."""
    if precisa_fazer(banco, agora, hora):
        est = fazer_automatico(banco, correio, para, senha, agora, alarme)
        _rodando["falhou"] = not est.get("ok")
        if est.get("ok"):
            _rodando["ultimo_ok"] = agora.timestamp()
        logger.info("Backup automático: %s", "enviado" if est.get("ok") else est.get("erro"))
    if precisa_fazer(banco, agora, hora, "fotos"):
        est = fazer_fotos(banco, correio, para, senha, agora, alarme)
        logger.info("Cópia das fotos: %s", f"{est['fotos']} em {est['partes']} arquivo(s)" if est.get("ok") else est.get("erro"))
    _conferir_atraso(alarme, agora)


def iniciar(banco, correio, para: str, senha: str, hora: int = 3, intervalo: int = 600, alarme=None) -> dict:
    """Liga a cópia diária numa linha de execução separada. Grava em seguranca/backup/config
    se está ligada e, se não, o que falta (a tela do administrador mostra)."""
    falta = [n for n, v in (("o banco (FIREBASE_SECRET)", banco is not None and banco.ligado()),
                            ("o envio de e-mail (RESEND_API_KEY)", correio is not None and correio.ligado()),
                            ("o destinatário (BACKUP_EMAIL_PARA ou ALERTA_EMAIL_PARA)", bool(para)),
                            ("a senha do backup (BACKUP_SENHA)", bool(senha))) if not v]
    _rodando.update(ligado=not falta, motivo=("falta " + ", ".join(falta)) if falta else "",
                    ultimo_ok=0.0, desde=time.time(), falhou=False)
    if banco is not None and banco.ligado():
        try:
            banco.atualizar("seguranca/backup", {"config": {
                "ligado": not falta, "motivo": _rodando["motivo"], "hora": hora,
                "meio": correio.meio() if correio is not None else "",
                "para": _mascarar(para)}})
        except Exception as e:
            logger.warning("Configuração do backup não gravada: %s", type(e).__name__)
    if falta:
        logger.warning("Backup automático desligado: %s.", _rodando["motivo"])
        if alarme is not None:      # chega por e-mail se o envio e o destinatário já estiverem configurados
            alarme.registrar("copia_desligada", {"motivo": _rodando["motivo"]}, repetir_apos=20 * 3600)
        return dict(_rodando)

    def laco():
        # a última cópia boa, para o /status não dizer "aguardando" depois de cada reinício
        try:
            ult = banco.ler("seguranca/backup/auto") or {}
            if isinstance(ult, dict) and isinstance(ult.get("em"), (int, float)):
                _rodando["falhou"] = not ult.get("ok")
                if ult.get("ok"):
                    _rodando["ultimo_ok"] = ult["em"] / 1000
        except Exception as e:
            logger.warning("Última cópia não lida: %s", type(e).__name__)
        while True:
            try:
                _uma_volta(banco, correio, para, senha, hora, alarme, datetime.now(timezone.utc))
            except Exception as e:
                logger.warning("Laço do backup: %s", type(e).__name__)
            time.sleep(intervalo)

    threading.Thread(target=laco, daemon=True, name="backup").start()
    logger.info("Backup automático ligado (todo dia a partir das %sh de Brasília).", hora)
    return dict(_rodando)


def _mascarar(email: str) -> str:
    email = (email or "").strip()
    if "@" not in email:
        return ""
    nome, dom = email.split("@", 1)
    return (nome[:2] + "***@" + dom) if nome else ""
