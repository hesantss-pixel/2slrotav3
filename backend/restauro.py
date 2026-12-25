"""Voltar uma cópia do banco e ensaiar a restauração (25/12/2026).

O arquivo .rv3 é o que backup.py manda por e-mail (dados ou fotos). Aqui ele volta:

- voltar_empresa: troca os dados de UMA empresa pelos da cópia, numa gravação só (ou entra tudo, ou
  nada). As outras empresas não são tocadas. Links de motorista que ainda existem ficam como estão;
  os que sumiram voltam. Ninguém recupera acesso sozinho: quem perdeu o acesso continua sem.
- voltar_fotos: repõe só as fotos que faltam, nos links que existem.
- ensaiar: copia o banco de verdade, tranca, abre, grava num projeto Firebase de TESTE, lê de volta,
  compara campo a campo, apaga uma empresa lá e volta só ela. No fim limpa o projeto de teste. Se nada
  diferir, a cópia restaura.

O banco inteiro volta pelo console do Firebase (Importar JSON na raiz): docs/restauracao.md.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import backup
from backup import _seg, filhos

logger = logging.getLogger("restauro")
MARCA_ENSAIO = "ensaio_rotav3"      # no projeto de teste: diz que o conteúdo é de um ensaio
LOTE = 200                          # links de motorista por gravação no projeto de teste


class ErroRestauro(Exception):
    """Mensagem pronta para a tela."""


def abrir(arquivo: bytes, senhas: list[str]) -> tuple[str, dict]:
    """Abre o .rv3 com a primeira senha que servir. Devolve ("dados" | "fotos", conteúdo)."""
    if arquivo[:5] != backup.MAGICO:
        raise ErroRestauro("Este arquivo não é uma cópia do ROTAV3 (.rv3).")
    for senha in [s for s in senhas if s]:
        try:
            dados = json.loads(backup.destrancar(arquivo, senha))
        except Exception:       # etiqueta do AES-GCM não confere: outra senha ou arquivo danificado
            continue
        if isinstance(dados, dict) and dados.get("tipo") == "fotos":
            return "fotos", dados
        if isinstance(dados, dict) and isinstance(dados.get("empresas"), dict):
            return "dados", dados
        raise ErroRestauro("O arquivo abriu, mas não tem dados de empresas nem fotos.")
    raise ErroRestauro("Senha errada ou arquivo danificado.")


def igualar(v):
    """Como o Firebase guarda: sem nulos nem nós vazios, e lista = dicionário com chaves 0, 1, 2…"""
    if isinstance(v, (dict, list)):
        d = {k: igualar(x) for k, x in filhos(v).items()}
        return {k: x for k, x in d.items() if x is not None} or None
    return v


def diferencas(a, b, limite: int = 20) -> list[str]:
    """Caminhos em que a e b diferem (até `limite`), depois de igualar os formatos."""
    achadas: list[str] = []

    def andar(x, y, onde):
        if len(achadas) >= limite:
            return
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(x.keys() | y.keys()):
                andar(x.get(k), y.get(k), f"{onde}/{k}" if onde else k)
        elif x != y or isinstance(x, bool) != isinstance(y, bool):
            achadas.append(onde or "/")
    andar(igualar(a) or {}, igualar(b) or {}, "")
    return achadas


def _links_da(dados: dict, eid: str) -> dict:
    return {t: v for t, v in filhos(dados.get("entregador")).items() if isinstance(v, dict) and v.get("eid") == eid}


def _conta(emp) -> dict:
    emp = emp if isinstance(emp, dict) else {}
    return {"pedidos": len(filhos(emp.get("pedidos_rota"))), "rotas": len(filhos(emp.get("rotas_confirmadas")))}


def _nome(emp, eid: str) -> str:
    info = emp.get("info") if isinstance(emp, dict) else None
    return str((info or {}).get("nome") or eid)[:120] if isinstance(info, dict) or info is None else eid


def resumo_empresas(banco, dados: dict) -> list[dict]:
    """Cada empresa da cópia, com o que ela tem na cópia e o que tem no banco agora."""
    saida = []
    for eid, emp in sorted(filhos(dados.get("empresas")).items()):
        base = f"empresas/{_seg(eid)}"
        hoje = {q: len(filhos(banco.ler(f"{base}/{n}", shallow="true")))
                for q, n in (("pedidos", "pedidos_rota"), ("rotas", "rotas_confirmadas"))}
        saida.append({"eid": eid, "nome": _nome(emp, eid), "copia": _conta(emp), "hoje": hoje})
    return saida


def copia_da_empresa(banco, eid: str) -> dict:
    """Só uma empresa, no mesmo formato da cópia: serve para voltar atrás depois de uma restauração."""
    emp = banco.ler(f"empresas/{_seg(eid)}")
    if emp is None:
        raise ErroRestauro("Esta empresa não tem dados no banco agora.")
    links = {}
    for tok in filhos(banco.ler("entregador", shallow="true")):
        base = f"entregador/{_seg(tok)}"
        if banco.ler(f"{base}/eid") == eid:
            nos = filhos(banco.ler(base, shallow="true"))
            links[tok] = {c: banco.ler(f"{base}/{_seg(c)}") for c in nos if c not in backup.PULAR}
    return {"empresas": {eid: emp}, **({"entregador": links} if links else {})}


def voltar_empresa(banco, dados: dict, eid: str) -> dict:
    """Troca empresas/<eid> pelo que está na cópia e repõe os links de motorista que sumiram."""
    emp = filhos(dados.get("empresas")).get(eid)
    if not isinstance(emp, dict) or not emp:
        raise ErroRestauro("Esta empresa não está na cópia.")
    vivos = filhos(banco.ler("entregador", shallow="true"))
    links = {t: v for t, v in _links_da(dados, eid).items() if t not in vivos}
    # gravação em vários caminhos de uma vez: o Firebase aceita tudo ou recusa tudo
    banco.atualizar("", {f"empresas/{eid}": emp, **{f"entregador/{t}": v for t, v in links.items()}})
    dif = diferencas(emp, banco.ler(f"empresas/{_seg(eid)}"))
    membros = {u for u, e in filhos(dados.get("membros")).items() if e == eid}
    com_acesso = {u for u in membros if banco.ler(f"membros/{_seg(u)}") == eid}
    return {**_conta(emp), "nome": _nome(emp, eid), "links": len(links), "conferido": not dif,
            "diferencas": dif, "sem_acesso": len(membros - com_acesso)}


def voltar_fotos(banco, dados: dict) -> dict:
    """Repõe as fotos que faltam. Foto que já existe no banco não é trocada; link que não existe é pulado."""
    vivos = filhos(banco.ler("entregador", shallow="true"))
    r = {"voltaram": 0, "ja_existiam": 0, "sem_link": 0}
    for tok, v in filhos(dados.get("entregador")).items():
        if not isinstance(v, dict):
            continue
        total = sum(len(filhos(v.get(t))) for t in backup.PULAR)
        if tok not in vivos:
            r["sem_link"] += total
            continue
        falta = {}
        for tipo in backup.PULAR:
            tem = filhos(banco.ler(f"entregador/{_seg(tok)}/{tipo}", shallow="true"))
            falta.update({f"{tipo}/{k}": f for k, f in filhos(v.get(tipo)).items() if k not in tem})
        r["ja_existiam"] += total - len(falta)
        if falta:
            banco.atualizar(f"entregador/{_seg(tok)}", falta)
            r["voltaram"] += len(falta)
    return r


# ── Ensaio num projeto Firebase de teste ──────────────────────────────────────

def conferir_destino(banco, destino) -> None:
    """O ensaio APAGA o destino: só aceita um projeto diferente do de produção e vazio (ou de ensaio)."""
    if destino is None or not destino.ligado():
        raise ErroRestauro("Falta o projeto de teste no servidor (ENSAIO_FIREBASE_URL e ENSAIO_FIREBASE_SECRET).")
    if urlsplit(destino.url).netloc.lower() == urlsplit(banco.url).netloc.lower():
        raise ErroRestauro("O projeto de teste é o mesmo banco de produção. O ensaio foi recusado.")
    tem = filhos(destino.ler("", shallow="true"))
    if tem and MARCA_ENSAIO not in tem:
        raise ErroRestauro("O projeto de teste já tem dados. Use um projeto vazio, só para o ensaio.")


def _limpar(destino) -> None:
    nos = [k for k in filhos(destino.ler("", shallow="true")) if k != MARCA_ENSAIO]
    if nos:
        destino.atualizar("", {k: None for k in nos})
    destino.atualizar("", {MARCA_ENSAIO: None})     # por último: se cair no meio, o próximo ensaio pode limpar


def _gravar_tudo(destino, dados: dict) -> None:
    for k, v in dados.items():
        lote = {"empresas": 1, "entregador": LOTE}.get(k)
        if not lote:
            destino.atualizar("", {k: v})
            continue
        partes = list(filhos(v).items())
        for i in range(0, len(partes), lote):
            destino.atualizar("", {f"{k}/{c}": x for c, x in partes[i:i + lote]})


def ensaiar(banco, destino, senha: str, agora: datetime | None = None) -> dict:
    """O ensaio completo. Devolve {ok, segundos, ...}; nunca levanta erro nem escreve em `banco`."""
    agora = agora or datetime.now(timezone.utc)
    r: dict = {"dia": backup._dia(agora), "ok": False, "segundos": {}}
    ini = time.monotonic()
    limpar = False

    def cronometrar(nome, f):
        t = time.monotonic()
        try:
            return f()
        finally:
            r["segundos"][nome] = round(time.monotonic() - t, 1)

    try:
        if not senha:
            raise ErroRestauro("Falta a senha do backup no servidor (BACKUP_SENHA).")
        conferir_destino(banco, destino)
        dados = cronometrar("copiar", lambda: backup.copiar(banco))
        arq = cronometrar("trancar", lambda: backup.trancar(backup.para_json(dados), senha))
        r.update(backup.resumo(dados), bytes=len(arq))
        _, aberta = cronometrar("abrir", lambda: abrir(arq, [senha]))

        destino.atualizar("", {MARCA_ENSAIO: {"em": {".sv": "timestamp"}}})
        limpar = True
        sobras = [k for k in filhos(destino.ler("", shallow="true")) if k != MARCA_ENSAIO]
        if sobras:      # de um ensaio que caiu no meio
            destino.atualizar("", {k: None for k in sobras})
        cronometrar("gravar", lambda: _gravar_tudo(destino, aberta))

        def reler():
            v = backup.copiar(destino)
            v.pop(MARCA_ENSAIO, None)
            return v
        dif = cronometrar("conferir", lambda: diferencas(dados, reler()))
        if dif:
            r["diferencas"] = dif
            raise ErroRestauro(f"O banco restaurado não ficou igual ao original ({len(dif)} diferenças).")

        # uma empresa só: estraga a que tem mais pedidos, volta da cópia e confere que o resto não mexeu
        emps = {e: _conta(v) for e, v in filhos(dados.get("empresas")).items()}
        alvo = max(emps, key=lambda e: emps[e]["pedidos"], default=None)
        if alvo:
            def uma():
                destino.atualizar("", {f"empresas/{alvo}/pedidos_rota": None, f"empresas/{alvo}/info": {"nome": "estragada"}})
                voltar_empresa(destino, aberta, alvo)
                return diferencas(dados, reler())
            dif = cronometrar("uma_empresa", uma)
            if dif:
                r["diferencas"] = dif
                raise ErroRestauro("Voltar uma empresa só deixou diferenças no banco.")
            r["empresa_pedidos"] = emps[alvo]["pedidos"]

        # uma amostra de fotos pelo mesmo caminho do arquivo das fotos
        r["fotos"] = cronometrar("fotos", lambda: _ensaiar_fotos(banco, destino, senha))
        r["ok"] = True
    except ErroRestauro as e:
        r["erro"] = str(e)
    except Exception as e:
        logger.warning("Ensaio de restauração falhou: %s", type(e).__name__)
        r["erro"] = f"o ensaio parou ({type(e).__name__})"
    finally:
        if limpar:
            try:
                cronometrar("limpar", lambda: _limpar(destino))
            except Exception as e:
                r["ok"] = False
                r["erro"] = "O projeto de teste não foi limpo: apague os dados dele no console do Firebase."
                logger.warning("Projeto de teste não limpo: %s", type(e).__name__)
        r["segundos"]["total"] = round(time.monotonic() - ini, 1)
    return r


def _ensaiar_fotos(banco, destino, senha: str, maximo: int = 10) -> int:
    ent: dict = {}
    n = 0
    for tok in filhos(banco.ler("entregador", shallow="true")):
        for tipo in backup.PULAR:
            for k in filhos(banco.ler(f"entregador/{_seg(tok)}/{tipo}", shallow="true")):
                if n < maximo:
                    ent.setdefault(tok, {}).setdefault(tipo, {})[k] = banco.ler(f"entregador/{_seg(tok)}/{tipo}/{_seg(k)}")
                    n += 1
        if n >= maximo:
            break
    if not n:
        return 0
    _, aberta = abrir(backup.trancar(backup.para_json({"tipo": "fotos", "entregador": ent}), senha), [senha])
    if voltar_fotos(destino, aberta)["voltaram"] != n:
        raise ErroRestauro("Nem todas as fotos do ensaio voltaram.")
    for tok, v in ent.items():
        for tipo, fs in v.items():
            if diferencas(fs, destino.ler(f"entregador/{_seg(tok)}/{tipo}")):
                raise ErroRestauro("Uma foto voltou diferente da original.")
    return n


_ensaio = threading.Lock()


def ensaiar_em_segundo_plano(banco, destino, senha: str) -> bool:
    """Começa o ensaio e grava o andamento em seguranca/backup/ensaio. False = já tem um rodando."""
    if not _ensaio.acquire(blocking=False):
        return False

    def rodar():
        try:
            backup._gravar_estado(banco, "ensaio", {"rodando": True, "em": {".sv": "timestamp"}})
            r = ensaiar(banco, destino, senha)
            r["em"] = {".sv": "timestamp"}
            backup._gravar_estado(banco, "ensaio", r)
            logger.info("Ensaio de restauração: %s em %ss", "ok" if r["ok"] else r.get("erro"), r["segundos"].get("total"))
        finally:
            _ensaio.release()
    threading.Thread(target=rodar, daemon=True, name="ensaio").start()
    return True
