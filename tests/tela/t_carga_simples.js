// Cubagem sem desenho e combustível de cada operação (28/11/2026).
//  - montar no mapa: sem o 3D; a barrinha do volume enche como a do peso;
//  - plano de carga: barras de peso e volume e a ordem para carregar, sem desenho de caixas;
//  - custos: avisa enquanto os números são de referência; depois de salvar, mostra a data.
// Dados inventados.
const { chromium } = require('playwright');
const path = require('path');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const J = JSON.stringify;
const CD = { nome: 'CD Guarulhos', lat: -23.4245, lng: -46.3877 };
const ped = (nf, lat, lng, m3) => ({ nf, tipo: 'entrega', dest: 'Cliente ' + nf, cidade: 'Guarulhos', uf: 'SP', status: 'pendente', peso: 300, itens: 4,
  geoStatus: 'ok', geoPrec: 'numero', cep: '07010000', endereco: 'Rua Teste, ' + nf, lat, lng, m3, m3Fonte: 'nota' });
const seed = seedEmpresa({
  config: { deposito: CD },
  pedidos_rota: { A: ped('7001', -23.45, -46.53, 2), B: ped('7002', -23.43, -46.50, 3), C: ped('7003', -23.41, -46.47, 1.5) },
});
const init = (sd) => { window.__FAKE = { user: { uid: 'uid-ana', email: 'ana@empresa.com.br', getIdToken: async () => 'T' }, db: sd }; };
const rotasHttp = async (c) => {
  await c.route(/nominatim|viacep|maps\.googleapis|railway\.app\/(tracado|avaliar|geocode)/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  await c.route(/railway\.app\/solve/, (r) => {
    const body = JSON.parse(r.request().postData()), v = body.veiculos[0];
    r.fulfill({ contentType: 'application/json', body: J({ routes: [{ veiculo: v.nome, veiculo_id: v.id, pedidos: body.pedidos, km: 20, mins: 120 }], nao_alocados: [], fonte_distancia: 'OSRM' }) });
  });
};
const sem = (t) => (t || '').replace(/\s+/g, ' ').trim();
const larg = (p, sel) => p.$eval(sel, (e) => parseFloat(e.style.width));

(async () => {
  const b = await chromium.launch();
  const { ctx, p, errs } = await open(b, 'index.html', 1280, 900, init, false, seed, rotasHttp);
  p.on('dialog', (d) => d.accept());
  await p.evaluate(() => window.irParaPagina('roteirizacao')); await p.waitForTimeout(400);
  await p.evaluate(() => window.selVeicD('vuc')); await p.waitForTimeout(200);
  await p.fill('#cap-kg-d', '3000'); await p.fill('#cap-m3-d', '20'); await p.selectOption('#cap-aprov-d', '100'); await p.fill('#cap-maxped-d', '10');
  await p.click('text=Continuar →'); await p.waitForTimeout(200);

  // montar no mapa
  await p.click('text=Montar eu mesmo no mapa'); await p.waitForTimeout(700);
  ok(!(await p.$('#man-3d')) && !(await p.$('canvas')), 'montar no mapa: sem o painel 3D e sem desenho');
  ok(!(await p.$eval('#man-vol', (e) => e.hidden)) && (await larg(p, '#man-trilho-m3 > i')) === 0, 'barrinha do volume aparece vazia');
  await p.click('#mapa-manual .leaflet-marker-icon .pino:not(.cd) >> nth=0'); await p.waitForTimeout(300);
  await p.click('#mapa-manual .leaflet-marker-icon .pino:not(.cd):not(.sel) >> nth=0'); await p.waitForTimeout(300);
  const w = await larg(p, '#man-trilho-m3 > i'), wk = await larg(p, '#man-trilho > i');
  ok(w > 0 && wk > 0 && /m³/.test(await p.textContent('#man-m3')), 'com 2 paradas, as barrinhas de peso e de volume enchem: ' + J({ w, wk, m3: sem(await p.textContent('#man-m3')) }));

  // plano de carga a partir do resultado
  await p.evaluate(() => window.manVoltar()); await p.waitForTimeout(200);
  await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(1500);
  const res = sem(await p.textContent('#rot-step-results'));
  ok(!/formato das caixas|centro de gravidade|3D/i.test(res), 'resultado sem conferência pelo formato, centro de gravidade ou 3D');
  ok(/Preço do combustível e salários de referência: ajuste em Custos/.test(res), 'custo da rota avisa que usa valores de referência');
  await p.click('text=Plano de carga'); await p.waitForTimeout(300);
  const corpo = sem(await p.textContent('#plano-corpo'));
  ok(!(await p.$('#plano-corpo canvas')) && !(await p.$('#plano-corpo svg')) && !(await p.$('#plano-corpo .plano-aba')), 'plano de carga sem desenho de caixas');
  ok((await p.$$('#plano-corpo .plano-barra')).length === 2 && /Peso 900 \/ 3\.000 kg/.test(corpo) && /Volume 6,5 \/ 20 m³/.test(corpo), 'plano: barras de peso e volume: ' + corpo.slice(0, 160));
  const ordem = await p.$$eval('#plano-corpo table >> nth=0 >> tbody tr', (r) => r.length);
  ok(ordem === 3 && /Ordem para carregar/.test(corpo), 'plano: a ordem para carregar continua');
  await p.screenshot({ path: path.join(__dirname, 'plano-barras-1280.png') });
  await p.click('#modal-plano .modal-close'); await p.waitForTimeout(150);

  // custos
  await p.evaluate(() => window.abrirCustos()); await p.waitForTimeout(200);
  ok(/Ainda com valores de referência/.test(await p.textContent('#cus-corpo')) && /Combustível que a operação paga/.test(await p.textContent('#cus-corpo')), 'janela de custos: avisa que são valores de referência');
  await p.fill('#cus-diesel', '6,10'); await p.click('#modal-custos .btn-modal-primary'); await p.waitForTimeout(400);
  const salvo = await p.evaluate(() => window.__FAKE.db.empresas.emp1.config.custos);
  ok(salvo && salvo.diesel === 6.1 && salvo.atualizado > 0, 'salva o diesel da operação com a data: ' + J({ diesel: salvo && salvo.diesel, atualizado: !!(salvo && salvo.atualizado) }));
  ok(!/salários de referência/.test(sem(await p.textContent('#rot-step-results'))), 'depois de salvar, o resultado não fala mais em referência');
  await p.evaluate(() => window.abrirCustos()); await p.waitForTimeout(200);
  ok(/Números desta operação, atualizados em \d\d\/\d\d\/\d{4}/.test(sem(await p.textContent('#cus-corpo'))), 'janela mostra quando foi atualizado');
  ok(!errs.length, 'sem erros no console ' + J(errs.slice(0, 3)));
  await ctx.close();

  const c2 = await open(b, 'index.html', 390, 844, init, true, seed, rotasHttp);
  await c2.p.evaluate(() => window.abrirCustos()); await c2.p.waitForTimeout(250);
  const sw = await c2.p.evaluate(() => document.documentElement.scrollWidth);
  ok(sw <= 390, 'celular: janela de custos cabe na tela: ' + sw);
  await c2.p.screenshot({ path: path.join(__dirname, 'custos-390.png') });
  await c2.ctx.close();
  await b.close();
  console.log(falhas ? `\n${falhas} falha(s)` : '\ntudo certo');
  process.exit(falhas ? 1 : 0);
})();
