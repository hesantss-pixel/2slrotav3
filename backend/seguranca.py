"""Proteções do servidor contra tentativas repetidas e alerta de algo estranho (12/12/2026).

1. Bloqueio de quem erra muito
   Cada resposta 401 (login inválido, token falso ou vencido, chave da API errada) conta uma
   falha para o IP que fez o pedido. Passou de LIMITE falhas em JANELA segundos, o IP fica
   BLOQUEIO segundos recebendo 429 em tudo (menos /health e /status). Uma pessoa de verdade não
   chega perto disso: a tela renova o token sozinha. Quem chega é robô testando senha ou chave.
   O login com e-mail e senha em si é conferido pelo Firebase, que já trava quem erra muito
   ("Muitas tentativas seguidas"); este bloqueio cobre o que chega ao servidor de rotas.
   Fica na memória do servidor (um processo só no Railway); reiniciar zera a contagem.

2. Eventos de segurança
   Gravados em seguranca/eventos/<AAAA-MM>/<chave> (as regras deixam só o administrador ler e
   ninguém gravar pela tela; o servidor grava com o segredo). Guarda 3 meses.
   - ip_bloqueado: um IP passou do limite de falhas.
   - copia_falhou, copia_atrasada, copia_desligada: a cópia diária do banco não saiu (backup.py).
   - copia_voltada: o administrador voltou os dados de uma empresa a partir de uma cópia (restauro.py).
   - admin_aparelho_novo: o administrador entrou de um navegador que o sistema não conhecia
     (cada navegador guarda um código aleatório; outro aparelho ou navegador limpo = código novo).
   Com ALERTA_EMAIL_PARA e o envio de e-mail configurado (correio.py: Resend, porque o Railway
   Hobby bloqueia SMTP), também manda e-mail (no máximo um por tipo de evento a cada 10 minutos).
"""
from __future__ import annotations

import hashlib
import logging
import re
import secrets
import threading
import time
from datetime import datetime, timezone

logger = logging.getLogger("seguranca")

LIMITE = 30          # falhas
JANELA = 600         # em 10 minutos
BLOQUEIO = 900       # bloqueia por 15 minutos
MESES_GUARDADOS = 3
LIVRES = ("/health", "/status")
APARELHO = re.compile(r"^[0-9a-f]{16,40}$")


class Vigia:
    """Conta falhas por IP e diz quem está bloqueado. Seguro para várias threads."""

    def __init__(self, limite: int = LIMITE, janela: int = JANELA, bloqueio: int = BLOQUEIO):
        self.limite, self.janela, self.bloqueio = limite, janela, bloqueio
        self._falhas: dict[str, list[float]] = {}
        self._ate: dict[str, float] = {}
        self._lock = threading.Lock()

    def bloqueado(self, ip: str, agora: float | None = None) -> int:
        """Segundos que faltam de bloqueio (0 = liberado)."""
        if not ip:
            return 0
        agora = time.time() if agora is None else agora
        with self._lock:
            fim = self._ate.get(ip, 0)
            if fim <= agora:
                self._ate.pop(ip, None)
                return 0
            return int(fim - agora) + 1

    def falhou(self, ip: str, agora: float | None = None) -> int:
        """Conta uma falha. Devolve o número de falhas na janela se o IP acabou de ser
        bloqueado (para avisar uma vez só); senão 0."""
        if not ip:
            return 0
        agora = time.time() if agora is None else agora
        with self._lock:
            if self._ate.get(ip, 0) > agora:
                return 0
            lista = [t for t in self._falhas.get(ip, []) if t > agora - self.janela]
            lista.append(agora)
            if len(lista) >= self.limite:
                self._ate[ip] = agora + self.bloqueio
                self._falhas.pop(ip, None)
                return len(lista)
            self._falhas[ip] = lista
            if len(self._falhas) > 20000:      # não deixa a memória crescer sem fim
                self._falhas.clear()
            return 0


def _mes_antes(agora: datetime, n: int) -> str:
    a, m = agora.year, agora.month - n
    while m <= 0:
        m += 12
        a -= 1
    return f"{a:04d}-{m:02d}"


