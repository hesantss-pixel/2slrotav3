"""Envio de e-mail do servidor (alertas de segurança e cópia diária do banco) — 14/12/2026.

O Railway no plano Hobby bloqueia SMTP (portas 25, 465 e 587): só o plano Pro libera. Por isso o
caminho principal é o Resend, que envia por HTTPS:

  RESEND_API_KEY   chave da API do Resend (re_...). Sem domínio verificado, o Resend só entrega
                   para o e-mail da própria conta do Resend, saindo de onboarding@resend.dev.
  RESEND_DE        remetente (opcional). Padrão: "ROTAV3 <onboarding@resend.dev>". Depois de
                   verificar rotav3.com.br no Resend, pode ser "ROTAV3 <alerta@rotav3.com.br>".

Sem RESEND_API_KEY, tenta SMTP com o Gmail da entrada automática (funciona no plano Pro).
Nada aqui levanta erro para quem chama: devolve (enviou, motivo).
"""
from __future__ import annotations

import base64
import logging
import smtplib
from email.message import EmailMessage

import requests

logger = logging.getLogger("correio")

RESEND_URL = "https://api.resend.com/emails"
LIMITE_RESEND = 40 * 1024 * 1024       # o Resend aceita 40 MB por e-mail, contando o base64 dos anexos


class Correio:
    def __init__(self, resend_chave: str = "", resend_de: str = "", smtp_usuario: str = "", smtp_senha: str = "",
                 smtp: str = "smtp.gmail.com", porta: int = 465, sessao=requests):
        self.resend_chave = (resend_chave or "").strip()
        self.resend_de = (resend_de or "").strip() or "ROTAV3 <onboarding@resend.dev>"
        self.smtp_usuario, self.smtp_senha = (smtp_usuario or "").strip(), smtp_senha or ""
        self.smtp, self.porta, self.s = smtp, porta, sessao

    def ligado(self) -> bool:
        return bool(self.resend_chave or (self.smtp_usuario and self.smtp_senha))

    def meio(self) -> str:
        return "resend" if self.resend_chave else ("smtp" if self.smtp_usuario and self.smtp_senha else "")

    def enviar(self, para: str, assunto: str, texto: str, anexos: list[tuple[str, bytes]] | None = None,
               chave_unica: str = "") -> tuple[bool, str]:
        """Manda um e-mail de texto com anexos [(nome, bytes)]. chave_unica evita mandar duas vezes
        o mesmo e-mail se o servidor reiniciar no meio (Idempotency-Key do Resend, vale 24 h)."""
        para = (para or "").strip()
        if not para:
            return False, "sem destinatário"
        anexos = anexos or []
        if self.resend_chave:
            tamanho = sum((len(b) + 2) // 3 * 4 for _, b in anexos) + len(texto.encode())
            if tamanho > LIMITE_RESEND:
                return False, "anexo grande demais para o e-mail"
            corpo = {"from": self.resend_de, "to": [para], "subject": assunto[:200], "text": texto}
            if anexos:
                corpo["attachments"] = [{"filename": n, "content": base64.b64encode(b).decode()} for n, b in anexos]
            cab = {"Authorization": f"Bearer {self.resend_chave}", "Content-Type": "application/json"}
            if chave_unica:
                cab["Idempotency-Key"] = chave_unica[:256]
            try:
                r = self.s.post(RESEND_URL, json=corpo, headers=cab, timeout=60)
            except requests.RequestException as e:
                return False, f"Resend fora do ar ({type(e).__name__})"
            if 200 <= r.status_code < 300:
                return True, "ok"
            try:
                corpo_erro = r.json() or {}
            except ValueError:
                corpo_erro = {}
            msg = str(corpo_erro.get("message", ""))[:200]
            # A mesma chave_unica com outro conteúdo: o e-mail deste dia JÁ saiu (o arquivo trancado
            # muda a cada vez, porque o sal é novo). Sem isto, um reinício logo depois do envio virava
            # um falso "a cópia falhou".
            if r.status_code == 409 and chave_unica and corpo_erro.get("name") == "invalid_idempotent_request":
                return True, "já enviado"
            return False, f"Resend recusou (HTTP {r.status_code}){': ' + msg if msg else ''}"
        if self.smtp_usuario and self.smtp_senha:
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = assunto[:200], self.smtp_usuario, para
            m.set_content(texto)
            for nome, b in anexos:
                m.add_attachment(b, maintype="application", subtype="octet-stream", filename=nome)
            try:
                with smtplib.SMTP_SSL(self.smtp, self.porta, timeout=20) as s:
                    s.login(self.smtp_usuario, self.smtp_senha)
                    s.send_message(m)
                return True, "ok"
            except Exception as e:   # no plano Hobby do Railway a conexão nem abre
                return False, f"SMTP falhou ({type(e).__name__}); no Railway Hobby o SMTP é bloqueado, use o Resend"
        return False, "envio de e-mail não configurado (falta RESEND_API_KEY)"
