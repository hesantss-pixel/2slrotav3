"""Gera a planilha de 234 pedidos de teste (128 entregas e 106 coletas) para demonstração.

Clientes e números das notas são inventados. Os endereços usam ruas e avenidas que
existem em cada cidade, com números variados, sem CEP: o sistema acha o ponto pelo
endereço (um CEP inventado poderia levar o ponto para outro lugar).
As medidas ficam na coluna "Observação", no mesmo formato das notas reais. A cubagem vem
calculada nas colunas "Cubagem (m³)" e "Peso cubado (kg)" (fator 300 kg/m³, o rodoviário).

Uso: python3 gerar_234.py saida.xlsx
"""
import random
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

R = random.Random(20261128)

# (cidade, quantidade, [(rua, número máximo), ...])
REGIOES = [
    ("Guarulhos", 30, [("Av. Monteiro Lobato", 4500), ("Av. Tiradentes", 3000), ("Av. Paulo Faccini", 1800),
                       ("Rua Dom Pedro II", 900), ("Av. Salgado Filho", 3000), ("Av. Otávio Braga de Mesquita", 3500),
                       ("Av. Santos Dumont", 2500), ("Av. Emílio Ribas", 1500), ("Rua Sete de Setembro", 600),
                       ("Av. Bartolomeu de Carlos", 600), ("Av. Doutor Timóteo Penteado", 4500),
                       ("Av. Benjamin Harris Hunnicutt", 2500), ("Av. Guarulhos", 4000), ("Rua Felício Marcondes", 500),
                       ("Av. Esperança", 1000)]),
    ("São Paulo", 60, [("Rua Vinte e Cinco de Março", 1100), ("Rua Florêncio de Abreu", 900), ("Av. Ipiranga", 1200),
                       ("Rua da Consolação", 3000), ("Rua Augusta", 2500), ("Av. Celso Garcia", 5000),
                       ("Av. Aricanduva", 5500), ("Av. Sapopemba", 9000), ("Av. Conselheiro Carrão", 3000),
                       ("Rua Tuiuti", 2500), ("Av. Amador Bueno da Veiga", 4000), ("Av. Marechal Tito", 6000),
                       ("Av. São Miguel", 7000), ("Av. Itaquera", 8000), ("Rua Siqueira Bueno", 2000),
                       ("Av. Cruzeiro do Sul", 3000), ("Rua Voluntários da Pátria", 4500),
                       ("Av. Engenheiro Caetano Álvares", 6000), ("Av. Imirim", 4000), ("Av. Inajar de Souza", 5000),
                       ("Av. General Ataliba Leonel", 3500), ("Av. Tucuruvi", 1000), ("Rua Alfredo Pujol", 1500),
                       ("Av. Brigadeiro Faria Lima", 4000), ("Rua Teodoro Sampaio", 2500),
                       ("Av. Francisco Matarazzo", 1700), ("Av. Rebouças", 3500), ("Rua Clélia", 2000),
                       ("Av. Corifeu de Azevedo Marques", 5000), ("Av. Pompeia", 2000), ("Rua Guaicurus", 1500),
                       ("Av. Santo Amaro", 6000), ("Av. Interlagos", 7000), ("Av. Jabaquara", 3000),
                       ("Av. Washington Luís", 6000), ("Av. Cupecê", 6000), ("Estrada de Itapecerica", 5000),
                       ("Av. Guarapiranga", 2000), ("Rua Domingos de Morais", 3000),
                       ("Av. Engenheiro Armando de Arruda Pereira", 5000), ("Av. do Cursino", 3000),
                       ("Av. Nossa Senhora do Sabará", 5000)]),
    ("Santo André", 7, [("Av. Industrial", 2000), ("Av. Portugal", 1500), ("Av. Dom Pedro II", 2500),
                        ("Av. Pereira Barreto", 2000), ("Rua Coronel Oliveira Lima", 1000), ("Av. dos Estados", 6000),
                        ("Av. Queirós dos Santos", 1500)]),
    ("São Bernardo do Campo", 7, [("Av. Kennedy", 1500), ("Rua Marechal Deodoro", 2500),
                                  ("Av. Senador Vergueiro", 4500), ("Av. Lucas Nogueira Garcez", 4500),
                                  ("Av. Pery Ronchetti", 2000), ("Rua Jurubatuba", 1500)]),
    ("São Caetano do Sul", 4, [("Av. Goiás", 3000), ("Rua Manoel Coelho", 900), ("Av. Presidente Kennedy", 3000)]),
    ("Diadema", 4, [("Av. Fábio Eduardo Ramos Esquível", 3000), ("Av. Alda", 1500), ("Av. Piraporinha", 1500)]),
    ("Mauá", 3, [("Av. Barão de Mauá", 6000), ("Av. Itapark", 2000)]),
    ("Osasco", 7, [("Av. dos Autonomistas", 5000), ("Rua Antônio Agú", 1000), ("Av. Maria Campos", 1500),
                   ("Rua Primitiva Vianco", 1000), ("Av. Visconde de Nova Granada", 1500)]),
    ("Barueri", 5, [("Alameda Rio Negro", 1000), ("Alameda Araguaia", 2500), ("Av. Henriqueta Mendes Guerra", 1000)]),
    ("Carapicuíba", 3, [("Av. Inocêncio Seráfico", 4000), ("Av. Rui Barbosa", 3000)]),
    ("Cotia", 2, [("Av. Professor Manoel José Pedroso", 3000)]),
    ("Itapevi", 1, [("Av. Rubens Caramez", 2000)]),
    ("Mogi das Cruzes", 9, [("Av. Voluntário Fernando Pinheiro Franco", 2500), ("Rua Doutor Deodato Wertheimer", 2000),
                            ("Av. Francisco Ferreira Lopes", 4000), ("Av. Japão", 2500),
                            ("Av. Vereador Narciso Yague Guimarães", 1500)]),
    ("Suzano", 6, [("Rua General Francisco Glicério", 1500), ("Av. Armando Salles de Oliveira", 2500),
                   ("Av. Mogi das Cruzes", 2000), ("Rua Benjamin Constant", 800)]),
    ("Itaquaquecetuba", 4, [("Av. Ítalo Adami", 3000)]),
    ("Arujá", 3, [("Av. João Manoel", 3000)]),
    ("Campinas", 12, [("Av. Francisco Glicério", 1500), ("Av. Orosimbo Maia", 2500), ("Av. Júlio de Mesquita", 1000),
                      ("Rua Barão de Jaguara", 1500), ("Av. John Boyd Dunlop", 6000), ("Av. Brasil", 2500),
                      ("Av. das Amoreiras", 5000), ("Av. Moraes Salles", 2000),
                      ("Av. Governador Pedro de Toledo", 2000), ("Av. Lix da Cunha", 1500)]),
    ("Valinhos", 2, [("Av. Invernada", 1500), ("Av. Dom Nery", 1000)]),
    ("Hortolândia", 2, [("Av. Olívio Franceschini", 3000)]),
    ("Sumaré", 1, [("Av. Rebouças", 4000)]),
    ("Americana", 2, [("Av. Brasil", 2500), ("Av. Paschoal Ardito", 3000)]),
    ("Indaiatuba", 2, [("Av. Presidente Vargas", 3000), ("Av. Conceição", 2000)]),
    ("Paulínia", 1, [("Av. José Paulino", 3000)]),
    ("Jundiaí", 7, [("Av. Jundiaí", 1500), ("Rua Barão de Jundiaí", 1500), ("Av. Nove de Julho", 3500),
                    ("Av. Antônio Frederico Ozanam", 7000)]),
    ("Atibaia", 3, [("Av. Jerônimo de Camargo", 2500), ("Av. São João", 1500)]),
    ("Bragança Paulista", 3, [("Av. Antônio Pires Pimentel", 3000), ("Rua Coronel Teófilo Leme", 1500)]),
    ("Mairiporã", 1, [("Av. Tabelião Passarella", 1000)]),
    ("Sorocaba", 7, [("Av. General Carneiro", 3000), ("Av. Dom Aguirre", 5000), ("Av. Itavuvu", 6000),
                     ("Rua da Penha", 1500), ("Av. Ipanema", 6000), ("Av. São Paulo", 3000)]),
    ("Itu", 3, [("Av. Doutor Ermelindo Maffei", 2000), ("Rua Floriano Peixoto", 1000), ("Av. Galileu Bicudo", 3000)]),
    ("Votorantim", 2, [("Av. Trinta e Um de Março", 2000)]),
    ("São José dos Campos", 7, [("Av. São João", 2500), ("Av. Andrômeda", 3000), ("Av. Doutor Nelson D'Ávila", 2500),
                                ("Rua Sete de Setembro", 600), ("Av. Cidade Jardim", 3000), ("Av. Cassiano Ricardo", 1500)]),
    ("Jacareí", 3, [("Av. Siqueira Campos", 1500), ("Rua Barão de Jacareí", 1200)]),
    ("Taubaté", 3, [("Av. Independência", 2500), ("Rua Visconde do Rio Branco", 600)]),
    ("Caçapava", 1, [("Av. Henry Nestlé", 2000)]),
    ("Pindamonhangaba", 1, [("Av. Nossa Senhora do Bom Sucesso", 3000)]),
    ("Santos", 7, [("Av. Ana Costa", 600), ("Av. Conselheiro Nébias", 900), ("Av. Bartolomeu de Gusmão", 200),
                   ("Rua Quinze de Novembro", 200), ("Av. Pedro Lessa", 3000), ("Av. Senador Pinheiro Machado", 1000)]),
    ("São Vicente", 3, [("Rua Frei Gaspar", 1500), ("Av. Antônio Emmerich", 1500)]),
    ("Guarujá", 3, [("Av. Dom Pedro I", 3000), ("Av. Puglisi", 1500), ("Av. Santos Dumont", 5000)]),
    ("Praia Grande", 2, [("Av. Presidente Costa e Silva", 3000), ("Av. Presidente Kennedy", 9000)]),
    ("Cubatão", 1, [("Av. Nove de Abril", 3000)]),
]
assert sum(q for _, q, _ in REGIOES) == 234, sum(q for _, q, _ in REGIOES)

