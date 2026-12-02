// Peso por pedido (02/12/2026): com um veículo só, a viagem pode levar só os pedidos de uma faixa de peso
// ("até 100 kg" para a Fiorino, "a partir de 500 kg" para o caminhão). "A partir de" inclui o número,
// "no máximo" também. Pedido sem peso na nota não entra numa faixa. Guardado por tipo de veículo. Dados inventados.
const { chromium } = require('playwright');
const path = require('path');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const J = JSON.stringify;
const CD = { nome: 'CD Guarulhos', lat: -23.4245, lng: -46.3877 };
const ped = (nf, lat, lng, extra) => ({ nf, tipo: 'entrega', dest: 'Cliente ' + nf, cidade: 'Guarulhos', uf: 'SP', status: 'pendente',
  geoStatus: 'ok', geoPrec: 'numero', cep: '07010000', endereco: 'Rua Teste, ' + nf, lat, lng, itens: 2, ...extra });
const seed = seedEmpresa({
  config: { deposito: CD },
  pedidos_rota: {
    P1: ped('7001', -23.45, -46.53, { peso: 20 }),
    P2: ped('7002', -23.43, -46.50, { peso: 80 }),
    P3: ped('7003', -23.41, -46.47, { peso: 250 }),
    P4: ped('7004', -23.47, -46.44, { peso: 400 }),
    P5: ped('7005', -23.39, -46.52, { peso: 600 }),
    P6: ped('7006', -23.44, -46.41, { peso: 1200 }),
    P7: ped('7007', -23.46, -46.49, {}),                 // nota sem peso
    P8: ped('7008', -23.42, -46.45, { peso: 500 }),      // exatamente 500: entra em "a partir de 500"
  },
});
const init = (sd) => { window.__FAKE = { user: { uid: 'uid-ana', email: 'ana@empresa.com.br', getIdToken: async () => 'T' }, db: sd }; };
let enviados = [];
const rotasHttp = async (c) => {
  await c.route(/nominatim|viacep|maps\.googleapis|railway\.app\/(tracado|avaliar|geocode)/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  await c.route(/railway\.app\/solve/, (r) => {
    const body = JSON.parse(r.request().postData()), v = body.veiculos[0];
    enviados = body.pedidos.map((x) => x.id);
    r.fulfill({ contentType: 'application/json', body: J({ routes: [{ veiculo: v.nome, veiculo_id: v.id, pedidos: body.pedidos, km: 20, mins: 120 }],
      nao_alocados: [], fonte_distancia: 'OSRM', maior_que_bau: [] }) });
  });
};
const sem = (t) => (t || '').replace(/\s+/g, ' ').trim();
const nota = async (p) => sem(await p.textContent('#cap-peso-nota'));
const marcado = (p, txt) => p.getAttribute(`#cap-peso-chips button:has-text("${txt}")`, 'aria-pressed');

(async () => {
  const b = await chromium.launch();
  const { ctx, p, errs } = await open(b, 'index.html', 1280, 900, init, false, seed, rotasHttp);
  const alertas = []; p.on('dialog', (d) => { alertas.push(d.message()); d.accept(); });
  await p.evaluate(() => window.irParaPagina('roteirizacao')); await p.waitForTimeout(400);
  await p.evaluate(() => window.selVeicD('fiorino')); await p.waitForTimeout(250);

  // campos e botões
  const chips = await p.$$eval('#cap-peso-chips button', (l) => l.map((x) => x.textContent));
  ok(J(chips) === J(['Qualquer peso', 'até 30 kg', 'até 100 kg', 'até 300 kg', 'a partir de 500 kg']), 'botões de peso: ' + J(chips));
  ok((await p.inputValue('#cap-kgmin-d')) === '' && (await p.inputValue('#cap-kgmax-d')) === '' && (await marcado(p, 'Qualquer peso')) === 'true',
    'Fiorino começa com qualquer peso marcado');
  ok(/^Qualquer peso\. Escolha uma faixa/.test(await nota(p)), 'sem faixa: a nota explica');

  // até 100 kg
  await p.click('#cap-peso-chips button:has-text("até 100 kg")'); await p.waitForTimeout(100);
  ok((await p.inputValue('#cap-kgmax-d')) === '100' && (await p.inputValue('#cap-kgmin-d')) === '' && (await marcado(p, 'até 100 kg')) === 'true' && (await marcado(p, 'Qualquer peso')) === 'false',
    '"até 100 kg" preenche o máximo e fica marcado');
  let n = await nota(p);
  ok(n === 'Na faixa até 100 kg: 2 de 8 pedidos (100 kg). Ficam fora desta viagem: 5 com mais de 100 kg (2.950 kg), 1 sem peso na nota. Continuam pendentes para a próxima. O pedido sem peso só entra numa faixa depois de informar o peso.',
    'a nota conta na hora quem entra e quem fica fora: ' + n);
  await p.fill('#cap-kg-d', '650'); await p.fill('#cap-maxped-d', '');
  await p.click('text=Continuar →'); await p.waitForTimeout(250);
  const conf = sem(await p.textContent('#confirm-details-d'));
  ok(/Nesta viagem: 2 entregas pendentes/.test(conf), 'confirmação conta só os 2 leves: ' + conf.slice(0, 120));
  ok(/6 pedidos ficam fora deste veículo: 5 com mais de 100 kg por pedido, 1 sem peso na nota\. Continuam pendentes para a próxima viagem\. Ver quais/.test(conf), 'confirmação diz quem fica fora e por quê');
  ok(J(await p.evaluate(() => JSON.parse(localStorage.getItem('rotav3_kgmax')))) === '{"fiorino":100}', 'o máximo fica guardado para a Fiorino');
  await p.click('#confirm-details-d button:has-text("Ver quais")'); await p.waitForTimeout(200);
  let corpo = sem(await p.textContent('#par-corpo'));
  ok(sem(await p.textContent('#par-tit')) === '6 pedidos ficam fora deste veículo' && /NF 7006.*1\.200 kg, mais que o máximo de 100 kg por pedido/.test(corpo)
    && /NF 7007.*sem peso na nota: com uma faixa de peso, só entra depois de informar o peso/.test(corpo), '"Ver quais" lista cada um com o motivo');
  await p.keyboard.press('Escape'); await p.waitForTimeout(150);
  await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(1500);
  ok(J(enviados.sort()) === J(['P1', 'P2']), 'o cálculo da Fiorino recebe só os 2 leves: ' + J(enviados));

  // a partir de 500 kg (inclui o de 500)
  await p.evaluate(() => window.renderVeiculosD()); await p.waitForTimeout(200);
  await p.evaluate(() => window.selVeicD('toco')); await p.waitForTimeout(150);
  ok((await p.inputValue('#cap-kgmax-d')) === '' && (await marcado(p, 'Qualquer peso')) === 'true', 'Toco começa sem faixa (o 100 é da Fiorino)');
  await p.click('#cap-peso-chips button:has-text("a partir de 500 kg")'); await p.waitForTimeout(100);
  n = await nota(p);
  ok((await p.inputValue('#cap-kgmin-d')) === '500' && n === 'Na faixa a partir de 500 kg: 3 de 8 pedidos (2.300 kg). Ficam fora desta viagem: 4 com menos de 500 kg (750 kg), 1 sem peso na nota. Continuam pendentes para a próxima. O pedido sem peso só entra numa faixa depois de informar o peso.',
    '"a partir de 500 kg" inclui o pedido de 500: ' + n);
  await p.fill('#cap-kg-d', '8000');
  await p.click('text=Continuar →'); await p.waitForTimeout(250);
  ok(/Nesta viagem: 3 entregas pendentes/.test(sem(await p.textContent('#confirm-details-d'))), 'confirmação do Toco: 3 pesados');
  await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(1500);
  ok(J(enviados.sort()) === J(['P5', 'P6', 'P8']), 'o cálculo do Toco recebe 500, 600 e 1.200 kg: ' + J(enviados));
  ok(J(await p.evaluate(() => JSON.parse(localStorage.getItem('rotav3_kgmin')))) === '{"toco":500}', 'o mínimo fica guardado para o Toco');

  // faixa digitada, com milhar e decimal do jeito brasileiro
  await p.evaluate(() => window.renderVeiculosD()); await p.waitForTimeout(200);
  await p.evaluate(() => window.selVeicD('toco')); await p.waitForTimeout(150);
  ok((await p.inputValue('#cap-kgmin-d')) === '500', 'Toco de novo: volta com 500');
  await p.fill('#cap-kgmin-d', '100'); await p.fill('#cap-kgmax-d', '1.500'); await p.dispatchEvent('#cap-kgmax-d', 'input'); await p.waitForTimeout(100);
  n = await nota(p);
  ok(/^Na faixa de 100 kg a 1\.500 kg: 5 de 8 pedidos \(2\.950 kg\)\./.test(n) && (await marcado(p, 'a partir de 500 kg')) === 'false', '"1.500" vale mil e quinhentos: ' + n);
  await p.fill('#cap-kgmax-d', '12,5'); await p.dispatchEvent('#cap-kgmax-d', 'input'); await p.waitForTimeout(100);
  ok(/^O mínimo \(100 kg\) passa do máximo \(12,5 kg\)/.test(await nota(p)), 'decimal com vírgula e mínimo maior que o máximo: avisa');
  alertas.length = 0; await p.fill('#cap-kg-d', '8000');
  await p.click('text=Continuar →'); await p.waitForTimeout(200);
  ok(alertas.some((a) => a === 'Peso por pedido: o mínimo (100 kg) passa do máximo (12,5 kg). Confira os dois números.') && await p.isVisible('#rot-step-cap'), 'e não deixa continuar');
  await p.fill('#cap-kgmax-d', 'abc'); await p.dispatchEvent('#cap-kgmax-d', 'input'); await p.waitForTimeout(100);
  ok(/^Escreva o peso em kg, como 300 ou 1\.500/.test(await nota(p)), 'texto no lugar do número: pede o peso em kg');
  await p.fill('#cap-kgmax-d', ''); await p.fill('#cap-kgmin-d', '5000'); await p.dispatchEvent('#cap-kgmin-d', 'input');
  alertas.length = 0;
  await p.click('text=Continuar →'); await p.waitForTimeout(200);
  ok(alertas.some((a) => a === 'Nenhum pedido desta viagem entra neste veículo: 7 com menos de 5.000 kg, 1 sem peso na nota. Diminua o peso mínimo por pedido ou informe o peso nos pedidos.'),
    'mínimo alto demais: avisa e diz o que fazer: ' + J(alertas));
  await p.click('#cap-peso-chips button:has-text("Qualquer peso")'); await p.waitForTimeout(100);
  ok((await p.inputValue('#cap-kgmin-d')) === '' && (await p.inputValue('#cap-kgmax-d')) === '' && (await marcado(p, 'Qualquer peso')) === 'true', '"Qualquer peso" limpa os dois campos');
  await p.click('text=Continuar →'); await p.waitForTimeout(250);
  ok(/Nesta viagem: 8 entregas pendentes/.test(sem(await p.textContent('#confirm-details-d'))) && J(await p.evaluate(() => JSON.parse(localStorage.getItem('rotav3_kgmin')))) === '{}',
    'sem faixa: os 8 entram (o sem peso conta como antes) e o mínimo do Toco é apagado');

  // vários veículos: a faixa não aparece
  await p.evaluate(() => window.renderVeiculosD()); await p.waitForTimeout(200);
  await p.evaluate(() => window.selFrotaD()); await p.waitForTimeout(200);
  ok(await p.evaluate(() => document.getElementById('cap-peso-wrap').hidden), 'vários veículos: o peso por pedido some');
  ok(!errs.length, 'notebook sem erros no console ' + J(errs.slice(0, 3)));
  await p.evaluate(() => window.renderVeiculosD()); await p.waitForTimeout(200);
  await p.evaluate(() => window.selVeicD('fiorino')); await p.waitForTimeout(200);
  await p.locator('#cap-peso-wrap').scrollIntoViewIfNeeded();
  await p.screenshot({ path: path.join(__dirname, 'peso-pedido-1280.png') });
  await ctx.close();

  // celular
  const c2 = await open(b, 'index.html', 390, 844, init, true, seed, rotasHttp);
  const q = c2.p;
  await q.evaluate(() => window.irParaPagina('roteirizacao')); await q.waitForTimeout(400);
  await q.evaluate(() => window.selVeicD('fiorino')); await q.waitForTimeout(250);
  await q.tap('#cap-peso-chips button:has-text("até 300 kg")'); await q.waitForTimeout(150);
  await q.locator('#cap-peso-wrap').scrollIntoViewIfNeeded();
  const lay = await q.evaluate(() => { const w = document.getElementById('cap-peso-wrap').getBoundingClientRect(); return { r: w.right, sw: document.documentElement.scrollWidth,
    alt: Math.min(...[...document.querySelectorAll('#cap-peso-chips button')].map((x) => x.getBoundingClientRect().height)),
    inp: Math.min(...['cap-kgmin-d', 'cap-kgmax-d'].map((i) => document.getElementById(i).getBoundingClientRect().width)) }; });
  ok(lay.r <= 390 && lay.sw <= 390 && lay.alt >= 24 && lay.inp >= 120, 'celular: campos e botões cabem na tela: ' + J(lay));
  ok(/^Na faixa até 300 kg: 3 de 8 pedidos \(350 kg\)\./.test(sem(await q.textContent('#cap-peso-nota'))), 'celular: a nota conta os 3 até 300 kg');
  await q.screenshot({ path: path.join(__dirname, 'peso-pedido-390.png') });
  ok(!c2.errs.length, 'celular sem erros no console ' + J(c2.errs.slice(0, 3)));
  await c2.ctx.close();
  await b.close();
  console.log(falhas ? `\n${falhas} falha(s)` : '\ntudo certo');
  process.exit(falhas ? 1 : 0);
})();
