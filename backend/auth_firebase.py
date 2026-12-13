"""
auth_firebase.py — confere o login (Firebase Authentication) em cada chamada.

Como funciona
-------------
A tela manda o token do usuário no cabeçalho `Authorization: Bearer <token>`.
O servidor pergunta ao próprio Firebase se esse token pode ler `acesso/<uid>`
(GET .../acesso/<uid>.json?auth=<token>):

  - token falso, vencido ou de outro projeto → o Firebase responde 401;
  - usuário sem liberação → o valor não existe (ou as regras negam: 403);
  - usuário liberado → `true` (acesso completo) ou `"demo"` (conta de demonstração:
    dados fictícios; só pode usar /solve e /chat, com limite de uso).

Assim uma única consulta confere a assinatura do token e a liberação do
usuário, sem precisar de chave secreta nem de bibliotecas extras. O resultado
fica guardado por alguns minutos para não consultar o Firebase a cada chamada.

Variáveis de ambiente
---------------------
FIREBASE_URL         URL do Realtime Database (padrão: projeto atual).
FIREBASE_PROJECT_ID  ID do projeto (padrão: slog-pedidos).
AUTH_REQUIRED        "0" desliga a conferência (só para testes locais).
ADMIN_EXIGE_2FA      "1" recusa o administrador que não entrou com o código de duas etapas
                     (ligue só depois de ativar as duas etapas na página Acessos).
"""

from __future__ import annotations

import base64
import json
import os
import time
import threading

import requests

FIREBASE_URL = os.getenv("FIREBASE_URL", "https://slog-pedidos-default-rtdb.firebaseio.com").rstrip("/")
PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "slog-pedidos")
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "1") != "0"
CACHE_SEGUNDOS = 300
ADMIN_UID = os.getenv("ADMIN_UID", "PGblgW7V26SJ6W8UYPFj3dqlDGm2")
ADMIN_EXIGE_2FA = os.getenv("ADMIN_EXIGE_2FA", "0") == "1"

_cache: dict[str, tuple[str, str, float]] = {}   # token -> (uid, papel, validade)
_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, mensagem: str, status: int = 401):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


def _claims_sem_verificar(token: str) -> dict:
    """Lê o conteúdo do token (sem conferir a assinatura — quem confere é o Firebase)."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception as e:  # token malformado
        raise AuthError("Sessão inválida. Saia e entre de novo.") from e


def verificar(authorization: str | None) -> str:
    """Retorna o uid do usuário com acesso COMPLETO ou levanta AuthError."""
    uid, papel = verificar_papel(authorization)
    if papel != "completo":
        raise AuthError("Esta função não está disponível na conta de demonstração.", 403)
    return uid


def verificar_papel(authorization: str | None) -> tuple[str, str]:
    """Retorna (uid, papel) do usuário liberado; papel é "completo" ou "demo"."""
    if not AUTH_REQUIRED:
        return "teste-local", "completo"
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError("Faça login para usar o sistema.")
    token = authorization[7:].strip()
    if not token:
        raise AuthError("Faça login para usar o sistema.")

    agora = time.time()
    with _lock:
        hit = _cache.get(token)
        if hit and hit[2] > agora:
            return hit[0], hit[1]

    claims = _claims_sem_verificar(token)
    uid = claims.get("user_id") or claims.get("sub")
    if not uid or claims.get("aud") != PROJECT_ID or claims.get("iss") != f"https://securetoken.google.com/{PROJECT_ID}":
        raise AuthError("Sessão inválida. Saia e entre de novo.")
    exp = float(claims.get("exp", 0))
    if exp <= agora:
        raise AuthError("Sua sessão expirou. Saia e entre de novo.")
    # Duas etapas do administrador: o token de quem entrou com o código traz
    # firebase.sign_in_second_factor = "totp" (e o Firebase confere a assinatura logo abaixo).
    if ADMIN_EXIGE_2FA and uid == ADMIN_UID and (claims.get("firebase") or {}).get("sign_in_second_factor") != "totp":
        raise AuthError("A conta do administrador precisa entrar com o código de duas etapas. Saia e entre de novo.", 403)

    try:
        r = requests.get(f"{FIREBASE_URL}/acesso/{uid}.json", params={"auth": token}, timeout=6)
    except requests.RequestException as e:
        raise AuthError("Não foi possível conferir o login agora. Tente de novo.", 503) from e

    if r.status_code == 401:
        raise AuthError("Sessão inválida. Saia e entre de novo.")
    if r.status_code == 403:
        raise AuthError("Este usuário ainda não foi liberado.", 403)
    if not r.ok:
        raise AuthError("Não foi possível conferir o login agora. Tente de novo.", 503)
    try:
        valor = r.json()
    except ValueError:
        valor = None
    validade = min(exp, agora + CACHE_SEGUNDOS)
    if valor is True:
        papel = "completo"
    elif valor == "demo":
        papel = "demo"
        # A demonstração vence em demos/<uid>/expira (milissegundos). O servidor confere
        # também, para que uma aba aberta ou uma chamada direta não continue depois do prazo.
        try:
            rd = requests.get(f"{FIREBASE_URL}/demos/{uid}/expira.json", params={"auth": token}, timeout=6)
            fim_ms = rd.json() if rd.ok else None
        except (requests.RequestException, ValueError) as e:
            raise AuthError("Não foi possível conferir o login agora. Tente de novo.", 503) from e
        if not rd.ok:
            raise AuthError("Não foi possível conferir o login agora. Tente de novo.", 503)
        if isinstance(fim_ms, (int, float)) and not isinstance(fim_ms, bool):
            if fim_ms / 1000 <= agora:
                raise AuthError("O seu acesso de demonstração terminou. Fale com a ROTAV3 para continuar.", 403)
            validade = min(validade, fim_ms / 1000)
    else:
        raise AuthError("Este usuário ainda não foi liberado.", 403)

    with _lock:
        if len(_cache) > 2000:
            _cache.clear()
        _cache[token] = (uid, papel, validade)
    return uid, papel


# ── Limite de uso da conta de demonstração ───────────────────────────────────
_uso: dict[str, list[float]] = {}


def limitar_demo(uid: str, acao: str, maximo: int, janela_s: int = 3600) -> None:
    """Levanta AuthError(429) se a conta de demonstração passou do limite."""
    agora = time.time()
    chave = f"{uid}:{acao}"
    with _lock:
        lista = [t for t in _uso.get(chave, []) if t > agora - janela_s]
        if len(lista) >= maximo:
            _uso[chave] = lista
            raise AuthError("Limite de uso da demonstração atingido. Tente de novo mais tarde.", 429)
        lista.append(agora)
        _uso[chave] = lista
        if len(_uso) > 5000:
            _uso.clear()