# nomes inventados
ENTREGA = ["Mercado", "Farmácia", "Padaria", "Loja", "Auto Peças", "Papelaria", "Pet Shop", "Restaurante", "Casa de Tintas",
           "Material de Construção", "Ótica", "Clínica", "Empório", "Hortifruti", "Bazar", "Elétrica", "Ferragens", "Drogaria",
           "Distribuidora", "Atacadão"]
COLETA = ["Indústria", "Fábrica", "Metalúrgica", "Têxtil", "Cosméticos", "Alimentos", "Embalagens", "Plásticos", "Química",
          "Gráfica", "Moveleira", "Confecções", "Componentes", "Tecnologia", "Comércio"]
SOBRENOME = ["Bela Vista", "Primavera", "Estrela", "Aurora", "Horizonte", "Progresso", "Vale Verde", "Aliança", "União",
             "Nova Era", "Santa Clara", "Bom Jesus", "Monte Alto", "Rio Claro", "Sol Nascente", "Boa Esperança", "Ipê",
             "Jacarandá", "Paineiras", "Três Irmãos", "São Jorge", "Pioneira", "Continental", "Paulista", "Central"]
SUFIXO = ["Ltda", "ME", "Eireli", "Comércio Ltda", "S.A."]

# caixas pequenas (cm) e kg por caixa
PEQ = [((30, 20, 20), (2, 8)), ((40, 30, 25), (4, 14)), ((50, 40, 30), (6, 20)), ((60, 40, 40), (8, 25)),
       ((35, 35, 35), (5, 15)), ((45, 30, 30), (5, 16)), ((25, 25, 20), (1, 6)), ((50, 50, 50), (8, 28)),
       ((60, 40, 30), (6, 22)), ((70, 50, 40), (10, 30))]
