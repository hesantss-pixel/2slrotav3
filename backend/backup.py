"""Cópia do banco (backup) — 14/12/2026.

O plano grátis do Firebase (Spark) não tem backup automático. Este módulo faz a cópia:

- Sem as fotos do motorista (entregador/<token>/fotos e fotos_hod): são a parte pesada, ficam
  no banco só por uns dias e baixá-las todo dia gastaria a cota de download do plano grátis
  (10 GB por mês). Todo o resto vai: empresas, pedidos, rotas, acessos, aceites, registros.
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

PULAR = ("fotos", "fotos_hod")          # filhos de entregador/<token> que não entram
BRT = timezone(timedelta(hours=-3))     # Brasília (sem horário de verão desde 2019)
MAGICO = b"RV3B1"
ITERACOES = 310_000
TETO_EMAIL = 28 * 1024 * 1024           # 28 MB viram ~37 MB em base64: cabe no limite de 40 MB


def _seg(chave: str) -> str:
    return quote(str(chave), safe="")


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


def fazer_automatico(banco, correio, para: str, senha: str, agora: datetime | None = None) -> dict:
    """Uma cópia: lê, tranca, manda por e-mail e grava o estado. Devolve o estado gravado."""
    agora = agora or datetime.now(timezone.utc)
    dia = _dia(agora)
    estado = {"dia": dia, "em": {".sv": "timestamp"}, "ok": False}
    try:
        dados = copiar(banco)
        cru = para_json(dados)
        arq = trancar(cru, senha)
        estado.update({"bytes": len(arq), "bytes_json": len(cru), **resumo(dados)})
        if len(arq) > TETO_EMAIL:
            estado["erro"] = f"cópia de {len(arq) // 1048576} MB passa do limite do e-mail"
        else:
            texto = (f"Cópia do banco do ROTAV3 de {datetime.strptime(dia, '%Y-%m-%d').strftime('%d/%m/%Y')}, "
                     f"sem as fotos do motorista.\n\n"
                     f"Empresas: {estado['empresas']} · pedidos: {estado['pedidos']} · "
                     f"links de motorista: {estado['links_motorista']}.\n\n"
                     "O arquivo está trancado com a senha do backup (BACKUP_SENHA). Para abrir: no sistema, "
                     "página Acessos → Cópia do banco → Abrir cópia do e-mail.\n"
                     "Guarde as cópias dos últimos 30 dias e apague as mais antigas.")
            ok, motivo = correio.enviar(para, f"ROTAV3: cópia do banco de {dia}", texto,
                                        [(f"rotav3-backup-{dia}.rv3", arq)], chave_unica=f"rotav3-backup-{dia}")
            estado["ok"] = ok
            if not ok:
                estado["erro"] = motivo
    except Exception as e:   # banco fora do ar, etc.: fica registrado e tenta de novo mais tarde
        estado["erro"] = f"falhou ao copiar o banco ({type(e).__name__})"
        logger.warning("Backup automático falhou: %s", type(e).__name__)
    try:
        banco.atualizar("seguranca/backup", {"auto": estado})
    except Exception as e:
        logger.warning("Estado do backup não gravado: %s", type(e).__name__)
    return estado


def precisa_fazer(banco, agora: datetime, hora: int) -> bool:
    local = agora.astimezone(BRT)
    if local.hour < hora:
        return False
    try:
        ultimo = banco.ler("seguranca/backup/auto") or {}
    except Exception:
        return False
    if not isinstance(ultimo, dict) or ultimo.get("dia") != _dia(agora):
        return True
    # falhou hoje: tenta de novo, no máximo a cada hora
    if not ultimo.get("ok") and isinstance(ultimo.get("em"), (int, float)):
        return agora.timestamp() * 1000 - ultimo["em"] > 3600_000
    return False


_rodando = {"ligado": False, "motivo": ""}


def iniciar(banco, correio, para: str, senha: str, hora: int = 3, intervalo: int = 600) -> dict:
    """Liga a cópia diária numa linha de execução separada. Grava em seguranca/backup/config
    se está ligada e, se não, o que falta (a tela do administrador mostra)."""
    falta = [n for n, v in (("o banco (FIREBASE_SECRET)", banco is not None and banco.ligado()),
                            ("o envio de e-mail (RESEND_API_KEY)", correio is not None and correio.ligado()),
                            ("o destinatário (BACKUP_EMAIL_PARA ou ALERTA_EMAIL_PARA)", bool(para)),
                            ("a senha do backup (BACKUP_SENHA)", bool(senha))) if not v]
    _rodando.update(ligado=not falta, motivo=("falta " + ", ".join(falta)) if falta else "")
    if banco is not None and banco.ligado():
        try:
            banco.atualizar("seguranca/backup", {"config": {
                "ligado": not falta, "motivo": _rodando["motivo"], "hora": hora,
                "meio": correio.meio() if correio is not None else "",
                "para": _mascarar(para)}})
        except Exception as e:
            logger.warning("Configuração do backup não gravada: %s", type(e).__name__)
    if falta:
        logger.info("Backup automático desligado: %s.", _rodando["motivo"])
        return dict(_rodando)

    def laco():
        while True:
            try:
                agora = datetime.now(timezone.utc)
                if precisa_fazer(banco, agora, hora):
                    est = fazer_automatico(banco, correio, para, senha, agora)
                    logger.info("Backup automático: %s", "enviado" if est.get("ok") else est.get("erro"))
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
