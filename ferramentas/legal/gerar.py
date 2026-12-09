#!/usr/bin/env python3
"""Gera as páginas de legal/ a partir de legal/fonte/*.md e legal/empresa.json.

Uso:  python3 ferramentas/legal/gerar.py

- Troca {{CAMPO}} pelos dados de legal/empresa.json (razão social, CNPJ, endereço...).
- Gera legal/<doc>.html, legal/index.html e legal/versoes.json (versão, data e hash SHA-256
  de cada página; o sistema guarda esse hash junto com o aceite).
- Fora do rascunho ("provisorio": false), guarda uma cópia de cada versão em
  legal/v/<doc>-<versao>.html. Se o texto mudar e a versão continuar a mesma, para com erro:
  aumente a "versao" no cabeçalho do .md (o aceite precisa apontar para um texto fixo).
"""
import hashlib, html, json, re, sys
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parents[2]
LEGAL = RAIZ / "legal"
FONTE = LEGAL / "fonte"
ORDEM = ["contrato", "usuario", "privacidade", "suboperadores", "motorista", "piloto"]
# documentos que o sistema pede para aceitar (o resto é informativo ou assinado à parte)
ACEITE = {"contrato", "usuario"}

CSS = """
:root{--navy:#0d1b2e;--gold:#b8862b;--text:#1d2633;--text2:#4a5667;--line:#e2e7ee;--bg:#f6f8fb;}
*{box-sizing:border-box;}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;}
.topo{background:var(--navy);color:#fff;padding:14px 20px;}
.topo a{color:#fff;text-decoration:none;font-weight:800;letter-spacing:.3px;}
.topo span{color:#f1c76a;}
main{max-width:780px;margin:0 auto;padding:28px 20px 60px;background:#fff;}
h1{font-size:28px;line-height:1.25;color:var(--navy);margin:8px 0 6px;}
.meta{color:var(--text2);font-size:14px;margin:0 0 22px;}
h2{font-size:20px;color:var(--navy);margin:34px 0 10px;padding-top:8px;border-top:1px solid var(--line);}
h1+.meta+h2,blockquote+h2{border-top:none;}
h3{font-size:17px;margin:24px 0 8px;}
p,li{max-width:70ch;}
ul{padding-left:22px;}
li{margin:4px 0;}
a{color:#1f4f8f;}
blockquote{margin:0 0 8px;padding:14px 18px;background:#fbf6ea;border-left:4px solid var(--gold);border-radius:8px;}
blockquote p{margin:6px 0;}
.tabela{overflow-x:auto;margin:12px 0;}
table{border-collapse:collapse;width:100%;font-size:14.5px;}
th,td{border:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top;}
th{background:#f1f4f8;}
@media (max-width:640px){
  .tabela table,.tabela tbody,.tabela tr,.tabela td{display:block;width:100%;}
  .tabela thead{display:none;}
  .tabela tr{border:1px solid var(--line);border-radius:10px;margin:0 0 12px;padding:4px 0;}
  .tabela td{border:none;padding:6px 12px;}
  .tabela td::before{content:attr(data-col);display:block;font-size:12.5px;font-weight:700;color:var(--text2);}
}
hr{border:none;border-top:2px solid var(--line);margin:40px 0;}
.rascunho{background:#fff3df;border:1px solid #e0a31b;color:#5a3a03;border-radius:10px;padding:12px 14px;font-weight:700;margin:0 0 18px;}
.docs{list-style:none;padding:0;}
.docs li{padding:12px 0;border-bottom:1px solid var(--line);}
.docs small{color:var(--text2);display:block;}
footer{max-width:780px;margin:0 auto;padding:18px 20px 40px;color:var(--text2);font-size:13.5px;}
footer a{margin-right:12px;}
@media print{.topo,footer nav{display:none;} main{padding:0;} body{background:#fff;}}
"""


def ler(md_path):
    txt = md_path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", txt, re.S)
    if not m:
        sys.exit(f"{md_path.name}: falta o cabeçalho --- titulo/doc/versao ---")
    cab = dict(l.split(":", 1) for l in m.group(1).splitlines() if ":" in l)
    cab = {k.strip(): v.strip() for k, v in cab.items()}
    return cab, txt[m.end():]


def trocar(texto, dados):
    def campo(m):
        k = m.group(1)
        if k not in dados:
            sys.exit(f"campo {{{{{k}}}}} não existe em legal/empresa.json")
        return str(dados[k])
    return re.sub(r"\{\{([A-Z_]+)\}\}", campo, texto)