MED = [((80, 60, 60), (25, 60)), ((100, 60, 50), (30, 70)), ((90, 70, 70), (35, 80))]


def med(c):
    return "X".join(str(v) for v in c)


def m3(c):
    return c[0] * c[1] * c[2] / 1e6


FATOR_CUB = 300   # kg por m³, o fator rodoviário mais usado


def pedido_pequeno():
    (cx, (a, b)) = R.choice(PEQ)
    if R.random() < 0.3:   # dois tamanhos
        (cx2, (a2, b2)) = R.choice(PEQ)
        while cx2 == cx:
            (cx2, (a2, b2)) = R.choice(PEQ)
        q1, q2 = R.randint(1, 6), R.randint(1, 6)
        peso = sum(R.uniform(a, b) for _ in range(q1)) + sum(R.uniform(a2, b2) for _ in range(q2))
        fmt = R.choice(["{q1}X {m1} + {q2}X {m2}", "{q1} CX {m1} / {q2} CX {m2}"])
        return q1 + q2, peso, fmt.format(q1=q1, m1=med(cx), q2=q2, m2=med(cx2)), q1 * m3(cx) + q2 * m3(cx2)
    q = R.choice([1, 1, 2, 2, 3, 4, 5, 6, 8, 10, 12])
    peso = sum(R.uniform(a, b) for _ in range(q))
    fmt = R.choice(["MED {m}", "MEDIDAS: {m} CM", "{m}", "MED {m} CM"])
    return q, peso, fmt.format(m=med(cx)), q * m3(cx)