class Alarme:
    """Grava eventos no banco e, se configurado, manda e-mail. Nunca derruba o pedido."""

    def __init__(self, banco, correio=None, email_para: str = ""):
        """correio: objeto com .ligado() e .enviar(para, assunto, texto) (correio.Correio)."""
        self.banco = banco
        self.correio, self.email_para = correio, (email_para or "").strip()
        self._ultimo_email: dict[str, float] = {}
        self._repetidos: dict[str, float] = {}
        self._lock = threading.Lock()

    def email_ligado(self) -> bool:
        return bool(self.correio is not None and self.correio.ligado() and self.email_para)

    def registrar(self, tipo: str, dados: dict, agora: datetime | None = None,
                  repetir_apos: int = 600, em_segundo_plano: bool = True) -> bool:
        """Grava o evento (e manda e-mail). O mesmo tipo com os mesmos dados não se repete antes
        de `repetir_apos` segundos. Devolve False se foi segurado por repetição."""
        agora = agora or datetime.now(timezone.utc)
        marca = tipo + "|" + "|".join(f"{k}={dados.get(k)}" for k in sorted(dados))
        ts = agora.timestamp()
        with self._lock:
            if self._repetidos.get(marca, 0) > ts:
                return False
            self._repetidos[marca] = ts + repetir_apos
            if len(self._repetidos) > 5000:
                self._repetidos.clear()
        if em_segundo_plano:
            threading.Thread(target=self._gravar, args=(tipo, dados, agora), daemon=True).start()
        else:
            self._gravar(tipo, dados, agora)
        return True

    def _gravar(self, tipo: str, dados: dict, agora: datetime) -> None:
        if self.banco is not None and self.banco.ligado():
            mes = agora.strftime("%Y-%m")
            # o sufixo aleatório evita que dois eventos no mesmo milissegundo se sobreponham
            chave = f"{int(agora.timestamp() * 1000)}-{re.sub(r'[^a-z_]', '', tipo)[:24]}-{secrets.token_hex(3)}"
            limpo = {k: (str(v)[:300] if not isinstance(v, (int, float, bool)) else v) for k, v in dados.items()}
            try:
                self.banco.atualizar(f"seguranca/eventos/{mes}", {chave: {"tipo": tipo, "em": {".sv": "timestamp"}, **limpo}})
                self.banco.atualizar("seguranca/eventos", {_mes_antes(agora, n): None for n in (MESES_GUARDADOS + 1, MESES_GUARDADOS + 2)})
            except Exception as e:  # banco fora do ar: o evento fica só no log
                logger.warning("Evento de segurança não gravado (%s): %s", tipo, type(e).__name__)
        logger.warning("Segurança: %s %s", tipo, {k: v for k, v in dados.items() if k != "ua"})
        self._email(tipo, dados, agora)

    def _email(self, tipo: str, dados: dict, agora: datetime) -> None:
        if not self.email_ligado():
            return
        ts = agora.timestamp()
        with self._lock:
            if self._ultimo_email.get(tipo, 0) > ts - 600:
                return
            self._ultimo_email[tipo] = ts
        enviou, motivo = self.correio.enviar(
            self.email_para, f"ROTAV3: alerta ({TITULOS.get(tipo, tipo)})" if tipo.startswith("copia_")
            else f"ROTAV3: alerta de segurança ({TITULOS.get(tipo, tipo)})",
            texto_evento(tipo, dados) + "\n\nVeja todos os eventos na página Acessos do sistema."
            + ("" if tipo.startswith("copia_") and tipo != "copia_voltada" else "\nSe foi você, não precisa fazer nada."))
        if not enviou:
            logger.warning("E-mail de alerta não enviado: %s", motivo)

    def aparelho_admin(self, aparelho: str, ip: str, ua: str, agora: datetime | None = None) -> bool:
        """Confere se o navegador do administrador já é conhecido; se não, guarda e avisa.
        Devolve True se era novo. Sem código válido não faz nada."""
        if not aparelho or not APARELHO.match(aparelho) or self.banco is None or not self.banco.ligado():
            return False
        chave = hashlib.sha256(aparelho.encode()).hexdigest()[:24]
        conhecido = self.banco.ler(f"seguranca/aparelhos_admin/{chave}")
        if conhecido:
            self.banco.atualizar(f"seguranca/aparelhos_admin/{chave}", {"visto": {".sv": "timestamp"}})
            return False
        self.banco.atualizar(f"seguranca/aparelhos_admin/{chave}", {
            "criado": {".sv": "timestamp"}, "visto": {".sv": "timestamp"}, "ua": (ua or "")[:300], "ip": ip})
        self.registrar("admin_aparelho_novo", {"ip": ip, "ua": (ua or "")[:300]}, agora=agora, repetir_apos=60)
        return True


TITULOS = {
    "ip_bloqueado": "IP bloqueado",
    "admin_aparelho_novo": "entrada do administrador num aparelho novo",
    "backup_baixado": "cópia do banco baixada",
    "copia_falhou": "a cópia do banco falhou",
    "copia_atrasada": "sem cópia do banco há mais de um dia",
    "copia_desligada": "a cópia diária do banco está desligada",
    "copia_voltada": "dados de uma empresa voltaram de uma cópia",
}


def texto_evento(tipo: str, d: dict) -> str:
    if tipo == "ip_bloqueado":
        return (f"O IP {d.get('ip', '?')} foi bloqueado por {int(d.get('minutos', 15))} minutos depois de "
                f"{d.get('falhas', '?')} tentativas com login ou chave inválidos em 10 minutos "
                f"(última: {d.get('caminho', '?')}).")
    if tipo == "backup_baixado":
        return (f"Alguém com a conta do administrador baixou a cópia do banco inteiro.\n"
                f"IP: {d.get('ip', '?')}\nNavegador: {d.get('ua', '?')}")
    if tipo == "copia_falhou":
        return (f"A cópia do banco de {d.get('dia', '?')} não saiu ({d.get('o_que', 'dados')}).\n"
                f"Motivo: {d.get('motivo', '?')}\n"
                "O servidor tenta de novo a cada hora. Enquanto isso, baixe uma cópia em Acessos → Cópia do banco.")
    if tipo == "copia_atrasada":
        return (f"O servidor está há {d.get('horas', '?')} horas sem conseguir fazer uma cópia do banco.\n"
                "Baixe uma cópia em Acessos → Cópia do banco e confira o servidor no Railway.")
    if tipo == "copia_desligada":
        return (f"A cópia diária do banco está desligada: {d.get('motivo', '?')}.\n"
                "Complete as variáveis no Railway. Enquanto faltar alguma, nenhuma cópia é feita.")
    if tipo == "copia_voltada":
        return (f"A conta do administrador voltou os dados da empresa {d.get('empresa', '?')} a partir de uma cópia "
                f"({d.get('pedidos', '?')} pedidos).\nIP: {d.get('ip', '?')}")
    if tipo == "admin_aparelho_novo":
        return (f"A conta do administrador entrou num navegador que o sistema não conhecia.\n"
                f"IP: {d.get('ip', '?')}\nNavegador: {d.get('ua', '?')}")
    return f"{tipo}: {d}"
