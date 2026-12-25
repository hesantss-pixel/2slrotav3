"""Um Realtime Database de mentira, por HTTP, para ensaiar a cópia e a restauração sem internet.

Não é o emulador oficial do Firebase (que precisa de internet para baixar). Imita o que a API REST
documenta e o que a cópia depende: GET (com shallow), PATCH em vários caminhos (tudo ou nada), ?auth=,
nulo apaga, nó vazio não existe, {".sv": "timestamp"}, chaves proibidas e lista no lugar de objeto
quando as chaves são 0, 1, 2… Não avalia as regras: o segredo do servidor passa por cima delas."""
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

RUIM = re.compile(r"[.#$\[\]/\x00-\x1f\x7f]")


def _entra(v, caminho=""):
    """Como o Firebase guarda: tudo vira dicionário, sem nulo nem nó vazio. Chave proibida = 400."""
    if isinstance(v, dict) and v == {".sv": "timestamp"}:
        return int(time.time() * 1000)
    if isinstance(v, list):
        v = {str(i): x for i, x in enumerate(v)}
    if isinstance(v, dict):
        saida = {}
        for k, x in v.items():
            if not k or RUIM.search(k) or len(k.encode()) > 768:
                raise ValueError(f"chave inválida em {caminho}: {k[:40]}")
            x = _entra(x, f"{caminho}/{k}")
            if x is not None:
                saida[k] = x
        return saida or None
    return v


def _sai(v):
    """Chaves 0..n com mais da metade preenchida voltam como lista (com null nos buracos)."""
    if not isinstance(v, dict):
        return v
    if v and all(k.isdigit() and str(int(k)) == k for k in v):
        maior = max(int(k) for k in v)
        if len(v) * 2 > maior + 1:
            return [_sai(v.get(str(i))) for i in range(maior + 1)]
    return {k: _sai(x) for k, x in v.items()}


class BancoLocal:
    """with BancoLocal(segredo) as b: b.url, b.dados(), b.semear({...}), b.pedidos (GET/PATCH recebidos)."""

    def __init__(self, segredo="segredo-local"):
        self.segredo, self.raiz, self.trava = segredo, {}, threading.Lock()
        self.pedidos, self.baixados, self.falhar = [], 0, None      # falhar(metodo, caminho) -> status ou None
        dono = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _resp(self, status, corpo):
                b = json.dumps(corpo, ensure_ascii=False).encode()
                dono.baixados += len(b)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def _prep(self):
                u = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                caminho = u.path[:-5] if u.path.endswith(".json") else u.path
                partes = [unquote(p) for p in caminho.split("/") if p]
                dono.pedidos.append((self.command, "/".join(partes)))
                corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if q.get("auth") != dono.segredo:
                    self._resp(401, {"error": "Permission denied"})
                    return None
                st = dono.falhar and dono.falhar(self.command, "/".join(partes))
                if st:
                    self._resp(st, {"error": "falha simulada"})
                    return None
                return partes, q, corpo

            def do_GET(self):
                r = self._prep()
                if not r:
                    return
                partes, q, _ = r
                with dono.trava:
                    no = dono.raiz
                    for p in partes:
                        no = no.get(p) if isinstance(no, dict) else None
                    if q.get("shallow") == "true" and isinstance(no, dict):
                        corpo = {k: (True if isinstance(x, dict) else x) for k, x in no.items()}
                    else:
                        corpo = _sai(no) if no != {} else None
                self._resp(200, corpo)

            def do_PATCH(self):
                r = self._prep()
                if not r:
                    return
                partes, _, corpo = r
                try:
                    dados = {tuple(partes + [p for p in k.split("/") if p]): _entra(v, k) for k, v in json.loads(corpo).items()}
                    if any(RUIM.search(p) for c in dados for p in c):
                        raise ValueError("caminho inválido")
                    if any(a != b and b[:len(a)] == a for a in dados for b in dados):
                        raise ValueError("um caminho é pai de outro")
                except ValueError as e:
                    self._resp(400, {"error": str(e)})
                    return
                with dono.trava:
                    for c, v in dados.items():
                        dono._por(list(c), v)
                self._resp(200, {})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def _por(self, caminho, v):
        pilha, no = [], self.raiz
        for p in caminho[:-1]:
            if not isinstance(no.get(p), dict):
                if v is None:
                    return
                no[p] = {}
            pilha.append((no, p))
            no = no[p]
        if v is None:
            no.pop(caminho[-1], None)
            for pai, p in reversed(pilha):      # nó que ficou vazio some
                if pai[p]:
                    break
                del pai[p]
        else:
            no[caminho[-1]] = v

    def semear(self, dados):
        self.raiz = _entra(dados) or {}

    def dados(self):
        with self.trava:
            return json.loads(json.dumps(self.raiz))

    def __enter__(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.srv.shutdown()
        self.srv.server_close()