def pedido_medio():
    (cx, (a, b)) = R.choice(MED)
    q = R.randint(3, 12)
    peso = sum(R.uniform(a, b) for _ in range(q))
    return q, peso, "MED {} CM".format(med(cx)), q * m3(cx)


def pedido_palete():
    q = R.randint(1, 4)
    alt = R.choice([1.0, 1.2, 1.4])
    peso = sum(R.uniform(250, 900) for _ in range(q))
    return q, peso, "PALETE 1,20X1,00X{:.2f}".format(alt).replace(".", ","), q * 1.2 * 1.0 * alt


def pedido_comprido():
    q = R.randint(2, 10)
    comp = R.choice([300, 400, 600])
    peso = sum(R.uniform(8, 30) for _ in range(q))
    return q, peso, "BARRAS {}X20X20 - NÃO EMPILHAR".format(comp), q * m3((comp, 20, 20))


def pedido_pesado():
    q = 1
    peso = R.uniform(300, 600)
    return q, peso, "MED 80X60X60 - MOTOR, NÃO EMPILHAR", m3((80, 60, 60))


TIPOS_CARGA = [(pedido_pequeno, 0.72), (pedido_medio, 0.13), (pedido_palete, 0.09),
               (pedido_comprido, 0.03), (pedido_pesado, 0.03)]


def sorteia_carga():
    x, acc = R.random(), 0
    for f, p in TIPOS_CARGA:
        acc += p
        if x < acc:
            return f()
    return pedido_pequeno()


def main(saida):
    linhas = []
    for cidade, qtd, ruas in REGIOES:
        for _ in range(qtd):
            rua, maxn = R.choice(ruas)
            linhas.append({"cidade": cidade, "rua": rua, "num": R.randint(10, maxn)})
    R.shuffle(linhas)
    tipos = ["Entrega"] * 128 + ["Coleta"] * 106
    R.shuffle(tipos)
    nf = 451000
    usados = set()
    for ln, tipo in zip(linhas, tipos):
        nf += R.randint(1, 9)
        while True:
            base = R.choice(COLETA if tipo == "Coleta" else ENTREGA)
            nome = f"{base} {R.choice(SOBRENOME)} {R.choice(SUFIXO)}"
            if nome not in usados:
                usados.add(nome)
                break
        q, peso, obs, vol_m3 = sorteia_carga()
        if R.random() < 0.06 and "NÃO EMPILHAR" not in obs and "PALETE" not in obs:
            obs += " - FRÁGIL"
        ln.update(nf=str(nf), tipo=tipo, cliente=nome, vol=q, peso=round(peso, 1), obs=obs,
                  m3=round(vol_m3, 4), cub=round(vol_m3 * FATOR_CUB, 1))

    wb = Workbook()
    ws = wb.active
    ws.title = "Pedidos"
    cab = ["NF", "Tipo", "Cliente", "Endereço", "Número", "Cidade", "UF", "Peso (kg)", "Volumes", "Cubagem (m³)",
           "Peso cubado (kg)", "Observação"]
    ws.append(cab)
    for ln in linhas:
        ws.append([ln["nf"], ln["tipo"], ln["cliente"], ln["rua"], ln["num"], ln["cidade"], "SP", ln["peso"], ln["vol"],
                   ln["m3"], ln["cub"], ln["obs"]])
    for row in ws.iter_rows(min_row=2, min_col=10, max_col=10):
        for c in row:
            c.number_format = "0.000"
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0D1B2E")
        c.alignment = Alignment(vertical="center")
    larg = [10, 10, 44, 42, 9, 24, 5, 11, 10, 13, 16, 46]
    for i, w in enumerate(larg):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    tot = sum(x["m3"] for x in linhas)
    print(f"cubagem total: {tot:.1f} m³; mediana por pedido: {sorted(x['m3'] for x in linhas)[len(linhas) // 2]:.3f} m³")
    wb.save(saida)
    ent = sum(1 for x in linhas if x["tipo"] == "Entrega")
    print(f"{len(linhas)} pedidos: {ent} entregas, {len(linhas) - ent} coletas -> {saida}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "pedidos-teste-234.xlsx")
