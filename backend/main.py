"""
main.py — Servidor de rotas do ROTAV3 (FastAPI)
-----------------------------------------------
Endpoints (todos, menos /status, exigem login — ver auth_firebase.py):
  POST /solve       — Monta as rotas (OR-Tools VRP) a partir dos pedidos
  POST /avaliar     — Km, tempo e chegadas de uma rota na ordem ajustada à mão
  POST /chat        — Assistente de IA (com histórico por session_id)
  POST /upload-nf   — Lê notas fiscais (PDF, XML, XLSX, CSV)
  POST /sync        — Sincronização manual TOTVS → Firebase (opcional)
  GET  /status      — Verificação de funcionamento (público)
  GET  /pedidos     — Lista pedidos pendentes do Firebase
  GET  /integracao          — Entrada automática da empresa: e-mail, chave da API e recebimentos
  POST /integracao/gerar    — Gera a chave da API ou o endereço de e-mail da empresa
  POST /entrada/xml         — Recebe XML da NF-e (chave da API da empresa)
  POST /entrada/pedidos     — Recebe pedidos em JSON (chave da API da empresa)

Deploy: Railway.app (ver railway.toml)
Docs:   http://localhost:8000/docs  (Swagger automático do FastAPI)
"""

import os
import re
import logging
import platform
import uuid
from typing import Optional

import requests as req_lib
from fastapi import Depends, FastAPI, HTTPException, Header, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from vrp_solver   import solve_vrp, avaliar_sequencia, MAX_PARADAS_AVALIAR, conferir_motor, tracado_rota
from groq_agent import GroqChat as GeminiChat, consulta_unica, analisar_rotas_geradas, conferir_assistente
from nf_parser    import parse_many
import auth_firebase
import vrp_solver
import km_rastro
import encaixe
import registros
import seguranca
import correio
import backup
import restauro
import entrada
import entrada_email
import geocode_google

try:
    from totvs_sync import sincronizar
except Exception:
    def sincronizar():
        raise RuntimeError("Sync TOTVS indisponivel neste ambiente.")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


class _SemSegredo(logging.Filter):
    """Tira do log o segredo do banco e tokens. As chamadas ao Firebase levam ?auth=<segredo> na
    URL, e um erro de rede do requests repete a URL inteira na mensagem e no traceback."""
    _RE = re.compile(r"(auth=|Bearer\s+)[^&\s'\"]+")

    def filter(self, rec: logging.LogRecord) -> bool:
        try:
            msg = rec.getMessage()
        except Exception:
            return True
        limpo = self._RE.sub(r"\1***", msg)
        if limpo != msg:
            rec.msg, rec.args = limpo, ()
        if rec.exc_info and not rec.exc_text:
            rec.exc_text = self._RE.sub(r"\1***", logging.Formatter().formatException(rec.exc_info))
        return True


def _proteger_logs() -> None:
    filtro = _SemSegredo()
    for nome in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(nome)
        lg.addFilter(filtro)
        for h in lg.handlers:
            h.addFilter(filtro)


_proteger_logs()

# Segredos que podem aparecer dentro de mensagens de erro: a chave do banco vai na URL
# (?auth=...), e o requests repete a URL inteira quando a conexão falha.
_SEGREDOS = ("FIREBASE_SECRET", "ENSAIO_FIREBASE_SECRET", "GROQ_API_KEY", "ENTRADA_EMAIL_SENHA", "TOTVS_PASSWORD", "RESEND_API_KEY", "BACKUP_SENHA")


def sem_segredo(texto: str) -> str:
    """Troca por *** qualquer segredo das variáveis de ambiente que apareça no texto."""
    texto = str(texto)
    for nome in _SEGREDOS:
        v = os.getenv(nome, "")
        if len(v) >= 6 and v in texto:
            texto = texto.replace(v, "***")
    return texto


class _FiltroSegredo(logging.Filter):
    """Vale para todo log que passa pela saída principal (este arquivo e os módulos)."""
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        limpo = sem_segredo(msg)
        if limpo != msg:
            record.msg, record.args = limpo, ()
        if record.exc_info:
            import traceback
            record.exc_text = sem_segredo("".join(traceback.format_exception(*record.exc_info)).rstrip())
            record.exc_info = None
        return True


# saída principal e a do uvicorn (que registra os erros não tratados com traceback)
for _nome in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
    for _h in logging.getLogger(_nome).handlers:
        _h.addFilter(_FiltroSegredo())

# ── App ───────────────────────────────────────────────────────────────────────

# Versão do servidor. Aparece em /status junto com o commit publicado.
VERSAO = "3.12.0"

app = FastAPI(
    title="ROTAV3 — Servidor de rotas",
    description="Roteirização (OR-Tools VRP), assistente de IA e leitura de notas fiscais",
    version=VERSAO,
    docs_url="/docs" if os.getenv("DOCS_PUBLICAS", "0") == "1" else None,
    redoc_url=None,
)

# CORS — de onde a tela pode chamar este servidor (separe por vírgula)

