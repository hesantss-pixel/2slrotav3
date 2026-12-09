"""Registros que a lei pede e que só o servidor pode gravar com confiança.

- Registro de acesso (Marco Civil da Internet, art. 15): data e hora do servidor, endereço de
  internet (IP) e navegador de cada entrada no sistema, guardados por 6 meses em
  registros_acesso/<AAAA-MM>/. Os meses mais antigos são apagados a cada gravação.
- IP do aceite: a tela grava o aceite do contrato e do termo em aceites/<uid>/<chave> (com a
  hora do servidor garantida pelas regras do banco). O navegador não sabe o próprio IP, então
  o servidor completa o registro com o IP visto na requisição. Só grava em registro do
  próprio usuário e que ainda não tem IP.

Nada aqui é lido pela tela: as regras do banco deixam registros_acesso só para o administrador.
"""
import re
import time
from datetime import datetime, timezone

CHAVE_ACEITE = re.compile(r"^(usuario|contrato)_[0-9A-Za-z-]{1,20}$")
MESES_GUARDADOS = 6


def ip_da_requisicao(headers: dict, cliente: str = "") -> tuple[str, str]:
    """(ip, x-forwarded-for bruto). O Railway passa o IP de quem acessou nos cabeçalhos."""
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    xff = h.get("x-forwarded-for", "")[:200]
    ip = (h.get("x-real-ip") or xff.split(",")[0] or cliente or "").strip()[:64]
    return ip, xff


def mes_antes(agora: datetime, n: int) -> str:
    a, m = agora.year, agora.month - n
    while m <= 0:
        m += 12
        a -= 1
    return f"{a:04d}-{m:02d}"


def registrar_acesso(banco, uid: str, papel: str, ip: str, xff: str, ua: str, agora: datetime | None = None) -> str:
    agora = agora or datetime.now(timezone.utc)
    mes = agora.strftime("%Y-%m")
    chave = f"{int(agora.timestamp() * 1000)}-{re.sub(r'[^A-Za-z0-9]', '', uid)[:12]}"
    banco.atualizar(f"registros_acesso/{mes}", {chave: {
        "uid": uid, "papel": papel, "em": {".sv": "timestamp"},
        "ip": ip, "xff": xff, "ua": (ua or "")[:300],
    }})
    # guarda o mês atual e os 6 anteriores; o 7º e o 8º para trás saem (null apaga no PATCH)
    banco.atualizar("registros_acesso", {mes_antes(agora, n): None for n in (MESES_GUARDADOS + 1, MESES_GUARDADOS + 2)})
    return f"{mes}/{chave}"


def completar_aceites(banco, uid: str, chaves: list, ip: str, xff: str, ua: str) -> int:
    """Põe o IP nos aceites do próprio usuário que ainda não têm. Devolve quantos completou."""
    feitos = 0
    for ch in list(chaves or [])[:4]:
        if not isinstance(ch, str) or not CHAVE_ACEITE.match(ch):
            raise ValueError("Chave de aceite inválida.")
        reg = banco.ler(f"aceites/{uid}/{ch}")
        if not isinstance(reg, dict) or reg.get("ip"):
            continue
        banco.atualizar(f"aceites/{uid}/{ch}", {
            "ip": ip, "xff": xff, "ua_servidor": (ua or "")[:300], "ip_em": {".sv": "timestamp"},
        })
        feitos += 1
    return feitos
