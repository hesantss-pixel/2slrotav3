// Coleta no meio do dia na CONTA DE DEMONSTRAÇÃO (pedidos de exemplo): tudo fica na tela,
// a rota de exemplo ganha a parada na ordem e o link de exemplo do motorista mostra a coleta.
const { chromium } = require('playwright');
const path = require('path');
const { open } = require('./harness');
let falhas = 0;
const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };

(async () => {
  const b = await chromium.launch();
  const seedDemo = { acesso: { 'uid-visitante': 'demo' }, demos: { 'uid-visitante': { email: 'v@x.com', criado: Date.now(), expira: Date.now() + 864e5 } } };
  const D = await open(b, 'index.html', 1440, 900, (sd) => { window.__FAKE = { user: { uid: 'uid-visitante', email: 'v@x.com', getIdToken: async () => 'T-demo' }, db: sd }; }, false, seedDemo);
  const p = D.p;
  const dialogos = [];
  p.on('dialog', (d) => { dialogos.push(d.message()); d.accept(); });
  await D.ctx.route(/railway\.app\/solve/, (r) => {
    const s = JSON.parse(r.request().postData());
    const ps = s.pedidos.filter((x) => x.tipo !== 'coleta').slice(0, 4).map((x, i) => ({ ...x, chegada_min: 600 + i * 30 }));
    r.fulfill({ contentType: 'application/json', body: JSON.stringify({ routes: [{ veiculo: 'VUC', veiculo_id: 'vuc', pedidos: ps, km: 40, mins: 240 }], nao_alocados: [], fonte_distancia: 'OSRM' }) });
  });
  let req = null;
  await D.ctx.route(/railway\.app\/sugerir-coleta/, (r) => {
    req = JSON.parse(r.request().postData());
    const v = req.veiculos[0];
    r.fulfill({ contentType: 'application/json', body: JSON.stringify({ opcoes: [{ id: v.id, depois_de: 1, desvio_min: 18, desvio_km: 5.4, chegada_coleta_min: 700,
      termino_min: 900, termino_antes_min: 882, sobra_kg: 1500, sobra_m3: null, antes_de_entregas: true, atrasa: [] }], total_que_servem: 1,
      descartados: { sem_espaco: 0, fora_do_horario: 0, jornada: 0 }, fonte_distancia: 'OSRM' }) });
  });
  await D.ctx.route(/railway\.app\/(avaliar|tracado|km-rastro)/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  await p.evaluate(() => { window.__abertos = []; window.open = (u) => { window.__abertos.push(u); return null; }; });
  await p.waitForTimeout(600);

  ok(!(await p.$('#alert-list .alert-row.clicavel')), 'sem rota na rua, não aparece o alerta de coleta');
  await p.click('.sb-item[data-page="roteirizacao"]'); await p.waitForTimeout(200);
  await p.click('#veh-grid .veh-card >> nth=1'); await p.fill('#cap-kg-d', '3000');
  await p.click('text=Continuar →'); await p.waitForTimeout(150); await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(900);
  await p.click('#btn-confirmar-rota'); await p.waitForTimeout(1500);
  await p.evaluate(() => window.irParaPagina('dashboard')); await p.waitForTimeout(400);
  const al = await p.$('#alert-list .alert-row.clicavel');
  const nCol = al ? +(await al.$eval('.alert-count', (e) => e.textContent)) : 0;
  ok(!!al && nCol > 1, 'com a rota confirmada, o alerta conta as coletas de exemplo pendentes: ' + nCol);
  await al.click(); await p.waitForTimeout(500);
  ok(await p.evaluate(() => document.getElementById('page-pedidos').style.display === 'block'), 'várias coletas: o alerta leva para Pedidos (só coletas)');
  const col = await p.evaluate(() => { const b = [...document.querySelectorAll('[data-filtro] button')].find((x) => x.getAttribute('aria-pressed') === 'true'); return b && b.dataset.v; });
  ok(col === 'coleta', 'com o filtro em Coletas');

  // abre uma coleta de exemplo e encaixa
  await p.evaluate(() => document.querySelector('#page-pedidos .nf-mini').click());
  await p.waitForTimeout(400);
  const caixa1 = (await p.textContent('#ped-enc')).replace(/\s+/g, ' ');
  ok(caixa1.includes('1 veículo na rua hoje') && caixa1.includes('Ver quem pode buscar'), 'a coleta de exemplo mostra "1 veículo na rua hoje"');
  await p.click('#ped-enc .btn-sm.on'); await p.waitForTimeout(700);
  ok(req && req.veiculos.length === 1 && req.veiculos[0].restantes.length >= 3, 'manda a rota de exemplo ao servidor (' + (req && req.veiculos[0].restantes.length) + ' paradas pela frente)');
  const pos = (await p.textContent('#ped-enc')).replace(/\s+/g, ' ');
  ok(pos.includes('Posição simulada (conta de demonstração)'), 'avisa que a posição é simulada');
  const nfCol = await p.evaluate(() => document.getElementById('ped-nf').value);
  await p.click('#ped-enc .enc-op.melhor button'); await p.waitForTimeout(700);
  ok(dialogos.some((d) => d.startsWith('Encaixar a coleta NF ' + nfCol)) && !dialogos.some((d) => d.includes('O link do motorista mostra')), 'confirma sem prometer link real');
  const fim = (await p.textContent('#ped-enc')).replace(/\s+/g, ' ');
  ok(fim.includes('✓ Coleta encaixada') && fim.includes('a tela de exemplo do motorista (em Rotas) já mostra a nova parada'), 'confirma e explica onde ver: ' + fim.slice(0, 160));
  await p.evaluate(() => window.fecharPedido());
  await p.evaluate(() => window.irParaPagina('rotas')); await p.waitForTimeout(600);
  const chips = await p.$$eval('#rotas-confirmadas-lista .parada-chip', (cs) => cs.map((c) => c.textContent.replace(/\s+/g, ' ').trim()));
  ok(chips.length >= 5 && chips[2].includes('Coleta NF ' + nfCol + ' (encaixada)'), 'a coleta entra como 3ª parada da rota de exemplo: ' + chips.map((c) => c.slice(0, 30)).join(' / '));
  await p.click('text=Abrir a tela do motorista'); await p.waitForTimeout(100);
  const link = await p.evaluate(() => window.__abertos[window.__abertos.length - 1] || '');
  const escritas = await p.evaluate(() => {
    const alvos = [];
    for (const [op, caminho, valor] of window.__FAKE.writes || []) { if (caminho) alvos.push(caminho); else if (op === 'update' && valor) alvos.push(...Object.keys(valor)); }
    return [...new Set(alvos)].filter((x) => !/^(usuarios|solicitacoes)/.test(x));
  });
  ok(escritas.every((x) => x.startsWith('empresas/demo_uid-visitante/')), 'a demonstração não grava fora da área dela: ' + JSON.stringify(escritas));
  ok(!D.errs.length, 'sem erros no painel: ' + JSON.stringify(D.errs.slice(0, 3)));

  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await ctx.route(/gstatic\.com\/firebasejs\/[\d.]+\/(firebase-[a-z]+\.js)/, (r) => { const f = r.request().url().match(/(firebase-[a-z]+\.js)/)[1]; r.fulfill({ path: path.join(__dirname, 'fakefb', f), contentType: 'text/javascript' }); });
  await ctx.route(/fonts\.googleapis|fonts\.gstatic/, (r) => r.abort());
  await ctx.addInitScript(() => { window.__FAKE = { user: null, db: {} }; });
  const m = await ctx.newPage();
  const merrs = []; m.on('pageerror', (e) => merrs.push(e.message));
  await m.goto('http://127.0.0.1:8771/motorista.html#' + link.split('#')[1]); await m.waitForTimeout(600);
  const nfs = await m.$$eval('.lista > li .nf', (e) => e.map((x) => x.textContent));
  ok(nfs[2] === 'NF ' + nfCol, 'link de exemplo do motorista mostra a coleta na 3ª posição: ' + nfs.join(' '));
  ok(!merrs.length, 'tela do motorista sem erros');
  await b.close();
  console.log(falhas ? `\n${falhas} FALHA(S)` : '\nTudo certo');
  process.exit(falhas ? 1 : 0);
})();
