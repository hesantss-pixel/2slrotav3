#!/usr/bin/env python3
"""Ensaio da cópia e da restauração neste computador, sem internet e com dados de DEMONSTRAÇÃO.

    python ferramentas/backup/ensaio_local.py [empresas] [pedidos por empresa] [fotos]

Sobe dois bancos locais (backend/tests/rtdb_local.py): um faz o papel da produção e o outro o do
projeto de teste. Passa pelo mesmo código do servidor: copia, tranca, abre, restaura, compara campo
a campo, volta uma empresa só e repõe as fotos. O ensaio num Firebase de verdade é o botão "Fazer
ensaio de restauração" da página Acessos (docs/restauracao.md)."""
import json
import os
import random
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(RAIZ, "backend"), os.path.join(RAIZ, "backend", "tests")]
import backup  # noqa: E402
import entrada  # noqa: E402
import restauro  # noqa: E402
from rtdb_local import BancoLocal  # noqa: E402

CIDADES = ("São Paulo", "Guarulhos", "Arujá", "Mogi das Cruzes", "Suzano", "Osasco")


def demonstracao(n_emp, n_ped, n_fotos, rnd):
    agora = int(time.time() * 1000)
    d = {"acesso": {}, "membros": {}, "empresas": {}, "entregador": {}}
    fotos_faltam = n_fotos
    for e in range(n_emp):
        eid = f"demo{e + 1}"
        d["acesso"][f"u{e}"], d["membros"][f"u{e}"] = True, eid
        ped = {}
        for i in range(n_ped):
            tipo = "coleta" if i % 4 == 0 else "entrega"
            ped[("C_" if tipo == "coleta" else "") + f"{900000 + i}"] = {
                "nf": str(900000 + i), "tipo": tipo, "cliente": f"Cliente de demonstração {i}", "cidade": rnd.choice(CIDADES),
                "peso": round(rnd.uniform(1, 800), 2), "volumes": rnd.randint(1, 40), "urgente": i % 17 == 0,
                "lat": round(rnd.uniform(-23.7, -23.3), 6), "lng": round(rnd.uniform(-46.8, -46.2), 6), "status": "pendente",
                "itens": [{"d": "caixa", "cm": [rnd.randint(10, 90) for _ in range(3)]} for _ in range(rnd.randint(1, 3))]}
        rotas = {}
        for r in range(n_ped // 20):
            tok = "".join(rnd.choices("abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=24))
            paradas = [{"nf": str(900000 + r * 20 + k), "ordem": k + 1} for k in range(20)]
            rotas[f"rota{r}"] = {"token": tok, "paradas": paradas, "km": round(rnd.uniform(20, 180), 1)}
            link = {"eid": eid, "expira": agora + (r - 5) * 864e5, "paradas": paradas,
                    "baixas": {str(k): {"status": "feito", "hora": agora - k * 1000, "temFoto": True} for k in range(20)},
                    "trilha": {f"k{k}": {"lat": -23.5, "lng": -46.5, "t": agora - k * 45000} for k in range(200)}}
            if fotos_faltam > 0:
                n = min(20, fotos_faltam)
                link["fotos"] = {str(k): "data:image/jpeg;base64," + "".join(rnd.choices("ABCDEFGHabcdefgh01234567+/", k=1200)) * 100
                                 for k in range(n)}
                fotos_faltam -= n
            d["entregador"][tok] = link
        d["empresas"][eid] = {"info": {"nome": f"Transportadora de demonstração {e + 1}"}, "pedidos_rota": ped, "rotas_confirmadas": rotas}
    return d


class Caixa:
    """Faz o papel do Resend: guarda os e-mails em vez de mandar."""
    def __init__(self):
        self.envios = []

    def enviar(self, para, assunto, texto, anexos=None, chave_unica=""):
        self.envios.append(anexos[0] if anexos else None)
        return True, "ok"


def main():
    n_emp, n_ped, n_fotos = (int(x) for x in (sys.argv[1:] + ["3", "2000", "300"][len(sys.argv) - 1:]))
    dados = demonstracao(n_emp, n_ped, n_fotos, random.Random(7))
    with BancoLocal("a") as prod, BancoLocal("b") as teste:
        prod.semear(dados)
        antes = prod.dados()
        b, d = entrada.Banco(prod.url, "a", tempo_ler=60, tempo_gravar=180), entrada.Banco(teste.url, "b", tempo_ler=60, tempo_gravar=180)

        r = restauro.ensaiar(b, d, "senha só do ensaio")
        print("1. Ensaio completo:", json.dumps(r, ensure_ascii=False))

        caixa = Caixa()
        t = time.monotonic()
        c1, c2 = backup.fazer_automatico(b, caixa, "x@x", "s"), backup.fazer_fotos(b, caixa, "x@x", "s")
        print(f"2. Cópia do dia: dados {c1['bytes'] / 1e6:.1f} MB; {c2['fotos']} fotos em {c2['partes']} arquivo(s), "
              f"{c2['bytes'] / 1e6:.1f} MB; {time.monotonic() - t:.1f} s")

        # desastre: a produção perde tudo; volta só com o que chegou por e-mail
        t = time.monotonic()
        prod.semear({})
        for i, anexo in enumerate(caixa.envios):
            tipo, conteudo = restauro.abrir(anexo[1], ["s"])
            if tipo == "dados":
                conteudo.pop("seguranca", None)
                restauro._gravar_tudo(b, conteudo)
            else:
                restauro.voltar_fotos(b, conteudo)
        dif = restauro.diferencas(antes, {k: v for k, v in prod.dados().items() if k != "seguranca"})
        print(f"3. Banco inteiro perdido e refeito só com os e-mails, fotos incluídas: "
              f"{'igual ao original' if not dif else 'DIFERENTE ' + str(dif)}; {time.monotonic() - t:.1f} s")
        return 0 if r["ok"] and c1["ok"] and c2["ok"] and not dif else 1


if __name__ == "__main__":
    sys.exit(main())