ALLOWED_ORIGINS = [o.strip() for o in os.getenv(
    "ALLOWED_ORIGINS",
    "https://hesantss-pixel.github.io,https://app.rotav3.com.br"
).split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,          # o login vai no cabeçalho Authorization, não em cookie
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# Tamanho máximo do pedido: arquivos têm limite próprio (60 MB); o resto é JSON e não passa de 8 MB.
MAX_CORPO_ARQUIVOS = 64 * 1024 * 1024
MAX_CORPO_JSON = 8 * 1024 * 1024
ROTAS_COM_ARQUIVO = ("/upload-nf", "/entrada/xml", "/backup/conferir", "/backup/voltar")


# Bloqueio de quem erra muito (seguranca.py): 30 respostas 401 de um IP em 10 minutos
# bloqueiam esse IP por 15 minutos. /health e /status ficam sempre livres.
VIGIA = seguranca.Vigia()


def _cabecalhos(resp, caminho: str = ""):
    """Cabeçalhos de segurança em toda resposta do servidor (JSON; não há páginas aqui)."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Cache-Control", "no-store")
    # só HTTPS por 1 ano (o Railway já serve em HTTPS; isto impede o navegador de tentar HTTP)
    resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
    resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if not caminho.startswith(("/docs", "/openapi")):   # a página /docs (quando ligada) precisa de scripts
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    return resp


@app.middleware("http")
async def _limites_e_cabecalhos(request: Request, call_next):
    from fastapi.responses import JSONResponse
    caminho = request.url.path
    try:
        tam = int(request.headers.get("content-length") or 0)
    except ValueError:
        tam = 0
    teto = MAX_CORPO_ARQUIVOS if caminho in ROTAS_COM_ARQUIVO else MAX_CORPO_JSON
    if tam > teto:
        return _cabecalhos(JSONResponse({"detail": "Envio grande demais."}, status_code=413), caminho)
    ip = ""
    if caminho not in seguranca.LIVRES:
        cliente = getattr(request, "client", None)
        ip, _ = registros.ip_da_requisicao(dict(request.headers), cliente.host if cliente else "")
        falta = VIGIA.bloqueado(ip)
        if falta:
            r = JSONResponse({"detail": "Muitas tentativas com login inválido. Espere alguns minutos e tente de novo."},
                             status_code=429)
            r.headers["Retry-After"] = str(falta)
            return _cabecalhos(r, caminho)
    resp = await call_next(request)
    if ip and resp.status_code == 401:
        falhas = VIGIA.falhou(ip)
        if falhas:
            ALARME.registrar("ip_bloqueado", {
                "ip": ip, "falhas": falhas, "minutos": VIGIA.bloqueio // 60, "caminho": caminho[:80],
                "ua": request.headers.get("user-agent", "")[:300]})
    return _cabecalhos(resp, caminho)

# ── Firebase helpers ──────────────────────────────────────────────────────────

FIREBASE_URL    = os.getenv("FIREBASE_URL", "https://slog-pedidos-default-rtdb.firebaseio.com")
FIREBASE_SECRET = os.getenv("FIREBASE_SECRET", "")
# Cada empresa tem os seus dados em empresas/<id>/. As rotas antigas do servidor
# (/pedidos, /upload-nf, /sync) atendem só a operação do administrador.
ADMIN_UID        = os.getenv("ADMIN_UID", "PGblgW7V26SJ6W8UYPFj3dqlDGm2")
EMPRESA_PRINCIPAL = os.getenv("EMPRESA_PRINCIPAL", "principal")

def _fb(path: str) -> str:
    return f"{FIREBASE_URL}/empresas/{EMPRESA_PRINCIPAL}/{path}.json?auth={FIREBASE_SECRET}"

def _carregar_pedidos_firebase() -> list[dict]:
    resp = req_lib.get(_fb("pedidos_rota"), timeout=10)
    if not resp.ok or not resp.json():
        return []
    data = resp.json()
    return list(data.values()) if isinstance(data, dict) else []

def _salvar_rota_firebase(payload: dict) -> bool:
    r = req_lib.post(_fb("rotas"), json=payload, timeout=10)
    return r.ok

_STATUS_FINAIS = {"despachado", "entregue", "confirmado"}

def _salvar_pedido_firebase(pedido: dict) -> str:
    """
    Upsert idempotente por NF em pedidos_rota/<nf>.
    - Se a NF já existe com status em {despachado, entregue, confirmado}:
      não sobrescreve (preserva o histórico).
    - Se existe como 'pendente' ou é novo: grava.
    Retorna: 'novo', 'atualizado', 'preservado' ou 'erro'.
    """
    nf = str(pedido.get("nf", "")).strip()
    # o número vira parte do endereço no banco: só letras, números, _ e - (nada de / ? & ou ..)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", nf):
        return "erro"
    try:
        atual = req_lib.get(_fb(f"pedidos_rota/{nf}"), timeout=5)
        existente = atual.json() if atual.ok else None
        if isinstance(existente, dict):
            if existente.get("status") in _STATUS_FINAIS:
                return "preservado"
            r = req_lib.put(_fb(f"pedidos_rota/{nf}"), json=pedido, timeout=10)
            return "atualizado" if r.ok else "erro"
        r = req_lib.put(_fb(f"pedidos_rota/{nf}"), json=pedido, timeout=10)
        return "novo" if r.ok else "erro"
    except Exception as e:
        logger.warning("Firebase upsert falhou nf=%s: %s", nf, e)
        return "erro"

def _tem_segredo() -> bool:
    return bool(FIREBASE_SECRET)


# ── Entrada automática de pedidos (e-mail e API) ─────────────────────────────

BANCO = entrada.Banco(FIREBASE_URL, FIREBASE_SECRET)
EMAIL_USUARIO = os.getenv("ENTRADA_EMAIL_USUARIO", "").strip().lower()
EMAIL_SENHA = os.getenv("ENTRADA_EMAIL_SENHA", "").replace(" ", "")
EMAIL_IMAP = os.getenv("ENTRADA_EMAIL_IMAP", "imap.gmail.com").strip()
EMAIL_INTERVALO = int(os.getenv("ENTRADA_EMAIL_INTERVALO", "60") or 60)
MAX_ENTRADA_BYTES = 20 * 1024 * 1024
# E-mail do servidor (correio.py): Resend por HTTPS (RESEND_API_KEY), porque o Railway Hobby
# bloqueia SMTP; sem ele, tenta o Gmail da entrada automática por SMTP (só no plano Pro).
CORREIO = correio.Correio(os.getenv("RESEND_API_KEY", ""), os.getenv("RESEND_DE", ""), EMAIL_USUARIO, EMAIL_SENHA)
ALERTA_PARA = os.getenv("ALERTA_EMAIL_PARA", "").strip()
# Alerta de algo estranho (seguranca.py): grava em seguranca/eventos e, com ALERTA_EMAIL_PARA, manda e-mail.
ALARME = seguranca.Alarme(BANCO, CORREIO, ALERTA_PARA)


def exigir_chave_api(authorization: Optional[str] = Header(None)) -> str:
    """Entrada por API: 'Authorization: Bearer rv3_...' -> empresa dona da chave."""
    if not BANCO.ligado():
        raise HTTPException(status_code=503, detail="Entrada automática ainda não configurada no servidor.")
    a = authorization or ""
    chave = a[7:].strip() if a[:7].lower() == "bearer " else ""
    try:
        eid = entrada.eid_da_chave(BANCO, chave) if chave else None
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")
    if not eid:
        raise HTTPException(status_code=401, detail="Chave da API inválida ou trocada.")
    if not entrada.limitar(eid):
        raise HTTPException(status_code=429, detail="Limite de 600 envios por hora atingido.")
    return eid


def exigir_empresa(authorization: Optional[str] = Header(None)) -> str:
    """Usuário com acesso completo -> id da empresa dele (para gerar chave e endereço)."""
    uid = exigir_login(authorization)
    if not BANCO.ligado():
        raise HTTPException(status_code=503, detail="Entrada automática ainda não configurada no servidor.")
    try:
        eid = entrada.eid_do_usuario(BANCO, uid, ADMIN_UID, EMPRESA_PRINCIPAL)
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")
    if not eid:
        raise HTTPException(status_code=403, detail="Usuário sem empresa cadastrada.")
    return eid


BACKUP_SENHA = os.getenv("BACKUP_SENHA", "")


def _banco_da_copia(banco=None):
    """A cópia lê e a restauração grava uma empresa inteira de uma vez: espera mais que o normal."""
    b = banco or BANCO
    return b.com_tempo(60, 180) if hasattr(b, "com_tempo") else b


def _banco_de_ensaio():
    """Projeto Firebase de teste (vazio) para o ensaio de restauração. Nunca o de produção (restauro.py confere)."""
    return entrada.Banco(os.getenv("ENSAIO_FIREBASE_URL", "").strip(), os.getenv("ENSAIO_FIREBASE_SECRET", "").strip())


@app.on_event("startup")
def _ligar_backup():
    """Cópia diária do banco por e-mail, trancada com BACKUP_SENHA (backup.py)."""
    try:
        hora = min(23, max(0, int(os.getenv("BACKUP_HORA", "3") or 3)))
    except ValueError:
        hora = 3
    backup.iniciar(_banco_da_copia(), CORREIO, os.getenv("BACKUP_EMAIL_PARA", "").strip() or ALERTA_PARA,
                   BACKUP_SENHA, hora, alarme=ALARME)


@app.on_event("startup")
def _ligar_entrada_email():
    if entrada_email.iniciar(EMAIL_USUARIO, EMAIL_SENHA, EMAIL_IMAP, BANCO, EMAIL_INTERVALO):
        logger.info("Entrada por e-mail ligada (%s, a cada %ss).", EMAIL_USUARIO, EMAIL_INTERVALO)
    else:
        logger.info("Entrada por e-mail desligada (falta ENTRADA_EMAIL_USUARIO/SENHA ou FIREBASE_SECRET).")


def exigir_login(authorization: Optional[str] = Header(None)) -> str:
    """Dependência dos endpoints protegidos: devolve o uid do usuário com acesso completo."""
    try:
        return auth_firebase.verificar(authorization)
    except auth_firebase.AuthError as e:
        raise HTTPException(status_code=e.status, detail=e.mensagem)


def exigir_admin(authorization: Optional[str] = Header(None)) -> str:
    """Rotas que leem ou gravam o banco direto: só o administrador (dados da empresa principal)."""
    uid = exigir_login(authorization)
    if auth_firebase.AUTH_REQUIRED and uid != ADMIN_UID:
        raise HTTPException(status_code=403, detail="Disponível só para o administrador.")
    return uid


def exigir_login_ou_demo(authorization: Optional[str] = Header(None)) -> tuple[str, str]:
    """Como exigir_login, mas aceita também a conta de demonstração (dados fictícios).
    Só para /solve, /avaliar e /chat, que não leem nem gravam o banco quando a tela manda os pedidos."""
    try:
        return auth_firebase.verificar_papel(authorization)
    except auth_firebase.AuthError as e:
        raise HTTPException(status_code=e.status, detail=e.mensagem)


def _limite_demo(quem: tuple[str, str], acao: str, maximo: int, janela_s: int = 3600) -> None:
    uid, papel = quem
    if papel != "demo":
        return
    try:
        auth_firebase.limitar_demo(uid, acao, maximo, janela_s)
    except auth_firebase.AuthError as e:
        raise HTTPException(status_code=e.status, detail=e.mensagem)


def _limite_conta(quem: tuple[str, str], acao: str, maximo: int, janela_s: int = 3600) -> None:
    """Teto por usuário também para contas completas: uma senha vazada ou um script não
    esgota sozinho a cota do assistente nem a do Google, que é de todos os clientes."""
    uid, papel = quem
    if papel == "demo":
        return
    try:
        auth_firebase.limitar_demo(uid, "conta:" + acao, maximo, janela_s)
    except auth_firebase.AuthError:
        raise HTTPException(status_code=429, detail="Muitos pedidos seguidos. Espere alguns minutos e tente de novo.")


class Deposito(BaseModel):
    lat:  float = Field(..., ge=-90, le=90)
    lng:  float = Field(..., ge=-180, le=180)
    nome: str = Field("Centro de distribuição", max_length=120)


# ── Chaves de sessão chat (em memória; escala horizontal requer Redis) ────────

_sessions: dict[str, GeminiChat] = {}

def _get_session(sid: str) -> GeminiChat:
    if sid not in _sessions:
        _sessions[sid] = GeminiChat()
        # Limpa sessões antigas se passar de 500 (proteção simples)
        if len(_sessions) > 500:
            oldest = list(_sessions.keys())[0]
            del _sessions[oldest]
    return _sessions[sid]

# ── Schemas Pydantic ──────────────────────────────────────────────────────────

class Veiculo(BaseModel):
    id:     str = Field(..., max_length=80)
    nome:   str = Field(..., max_length=120)
    capKg:  float = Field(..., ge=0, le=100000)
    capM3:  Optional[float] = Field(None, ge=0, le=200)   # volume útil do baú (m³); sem ele o volume não limita
    maxPed: int = Field(10, ge=0, le=5000)
    # frota do dia: custo de usar o veículo (segundos de rota) e comprimento do baú por dentro (cm)
    custoFixo: int = Field(0, ge=0, le=100000)
    compCm:    Optional[float] = Field(None, ge=0, le=5000)

class SolveRequest(BaseModel):
    """
    Aceita dois formatos:
      Novo:     {veiculos:[{id,nome,capKg,maxPed}], time_limit_s?, pedidos?}
      Legado:   {pedidos:[...], capacidade_kg:float, max_paradas:int, veiculo?:str}
    O legado é convertido internamente em um Veiculo único.
    """
    model_config = {"extra": "ignore"}

    veiculos:     Optional[list[Veiculo]] = Field(None, max_length=40)
    time_limit_s: int = Field(30, ge=1, le=60)        # a tela manda 30 (ou 10); mais que isso prende o servidor
    pedidos:      Optional[list[dict]] = Field(None, max_length=10000)
    deposito:     Optional[Deposito] = None
    # Hora de saída do CD em minutos desde a meia-noite (ex.: 420 = 07:00).
    # Com ela, os pedidos com janela_ini/janela_fim respeitam o horário.
    hora_saida:   Optional[int] = Field(None, ge=0, le=2880)
    volta:        bool = False   # True = a rota volta ao CD no fim
    fator_tempo:  float = Field(1.0, ge=0.5, le=3.0)   # calibração: tempo real ÷ planejado
    analise:      bool = True   # texto da IA sobre as rotas; a tela não usa e manda False (mais rápido)

    # Campos legado (frontend antigo)
    capacidade_kg: Optional[float] = Field(None, ge=0, le=100000)
    max_paradas:   Optional[int]   = Field(None, ge=0, le=5000)
    veiculo:       Optional[str]   = Field(None, max_length=120)

    def frota(self) -> list[Veiculo]:
        if self.veiculos:
            return self.veiculos
        if self.capacidade_kg is not None:
            return [Veiculo(
                id     = "v1",
                nome   = self.veiculo or "Veículo",
                capKg  = float(self.capacidade_kg),
                maxPed = int(self.max_paradas or 10),
            )]
        raise HTTPException(
            status_code=422,
            detail="Envie 'veiculos:[...]' ou 'capacidade_kg' + 'max_paradas'.",
        )

class ChatRequest(BaseModel):
    mensagem:   str = Field(..., max_length=2000)
    session_id: str = Field("", max_length=100)
    # Contexto opcional para atualizar o agente antes de responder
    rotas:      Optional[list[dict]] = Field(None, max_length=60)
    veiculo:    Optional[str] = Field(None, max_length=80)
    cap_kg:     Optional[int] = Field(None, ge=0, le=100000)
    pedidos:    Optional[list[dict]] = Field(None, max_length=5000)

class SyncRequest(BaseModel):
    # Corpo vazio — apenas POST para disparar
    pass

class AvaliarRequest(BaseModel):
    """Rota na ordem escolhida pelo usuário: cada pedido com lat/lng e, se tiver,
    janela_ini/janela_fim em minutos desde a meia-noite."""
    model_config = {"extra": "ignore"}
    pedidos:    list[dict] = Field(..., max_length=1000)   # a rota tem até MAX_PARADAS_AVALIAR (conferido abaixo)
    deposito:   Optional[Deposito] = None
    hora_saida: Optional[int] = Field(None, ge=0, le=2880)
    volta:      bool = False
    fator_tempo: float = Field(1.0, ge=0.5, le=3.0)


class SugerirColetaRequest(BaseModel):
    """Coleta nova e os veículos em rota (posição atual, carga a bordo e paradas que faltam)."""
    model_config = {"extra": "ignore"}
    coleta:      dict
    veiculos:    list[dict] = Field(default_factory=list, max_length=200)
    fator_tempo: float = Field(1.0, ge=0.5, le=3.0)


class KmRastroRequest(BaseModel):
    """Rastro do GPS do motorista: [{lat, lng, t (ms), acc (m)}]."""
    model_config = {"extra": "ignore"}
    pontos: list[dict] = Field(..., max_length=20000)


class TracadoRequest(BaseModel):
    """Pontos na ordem da rota, saindo do centro de distribuição (e voltando, se a rota volta)."""
    model_config = {"extra": "ignore"}
    pontos: list[dict] = Field(..., max_length=1000)

# ── Endpoints ─────────────────────────────────────────────────────────────────

_componentes: dict | None = None


def componentes() -> dict:
    """Confere uma vez se as bibliotecas pesadas carregam de verdade nesta instalação."""
    global _componentes
    if _componentes is None:
        try:
            import openpyxl  # noqa: F401
            import pdfplumber  # noqa: F401
            nf = "ok"
        except Exception:
            logger.exception("Leitura de NF (pdfplumber/openpyxl) não carregou")
            nf = "falhou"
        _componentes = {"motor_de_rotas": "ok" if conferir_motor() else "falhou",
                        "assistente": conferir_assistente(),
                        "leitura_de_nf": nf}
    return _componentes


def _ip(request: Request) -> str:
    cliente = getattr(request, "client", None)
    return registros.ip_da_requisicao(dict(request.headers), cliente.host if cliente else "")[0]


@app.get("/backup")
def baixar_backup(request: Request, uid: str = Depends(exigir_admin)):
    """Cópia do banco agora (sem as fotos do motorista), em .json para importar no console do
    Firebase. Só o administrador; cada download vira um alerta de segurança."""
    from fastapi.responses import Response
    _limite_conta((uid, "completo"), "backup", 10)
    if not BANCO.ligado():
        raise HTTPException(status_code=503, detail="Cópia indisponível: o servidor está sem o acesso ao banco.")
    try:
        dados = backup.copiar(_banco_da_copia())
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")
    corpo = backup.para_json(dados)
    ip = _ip(request)
    try:
        BANCO.atualizar("seguranca/backup", {"manual": {"em": {".sv": "timestamp"}, "bytes": len(corpo), "ip": ip}})
    except entrada.ErroBanco:
        pass
    ALARME.registrar("backup_baixado", {"ip": ip, "ua": request.headers.get("user-agent", "")[:300]}, repetir_apos=60)
    from datetime import datetime, timezone
    dia = backup._dia(datetime.now(timezone.utc))
    return Response(content=corpo, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="rotav3-backup-{dia}.json"'})


# ── Voltar uma cópia (restauro.py) ────────────────────────────────────────────

MAX_COPIA_BYTES = 60 * 1024 * 1024


def _abrir_copia(arquivo, senha: Optional[str]) -> tuple[str, dict]:
    """O .rv3 enviado, aberto com a senha do servidor ou com a digitada (cópia de antes de trocar a senha)."""
    if not BANCO.ligado():
        raise HTTPException(status_code=503, detail="O servidor está sem o acesso ao banco (FIREBASE_SECRET).")
    corpo = arquivo.file.read(MAX_COPIA_BYTES + 1)
    if len(corpo) > MAX_COPIA_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo grande demais.")
    try:
        return restauro.abrir(corpo, [BACKUP_SENHA, senha or ""])
    except restauro.ErroRestauro as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/backup/conferir")
def conferir_copia(arquivo: UploadFile = File(...), senha: Optional[str] = Form(None, max_length=200),
                   uid: str = Depends(exigir_admin)):
    """O que tem dentro de um .rv3, ao lado do que está no banco agora. Não grava nada."""
    _limite_conta((uid, "completo"), "backup_conferir", 30)
    tipo, dados = _abrir_copia(arquivo, senha)
    if tipo == "fotos":
        links = backup.filhos(dados.get("entregador"))
        return {"tipo": tipo, "dia": str(dados.get("dia") or "")[:10], "links": len(links),
                "fotos": sum(len(backup.filhos(v.get(t))) for v in links.values() if isinstance(v, dict) for t in backup.PULAR)}
    try:
        return {"tipo": tipo, "empresas": restauro.resumo_empresas(_banco_da_copia(), dados)}
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")


@app.get("/backup/empresa")
def baixar_empresa(eid: str, uid: str = Depends(exigir_admin)):
    """Uma empresa como está agora, trancada (.rv3). A tela baixa isto antes de voltar uma cópia:
    é o caminho de volta se a cópia escolhida for a errada."""
    from datetime import datetime, timezone
    from fastapi.responses import Response
    _limite_conta((uid, "completo"), "backup_empresa", 30)
    if not BANCO.ligado() or not BACKUP_SENHA:
        raise HTTPException(status_code=503, detail="Falta FIREBASE_SECRET ou BACKUP_SENHA no servidor.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", eid or ""):
        raise HTTPException(status_code=422, detail="Empresa inválida.")
    try:
        dados = restauro.copia_da_empresa(_banco_da_copia(), eid)
    except restauro.ErroRestauro as e:
        raise HTTPException(status_code=404, detail=str(e))
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")
    agora = datetime.now(timezone.utc).astimezone(backup.BRT).strftime("%Y-%m-%d-%Hh%M")
    return Response(content=backup.trancar(backup.para_json(dados), BACKUP_SENHA), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="rotav3-antes-{eid}-{agora}.rv3"'})


@app.post("/backup/voltar")
def voltar_copia(request: Request, arquivo: UploadFile = File(...), empresa: Optional[str] = Form(None, max_length=80),
                 confirmo: str = Form("", max_length=80), senha: Optional[str] = Form(None, max_length=200),
                 uid: str = Depends(exigir_admin)):
    """Volta uma empresa (cópia dos dados) ou as fotos que faltam (cópia das fotos). `confirmo` repete o
    id da empresa: sem ele nada é trocado."""
    _limite_conta((uid, "completo"), "backup_voltar", 10)
    tipo, dados = _abrir_copia(arquivo, senha)
    banco = _banco_da_copia()
    try:
        if tipo == "fotos":
            return {"tipo": tipo, **restauro.voltar_fotos(banco, dados)}
        if not empresa or confirmo != empresa:
            raise HTTPException(status_code=422, detail="Confirme qual empresa deve voltar.")
        r = restauro.voltar_empresa(banco, dados, empresa)
    except restauro.ErroRestauro as e:
        raise HTTPException(status_code=422, detail=str(e))
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="O banco não respondeu. Confira a empresa antes de tentar de novo.")
    ALARME.registrar("copia_voltada", {"empresa": r["nome"], "eid": empresa, "pedidos": r["pedidos"], "ip": _ip(request)},
                     repetir_apos=1)
    return {"tipo": tipo, **r}


@app.post("/backup/ensaio")
def ensaiar_restauracao(uid: str = Depends(exigir_admin)):
    """Ensaio completo no projeto Firebase de teste. Roda em segundo plano; o resultado fica em
    seguranca/backup/ensaio e a página Acessos mostra."""
    _limite_conta((uid, "completo"), "backup_ensaio", 5)
    if not BANCO.ligado():
        raise HTTPException(status_code=503, detail="O servidor está sem o acesso ao banco (FIREBASE_SECRET).")
    destino = _banco_de_ensaio()
    if not destino.ligado():
        raise HTTPException(status_code=503, detail="Falta o projeto de teste no servidor (ENSAIO_FIREBASE_URL e ENSAIO_FIREBASE_SECRET).")
    if not restauro.ensaiar_em_segundo_plano(_banco_da_copia(), _banco_da_copia(destino), BACKUP_SENHA):
        raise HTTPException(status_code=409, detail="Já tem um ensaio rodando.")
    return {"iniciado": True}


@app.get("/status")
def status():
    """Verificação de funcionamento (pública, sem dados da operação)."""
    return {
        "status": "online",
        "versao": VERSAO,
        "codigo": (os.getenv("RAILWAY_GIT_COMMIT_SHA") or "")[:7] or "local",
        # só major.minor: é o que decide se as bibliotecas instalam, e não ajuda ninguém
        # a atacar o servidor
        "python": ".".join(platform.python_version_tuple()[:2]),
        "login": "obrigatório" if auth_firebase.AUTH_REQUIRED else "desligado (teste local)",
        "entrada_automatica": {"api": BANCO.ligado(), "email": bool(entrada_email.estado["ligado"])},
        # cópia diária do banco: "em dia", "falhou", "atrasada", "desligada" ou "aguardando a primeira"
        "copia_do_banco": backup.situacao(),
        # só diz se a chave existe (GOOGLE_GEOCODING_KEY), nunca a chave
        "geocodificacao_google": geocode_google.estado(),
        "componentes": componentes(),
    }


@app.get("/health")
def health():
    """O Railway chama isto antes de pôr um deploy novo no ar (healthcheckPath).

    Não toca em banco nem em serviço externo. Confere se o motor de rotas, o SDK do
    assistente e a leitura de NF carregam nesta instalação: se uma atualização de
    biblioteca quebrar algum, responde 503 e o Railway mantém o deploy anterior no ar."""
    falhas = [k for k, v in componentes().items() if v == "falhou"]
    if falhas:
        raise HTTPException(status_code=503, detail={"falhou": falhas})
    return {"ok": True}


@app.get("/pedidos")
def listar_pedidos(uid: str = Depends(exigir_admin)):
    """Retorna pedidos pendentes do Firebase."""
    try:
        pedidos = _carregar_pedidos_firebase()
        pendentes = [p for p in pedidos if p.get("status") == "pendente"]
        return {"total": len(pendentes), "pedidos": pendentes}
    except Exception as e:
        logger.exception("Erro no /pedidos: %s", e)
        raise HTTPException(status_code=500, detail="não deu para ler os pedidos do banco agora")


@app.post("/solve")
def solve(body: SolveRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """
    Executa OR-Tools VRP.

    Fluxo:
    1. Carrega pedidos do Firebase (ou usa body.pedidos se fornecidos)
    2. Roda VRP solver
    3. Salva rotas no Firebase
    4. Gera análise automática com Gemini
    5. Retorna rotas + análise
    """
    _limite_demo(quem, "solve", 30)
    _limite_conta(quem, "solve", 300)
    demo = quem[1] == "demo"
    if demo and not body.pedidos:
        raise HTTPException(status_code=422, detail="Na conta de demonstração, envie os pedidos.")
    try:
        # 1. Frota (aceita formato novo e legado)
        frota = body.frota()
        if demo:
            body.time_limit_s = min(body.time_limit_s, 10)

        # 2. Pedidos — inclui tudo que NÃO foi despachado/entregue/confirmado.
        # /solve é apenas PREVIEW; a "consumação" da NF acontece só quando o
        # frontend chama confirmarRotaD() e grava status=despachado.
        # A tela sempre manda os pedidos da empresa de quem está logado. Buscar no
        # banco só vale para o administrador (empresa principal).
        if body.pedidos:
            pedidos = body.pedidos
        elif quem[0] == ADMIN_UID or not auth_firebase.AUTH_REQUIRED:
            pedidos = _carregar_pedidos_firebase()
        else:
            raise HTTPException(status_code=422, detail="Envie os pedidos da roteirização.")
        pendentes = [p for p in pedidos if p.get("status", "pendente") not in _STATUS_FINAIS]

        if not pendentes:
            return {
                "routes": [], "rotas": [],
                "analise_ia": "Nenhum pedido pendente encontrado.",
                "nao_alocados": [],
            }

        # 3. Solver
        veiculos_dict = [v.model_dump() for v in frota]
        deposito = body.deposito.model_dump() if body.deposito else None
        resultado = solve_vrp(pendentes, veiculos_dict, body.time_limit_s, deposito, body.hora_saida, body.volta,
                              body.fator_tempo)

        routes    = resultado["routes"]
        n_aloc    = resultado["nao_alocados"]
        fonte     = resultado["fonte_distancia"]
        status_vp = resultado["solver_status"]

        logger.info("Solver: %d rotas | %d não alocados | fonte: %s | status: %s",
                    len(routes), len(n_aloc), fonte, status_vp)

        # Linha pelas ruas para o mapa. Se o /table já caiu para linha reta, o servidor
        # de rotas está fora: não vale esperar mais um tempo limite por rota.
        for r in routes:
            r["tracado"] = tracado_rota(r.get("sequencia_coords") or []) if fonte == "OSRM" else None

        # 4. Salvar no Firebase
        veiculo_nome = frota[0].nome
        cap_kg_val   = frota[0].capKg

        salvo = False
        if _tem_segredo() and not demo and quem[0] == ADMIN_UID and not body.pedidos:
            try:
                salvo = _salvar_rota_firebase({
                    "criadoEm":    __import__("datetime").datetime.utcnow().isoformat(),
                    "veiculo":     veiculo_nome,
                    "status":      "ativa",
                    "total_rotas": len(routes),
                    "fonte_dist":  fonte,
                    "rotas": [
                        {
                            "veiculo":  r["veiculo"],
                            "km":       r["km"],
                            "mins":     r["mins"],
                            "pedidos":  [str(p.get("id") or p["nf"]) for p in r["pedidos"]],
                        }
                        for r in routes
                    ],
                })
            except Exception as e:
                logger.warning("Não salvou a prévia da rota no Firebase: %s", e)
        # Sem a chave do Firebase no servidor, a própria tela grava a prévia
        # (com o login do usuário) — ver executarVRPD() no index.html.

        # NÃO marca pedidos aqui — o /solve é PREVIEW. O status muda pra
        # "despachado" só quando o frontend chama confirmarRotaD() e o
        # usuário aperta "Confirmar Saída para Entrega". Isso permite gerar
        # várias previews (com veículos/capacidades diferentes) sem "queimar"
        # os pedidos pendentes.

        # 5. Análise automática da IA (só quando pedida: a tela não usa e cada uma espera a IA)
        try:
            analise = analisar_rotas_geradas(
                routes, pendentes, n_aloc, veiculo_nome, int(cap_kg_val)
            ) if body.analise else ""
        except Exception as e:
            logger.warning("IA indisponível: %s", e)
            analise = (
                f"Motor OR-Tools gerou {len(routes)} rota(s) com {sum(len(r['pedidos']) for r in routes)} "
                f"paradas (entregas e coletas). {('Pedidos não alocados: ' + ', '.join(n_aloc)) if n_aloc else 'Todos os pedidos foram alocados.'}"
            )

        return {
            # 'routes' (novo) e 'rotas' (legado) — mesmo payload, chaves diferentes
            "routes":            routes,
            "rotas":             routes,
            "nao_alocados":      n_aloc,
            "fora_da_janela":    resultado.get("fora_da_janela", []),
            "maior_que_bau":     resultado.get("maior_que_bau", []),
            "fonte_distancia":   fonte,
            "solver_status":     status_vp,
            "regra_carga":       resultado.get("regra_carga", "—"),
            "analise_ia":        analise,
            "salvo":             salvo,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Erro no /solve: %s", e)
        raise HTTPException(status_code=500, detail="não deu para calcular a rota agora; tente de novo")


@app.post("/avaliar")
def avaliar(body: AvaliarRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """
    Mede uma rota na ordem que o usuário deixou (depois de ajustar à mão):
    km, tempo total e chegada prevista em cada parada. Não lê nem grava o banco.
    """
    _limite_demo(quem, "avaliar", 300)
    if len(body.pedidos) > MAX_PARADAS_AVALIAR:
        raise HTTPException(status_code=422, detail=f"No máximo {MAX_PARADAS_AVALIAR} paradas por rota.")
    try:
        pedidos = [
            {
                "lat": float(p["lat"]), "lng": float(p["lng"]),
                "janela_ini": p.get("janela_ini"), "janela_fim": p.get("janela_fim"),
            }
            for p in body.pedidos
        ]
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Cada parada precisa de lat e lng.")
    deposito = body.deposito.model_dump() if body.deposito else None
    medida = avaliar_sequencia(pedidos, deposito, body.hora_saida, body.volta, body.fator_tempo)
    medida["tracado"] = None
    if medida.get("fonte_distancia") == "OSRM":
        dep = deposito if deposito and deposito.get("lat") is not None else vrp_solver.DEPOT
        caminho = [dep, *pedidos] + ([dep] if body.volta else [])
        medida["tracado"] = tracado_rota(caminho)
    return medida


@app.post("/sugerir-coleta")
def sugerir_coleta(body: SugerirColetaRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """Veículos em rota que podem passar numa coleta nova, do menor desvio para o maior:
    a melhor posição na sequência que falta, se cabe (kg e m³), chegada e término.
    Não lê nem grava o banco: o operador escolhe e a tela grava."""
    _limite_demo(quem, "sugerir_coleta", 300)
    def ok(p):
        try:
            return -90 <= float(p["lat"]) <= 90 and -180 <= float(p["lng"]) <= 180
        except (KeyError, TypeError, ValueError):
            return False
    if not ok(body.coleta):
        raise HTTPException(status_code=422, detail="A coleta precisa de lat e lng.")
    for v in body.veiculos:
        if not ok(v) or not all(ok(p) for p in (v.get("restantes") or [])):
            raise HTTPException(status_code=422, detail="Cada veículo e cada parada precisam de lat e lng.")
    if not body.veiculos:
        return {"opcoes": [], "total_que_servem": 0, "descartados": {}, "fonte_distancia": "—"}
    try:
        return encaixe.sugerir(body.coleta, body.veiculos, body.fator_tempo)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


class RegistroRequest(BaseModel):
    model_config = {"extra": "ignore"}
    tipo:   str = Field(..., max_length=20)
    chaves: list[str] = Field(default_factory=list, max_length=4)
    aparelho: str = Field(default="", max_length=40)   # código aleatório do navegador (alerta de aparelho novo)


@app.post("/registro")
def registrar(body: RegistroRequest, request: Request, quem: tuple = Depends(exigir_login_ou_demo)):
    """Registro de acesso (Marco Civil, art. 15: guardado 6 meses) e IP do aceite do contrato
    e do termo. A tela chama ao entrar e ao aceitar; grava com o segredo do servidor, em nós
    que a tela não lê nem grava (o aceite em si é gravado pela tela, com a hora do servidor)."""
    uid, papel = quem
    _limite_demo(quem, "registro", 120)
    _limite_conta(quem, "registro", 120)
    if not BANCO.ligado():
        raise HTTPException(status_code=503, detail="Registro indisponível agora.")
    ip, xff = registros.ip_da_requisicao(dict(request.headers), request.client.host if request.client else "")
    ua = request.headers.get("user-agent", "")
    try:
        if body.tipo == "acesso":
            registros.registrar_acesso(BANCO, uid, papel, ip, xff, ua)
            if uid == ADMIN_UID:
                try:
                    ALARME.aparelho_admin(body.aparelho, ip, ua)
                except Exception as e:   # o alerta nunca impede o registro de acesso
                    logger.warning("Conferência de aparelho do administrador falhou: %s", type(e).__name__)
            return {"ok": True}
        if body.tipo == "aceite":
            return {"ok": True, "registrados": registros.completar_aceites(BANCO, uid, body.chaves, ip, xff, ua)}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Registro indisponível agora.")
    raise HTTPException(status_code=422, detail="Tipo de registro desconhecido.")


@app.post("/km-rastro")
def km_rastro_rota(body: KmRastroRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """Km rodado pelo rastro do GPS: casa os pontos com as ruas (medido) e liga os
    buracos do sinal pelo caminho mais provável (estimado). Não lê nem grava o banco."""
    _limite_demo(quem, "km_rastro", 30)
    if len(body.pontos) < 2:
        raise HTTPException(status_code=422, detail="O rastro precisa de pelo menos 2 pontos.")
    try:
        return km_rastro.calcular(body.pontos)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.exception("Erro no /km-rastro: %s", e)
        raise HTTPException(status_code=500, detail="não deu para calcular o km do GPS agora")


@app.post("/tracado")
def tracado(body: TracadoRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """Só a linha pelas ruas de uma rota já montada (para rotas confirmadas antes de o
    traçado existir). Não lê nem grava o banco."""
    _limite_demo(quem, "tracado", 300)
    if not 2 <= len(body.pontos) <= MAX_PARADAS_AVALIAR + 2:
        raise HTTPException(status_code=422, detail=f"De 2 a {MAX_PARADAS_AVALIAR + 2} pontos.")
    try:
        pontos = [{"lat": float(p["lat"]), "lng": float(p["lng"])} for p in body.pontos]
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Cada ponto precisa de lat e lng.")
    if any(not (-90 <= p["lat"] <= 90 and -180 <= p["lng"] <= 180) for p in pontos):
        raise HTTPException(status_code=422, detail="Coordenada fora do mapa.")
    return {"tracado": tracado_rota(pontos)}


class GeocodeRequest(BaseModel):
    endereco: str = Field("", max_length=300)
    rua: str = Field("", max_length=200)
    numero: str = Field("", max_length=20)
    bairro: str = Field("", max_length=120)
    cidade: str = Field("", max_length=120)
    uf: str = Field("", max_length=2)
    cep: str = Field("", max_length=12)


GEO_LIMITE_DEMO = int(os.getenv("GOOGLE_GEOCODING_LIMITE_DEMO", "500") or 500)


@app.post("/geocode")
def geocode(body: GeocodeRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """Ponto do endereço pelo Google (número da casa ou meio da rua), já conferido pela
    cidade. {configurado: false} quando a chave não está no servidor. Não grava o banco."""
    # Demonstração: teto por conta em 24 h (GOOGLE_GEOCODING_LIMITE_DEMO, padrão 500), folgado para
    # testar com as notas de um dia; antes (21/11) não tinha, e uma conta sozinha podia gastar o teto
    # diário do servidor inteiro (GOOGLE_GEOCODING_LIMITE_DIA) e deixar os clientes sem o Google.
    _limite_demo(quem, "geocode", GEO_LIMITE_DEMO, 86400)
    _limite_conta(quem, "geocode", 3000, 86400)
    if not geocode_google.configurado():
        return {"configurado": False, "resultado": None}
    try:
        return {"configurado": True, "resultado": geocode_google.geocodificar(body.model_dump())}
    except geocode_google.GoogleIndisponivel:
        # a tela segue pelo OpenStreetMap e não marca o pedido como "já passou pelo Google"
        raise HTTPException(status_code=503, detail="Localização pelo Google indisponível agora")


@app.post("/chat")
def chat(body: ChatRequest, quem: tuple = Depends(exigir_login_ou_demo)):
    """
    Chat com Gemini.
    Mantém histórico por session_id.
    Se session_id vazio, cria nova sessão e retorna o ID.
    """
    _limite_demo(quem, "chat", 40)
    _limite_conta(quem, "chat", 150)
    try:
        sid = body.session_id or str(uuid.uuid4())
        session = _get_session(f"{quem[0]}:{sid}")   # conversa de um usuário não serve para outro

        # Atualiza contexto com os pedidos enviados pela tela (ou do Firebase)
        pedidos = body.pedidos if body.pedidos is not None else (_carregar_pedidos_firebase() if _tem_segredo() and quem[0] == ADMIN_UID else [])
        session.atualizar_contexto(
            pedidos,
            rotas=body.rotas,
            veiculo=body.veiculo,
            cap_kg=body.cap_kg,
        )

        resposta = session.enviar(body.mensagem)
        return {"resposta": resposta, "session_id": sid}

    except HTTPException:
        raise
    except Exception as e:
        # o texto do erro fica no log; para quem usa, uma frase que diz o que fazer
        logger.exception("Erro no /chat: %s", e)
        raise HTTPException(status_code=503, detail="o assistente não está disponível agora")


MAX_UPLOAD_BYTES  = int(os.getenv("MAX_UPLOAD_BYTES",  str(15 * 1024 * 1024)))   # 15 MB/arquivo
MAX_UPLOAD_TOTAL  = int(os.getenv("MAX_UPLOAD_TOTAL",  str(60 * 1024 * 1024)))   # 60 MB/req
MAX_UPLOAD_FILES  = int(os.getenv("MAX_UPLOAD_FILES",  "40"))

@app.post("/upload-nf")
async def upload_nf(
    arquivos: list[UploadFile] = File(..., description="PDF, XML NF-e, XLSX ou CSV"),
    persistir: bool = Form(True, description="Se true, grava no Firebase"),
    uid: str = Depends(exigir_admin),
):
    """
    Recebe uma ou várias notas fiscais em PDF, XML NF-e, XLSX ou CSV,
    extrai os pedidos e (opcional) grava direto em pedidos_rota do Firebase.
    """
    if not arquivos:
        raise HTTPException(status_code=400, detail="Nenhum arquivo enviado.")
    if len(arquivos) > MAX_UPLOAD_FILES:
        raise HTTPException(status_code=413, detail=f"Máximo {MAX_UPLOAD_FILES} arquivos por vez.")

    buffers: list[tuple[str, bytes]] = []
    total = 0
    for up in arquivos:
        blob = await up.read()
        if len(blob) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Arquivo '{up.filename}' excede {MAX_UPLOAD_BYTES//1024//1024} MB.",
            )
        total += len(blob)
        if total > MAX_UPLOAD_TOTAL:
            raise HTTPException(
                status_code=413,
                detail=f"Envio total excede {MAX_UPLOAD_TOTAL//1024//1024} MB.",
            )
        buffers.append((up.filename or "sem_nome", blob))

    try:
        resultado = parse_many(buffers)
    except Exception as e:
        logger.exception("Falha no parse: %s", e)
        raise HTTPException(status_code=500, detail=sem_segredo(f"Falha ao processar arquivos: {e}"))

    pedidos = resultado["pedidos"]
    erros   = resultado["erros"]

    resumo = {"novo": 0, "atualizado": 0, "preservado": 0, "erro": 0}
    if persistir and pedidos and _tem_segredo():
        for p in pedidos:
            r = _salvar_pedido_firebase(p)
            resumo[r] = resumo.get(r, 0) + 1

    logger.info("Upload NF: %d arquivos, %d extraídos, novos=%d atualizados=%d preservados=%d erros=%d",
                len(arquivos), len(pedidos),
                resumo["novo"], resumo["atualizado"], resumo["preservado"], resumo["erro"])

    return {
        "status":       "ok" if pedidos else "vazio",
        "arquivos":     len(arquivos),
        "pedidos":      pedidos,
        # salvos_fb mantido pra compat com frontend antigo (soma novos+atualizados)
        "salvos_fb":    resumo["novo"] + resumo["atualizado"],
        "resumo":       resumo,
        "erros":        erros + ([{"arquivo":"—","erro":"falha ao gravar no Firebase"}] if resumo["erro"] else []),
        "persistido":   persistir,
    }


@app.post("/sync")
def sync_totvs(uid: str = Depends(exigir_admin)):
    """Dispara sincronização manual TOTVS → Firebase."""
    try:
        sincronizar()
        return {"status": "ok", "mensagem": "Sincronização TOTVS concluída."}
    except Exception as e:
        logger.exception("Erro no /sync: %s", e)
        raise HTTPException(status_code=500, detail=sem_segredo(f"Sincronização TOTVS falhou: {e}"))


# ── Entrada automática: configuração (tela) e recebimento (sistemas) ─────────

class GerarRequest(BaseModel):
    qual: str = Field(..., max_length=10)   # "chave" ou "email"


@app.get("/integracao")
def integracao(eid: str = Depends(exigir_empresa)):
    """O que a empresa tem configurado e os últimos recebimentos (sem a chave inteira)."""
    try:
        cfg = BANCO.ler(f"empresas/{eid}/config/integracao") or {}
        rec = entrada.ultimos_recebimentos(BANCO, eid)
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")
    cfg = cfg if isinstance(cfg, dict) else {}
    email_ligado = bool(entrada_email.estado["ligado"])
    return {
        "email": {
            "ligado": email_ligado,
            "enderecos": entrada.enderecos_email(EMAIL_USUARIO, cfg.get("email_codigo", "")) if email_ligado else {},
            "criado_em": cfg.get("email_em"),
            "ultima_leitura": entrada_email.estado["ultima_leitura"],
            "com_erro": bool(entrada_email.estado["ultimo_erro"]),
        },
        "chave": {"inicio": cfg.get("chave_inicio"), "criada_em": cfg.get("chave_em")} if cfg.get("chave_inicio") else None,
        "recebimentos": rec,
    }


@app.post("/integracao/gerar")
def integracao_gerar(body: GerarRequest, eid: str = Depends(exigir_empresa)):
    """Gera (ou troca) a chave da API ou o endereço de e-mail. A chave só aparece aqui."""
    try:
        if body.qual == "chave":
            return {"chave": entrada.gerar_chave(BANCO, eid)}
        if body.qual == "email":
            if not entrada_email.estado["ligado"]:
                raise HTTPException(status_code=503, detail="A caixa de e-mail de entrada ainda não foi configurada no servidor.")
            codigo = entrada.gerar_codigo_email(BANCO, eid)
            return {"enderecos": entrada.enderecos_email(EMAIL_USUARIO, codigo)}
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")
    raise HTTPException(status_code=422, detail="Use qual='chave' ou qual='email'.")


@app.post("/entrada/xml")
async def entrada_xml(request: Request, tipo: str = "entrega", eid: str = Depends(exigir_chave_api)):
    """XML da NF-e no corpo (Content-Type: application/xml) ou vários em multipart
    (campo 'arquivos'). ?tipo=coleta para notas de coleta."""
    if tipo not in entrada.TIPOS:
        raise HTTPException(status_code=422, detail="tipo deve ser 'entrega' ou 'coleta'.")
    if int(request.headers.get("content-length") or 0) > MAX_ENTRADA_BYTES:
        raise HTTPException(status_code=413, detail="Envio maior que 20 MB.")
    arquivos: list[tuple[str, bytes]] = []
    if (request.headers.get("content-type") or "").startswith("multipart/"):
        form = await request.form()
        for _, v in form.multi_items():
            if hasattr(v, "read"):
                arquivos.append((getattr(v, "filename", "") or "arquivo.xml", await v.read()))
    else:
        arquivos.append(("corpo", await request.body()))
    if not arquivos or sum(len(d) for _, d in arquivos) == 0:
        raise HTTPException(status_code=400, detail="Nenhum XML enviado.")
    if sum(len(d) for _, d in arquivos) > MAX_ENTRADA_BYTES:
        raise HTTPException(status_code=413, detail="Envio maior que 20 MB.")
    pedidos, canc, erros, sem_peso = [], [], [], 0
    for nome, dados in arquivos:
        try:
            r = entrada.ler_xml_nfe(dados, tipo)
        except ValueError as e:
            erros.append(f"{nome}: {e}")
            continue
        pedidos += r["pedidos"]
        sem_peso += r["sem_peso"]
        canc += [c for c in r["cancelamentos"] if c not in canc]
    if not pedidos and not canc:
        raise HTTPException(status_code=422, detail="Nada importado: " + "; ".join(erros))
    try:
        return entrada.receber(BANCO, eid, pedidos, canc, "api", arquivos=len(arquivos), erros=erros, sem_peso=sem_peso)
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")


class EntradaPedidos(BaseModel):
    model_config = {"extra": "ignore"}
    pedidos: list[dict] = Field(..., max_length=5000)   # só os primeiros MAX_PEDIDOS_POR_ENVIO entram
    tipo: str = Field("entrega", max_length=20)


@app.post("/entrada/pedidos")
def entrada_pedidos(body: EntradaPedidos, eid: str = Depends(exigir_chave_api)):
    """Pedidos em JSON: {"pedidos":[{"nf","cidade","peso",...}], "tipo":"entrega"}."""
    if body.tipo not in entrada.TIPOS:
        raise HTTPException(status_code=422, detail="tipo deve ser 'entrega' ou 'coleta'.")
    if not body.pedidos:
        raise HTTPException(status_code=400, detail="Lista de pedidos vazia.")
    pedidos, erros = [], []
    for i, d in enumerate(body.pedidos[: entrada.MAX_PEDIDOS_POR_ENVIO], 1):
        try:
            pedidos.append(entrada.pedido_de_json(d, body.tipo))
        except ValueError as e:
            erros.append(f"pedido {i}: {e}")
    if not pedidos:
        raise HTTPException(status_code=422, detail="Nenhum pedido válido: " + "; ".join(erros[:10]))
    try:
        return entrada.receber(BANCO, eid, pedidos, [], "api", erros=erros)
    except entrada.ErroBanco:
        raise HTTPException(status_code=503, detail="Banco indisponível. Tente de novo em instantes.")


# ── Servidor local ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