def pagina(titulo, corpo, dados, meta, rascunho):
    links = " ".join(f'<a href="{d}.html">{n}</a>' for d, n in [
        ("contrato", "Contrato"), ("usuario", "Termo de uso"), ("privacidade", "Privacidade"),
        ("suboperadores", "Suboperadores"), ("motorista", "Aviso ao motorista"), ("index", "Todos os documentos")])
    aviso = ('<div class="rascunho" role="note">Rascunho para revisão. Ainda não está em vigor: '
             'faltam os dados da empresa e a revisão jurídica.</div>') if rascunho else ""
    ident = f"{html.escape(dados['RAZAO_SOCIAL'])} ({html.escape(dados['NOME'])}) · CNPJ {html.escape(dados['CNPJ'])}"
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>{html.escape(titulo)} · ROTAV3</title>
<style>{CSS}</style></head>
<body>
<header class="topo"><a href="index.html">ROTAV3 <span>Systems</span></a></header>
<main>
{aviso}<h1>{html.escape(titulo)}</h1>
<p class="meta">{meta}</p>
{corpo}
</main>
<footer><nav>{links}</nav><p>{ident}<br>{html.escape(dados['EMAIL'])} · WhatsApp {html.escape(dados['WHATSAPP'])}</p></footer>
</body></html>
"""


def _rotular(m):
    """No celular a tabela vira um cartão por linha: cada célula leva o nome da coluna."""
    t = m.group(1)
    cols = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<th[^>]*>(.*?)</th>", t, re.S)]
    def linha(lm):
        i = iter(cols)
        return re.sub(r"<td([^>]*)>", lambda cm: f'<td{cm.group(1)} data-col="{html.escape(next(i, ""))}">', lm.group(0))
    t = re.sub(r"<tr>.*?</tr>", linha, t, flags=re.S)
    return f'<div class="tabela"><table>{t}</table></div>'


def md_html(texto):
    h = markdown.markdown(texto, extensions=["tables", "sane_lists"], output_format="html5")
    return re.sub(r"<table>(.*?)</table>", _rotular, h, flags=re.S)


def main():
    dados = json.loads((LEGAL / "empresa.json").read_text(encoding="utf-8"))
    rascunho = bool(dados.get("provisorio"))
    vig = dados.get("VIGENCIA", "")
    if not rascunho and not re.match(r"^\d{4}-\d{2}-\d{2}$", vig):
        sys.exit('Fora do rascunho, "VIGENCIA" precisa ser a data de publicação (AAAA-MM-DD).')
    vig_br = "-".join(reversed(vig.split("-"))).replace("-", "/") if not rascunho else ""
    (LEGAL / "v").mkdir(exist_ok=True)
    manifesto = {"provisorio": rascunho, "vigencia": None if rascunho else vig, "docs": {}}
    for doc in ORDEM:
        cab, texto = ler(FONTE / f"{doc}.md")
        if cab.get("doc") != doc:
            sys.exit(f"{doc}.md: o cabeçalho diz doc: {cab.get('doc')}")
        versao = cab["versao"]
        meta = (f"Versão {versao} · rascunho" if rascunho
                else f"Versão {versao} · em vigor desde {vig_br}")
        out = pagina(cab["titulo"], md_html(trocar(texto, dados)), dados, meta, rascunho)
        (LEGAL / f"{doc}.html").write_text(out, encoding="utf-8")
        hsh = hashlib.sha256(out.encode("utf-8")).hexdigest()
        if not rascunho:
            arq = LEGAL / "v" / f"{doc}-{versao}.html"
            if arq.exists() and arq.read_text(encoding="utf-8") != out:
                sys.exit(f"{doc}: o texto mudou e a versão continua {versao}. Aumente a versão em legal/fonte/{doc}.md.")
            arq.write_text(out, encoding="utf-8")
        manifesto["docs"][doc] = {"titulo": cab["titulo"], "versao": versao, "arquivo": f"{doc}.html",
                                  "hash": hsh, "aceite": doc in ACEITE}
    # índice com as versões em vigor e as anteriores
    itens = "".join(
        f'<li><a href="{d["arquivo"]}">{html.escape(d["titulo"])}</a><small>Versão {d["versao"]}</small></li>'
        for d in manifesto["docs"].values())
    antigas = sorted(p.name for p in (LEGAL / "v").glob("*.html"))
    lista_antigas = ("<ul>" + "".join(f'<li><a href="v/{n}">{html.escape(n[:-5])}</a></li>' for n in antigas) + "</ul>"
                     if antigas else "<p>Ainda não há versões anteriores.</p>")
    corpo = (f'<ul class="docs">{itens}</ul><h2>Todas as versões publicadas</h2>{lista_antigas}'
             '<p>O Termo do Piloto Cliente Fundador é assinado à parte, com os dados de cada cliente.</p>')
    meta = "Rascunho" if rascunho else f"Em vigor desde {vig_br}"
    (LEGAL / "index.html").write_text(pagina("Documentos do ROTAV3", corpo, dados, meta, rascunho), encoding="utf-8")
    (LEGAL / "versoes.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(("RASCUNHO — " if rascunho else "") + ", ".join(f"{k} v{v['versao']}" for k, v in manifesto["docs"].items()))


if __name__ == "__main__":
    main()
