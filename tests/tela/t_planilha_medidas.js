// Planilha com coluna de observação/medidas (28/11/2026): o sistema calcula o m³ e o tamanho das
// caixas como faz com a nota (XML e PDF). Usa uma amostra da planilha de teste de 234 pedidos.
// Dados inventados.
const { chromium } = require('playwright');
const path = require('path'), fs = require('fs'), os = require('os');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const seed = seedEmpresa({ config: { deposito: { nome: 'CD Guarulhos', lat: -23.4245, lng: -46.3877 } }, pedidos_rota: {} });
const init = (sd) => { window.__FAKE = { user: { uid: 'uid-ana', email: 'ana@empresa.com.br', getIdToken: async () => 'T' }, db: sd }; };
const CSV = '﻿NF;Tipo;Cliente;Endereço;Número;Cidade;UF;Peso (kg);Volumes;Observação\n'
  + '451007;Entrega;Bazar Paineiras Eireli;Av. Henriqueta Mendes Guerra;817;Barueri;SP;27,9;4;MED 35X35X35\n'
  + '451014;Entrega;Padaria Três Irmãos S.A.;Av. Presidente Kennedy;1862;Praia Grande;SP;70,4;7;4 CX 60X40X30 / 3 CX 35X35X35\n'
  + '451030;Coleta;Metalúrgica Aurora Ltda;Av. Industrial;1200;Santo André;SP;1450,5;2;PALETE 1,20X1,00X1,20\n'
  + '451041;Coleta;Fábrica Ipê ME;Av. Itavuvu;3000;Sorocaba;SP;120;6;BARRAS 600X20X20 - NÃO EMPILHAR\n'
  + '451050;Entrega;Loja Central Ltda;Rua Augusta;900;São Paulo;SP;15;2;SEM MEDIDA, ENTREGAR NA PORTARIA\n';
(async () => {
  const arq = path.join(os.tmpdir(), 'planilha-medidas.csv'); fs.writeFileSync(arq, CSV);
  const b = await chromium.launch();
  const { p, errs } = await open(b, 'index.html', 1280, 900, init, false, seed, async (c) => {
    await c.route(/nominatim|viacep|maps\.googleapis|railway\.app/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  });
  p.on('dialog', (d) => d.accept());
  await p.evaluate(() => window.irParaPagina('pedidos')); await p.waitForTimeout(300);
  await p.setInputFiles('#file-input', arq); await p.waitForTimeout(2500);
  const msg = (await p.textContent('#import-msg-pedidos')).replace(/\s+/g, ' ');
  ok(/5 notas importadas: 3 entregas e 2 coletas/.test(msg) && /4 notas vieram com o m³ ou as medidas no arquivo/.test(msg), 'importa as 5 e conta as que trouxeram medidas: ' + msg.slice(0, 160));
  const P = await p.evaluate(() => window.__FAKE.db.empresas.emp1.pedidos_rota);
  const por = (nf) => Object.values(P).find((o) => o.nf === nf) || {};
  ok(por('451007').m3 === 0.1715 && por('451007').m3Fonte === 'medidas' && por('451007').medidas === '35 × 35 × 35 cm' && por('451007').obsNota === 'MED 35X35X35', 'um tamanho × 4 volumes = 0,1715 m³, guarda a observação');
  ok(por('451014').m3 === 0.4166 && por('451014').cx && por('451014').cx.length === 2, 'dois tamanhos: soma de cada um × a quantidade (0,4166 m³), com as caixas');
  ok(por('451030').m3 === 2.88 && por('451030').tipo === 'coleta', 'palete em metros × 2 volumes = 2,88 m³, coleta');
  ok(por('451041').maiorCm === 600 && Math.abs(por('451041').m3 - 1.44) < 1e-9, 'barras de 6 m: maior lado 600 cm, 1,44 m³');
  ok(!por('451050').m3 && por('451050').obsNota === 'SEM MEDIDA, ENTREGAR NA PORTARIA' && !por('451050').medidasAviso, 'observação sem medida: guarda o texto e não inventa m³');
  ok(!errs.length, 'sem erros no console ' + JSON.stringify(errs.slice(0, 2)));
  await b.close();
  console.log(falhas ? `\n${falhas} falha(s)` : '\ntudo certo');
  process.exit(falhas ? 1 : 0);
})();
