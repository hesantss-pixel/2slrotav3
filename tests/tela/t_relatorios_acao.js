// Relatórios (02/12/2026): "Precisa de atenção" (sem baixa em rota de dia anterior, entrega sem foto do canhoto,
// pedido esperando resposta há mais de 1 dia), cartões de taxa com comparação ao período anterior (entregas,
// coletas, 1ª tentativa, canhotos, custo por parada feita), motivos com o responsável, "Por cliente", tabela de
// rotas enxuta com "Mais colunas", eficiência recolhível (aberta na impressão), planilha com as novas partes e a
// foto do canhoto gravada na baixa do pedido. Dados inventados.
const { chromium } = require('playwright');
const path = require('path');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const J = JSON.stringify;
const agora = Date.now(), dia = 864e5;
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const hoje = new Date(); hoje.setHours(12, 0, 0, 0);
const diaIso = (n) => iso(new Date(+hoje - n * dia));
const TOK = 'tokRelatorio0123456789abcd';
const par = (id, nf, dest, tipo, peso) => ({ id, nf, dest, cidade: 'Guarulhos', uf: 'SP', lat: -23.45, lng: -46.52, peso, itens: 1, tipo: tipo || 'entrega' });
const rota = (id, data, mot, veic, paradas, km, extra) => ({ id, data, motorista: mot, veiculo: veic, paradas, num_paradas: paradas.length, km, tempo_min: 120,
  peso_total: paradas.reduce((a, x) => a + x.peso, 0), status: 'em_rota', fonte_dist: 'OSRM', criada_em: new Date(+hoje - 2 * dia).toISOString(), ...(extra || {}) });
const ped = (id, nf, dest, tipo, peso, extra) => ({ id, nf, dest, cidade: 'Guarulhos', uf: 'SP', tipo: tipo || 'entrega', peso, itens: 1, geoStatus: 'ok', lat: -23.45, lng: -46.52, ...(extra || {}) });

const pOntem = [par('P1', '101', 'Mercado Sol', 'entrega', 100), par('P2', '102', 'Mercado Sol', 'entrega', 150),
  par('P3', '103', 'Farmácia Lua', 'entrega', 80), par('P4', '104', 'Loja Azul', 'entrega', 60)];
const pHoje = [par('P5', '105', 'Fábrica Norte', 'coleta', 300), par('P6', '106', 'Fábrica Norte', 'coleta', 200), par('P7', '107', 'Loja Azul', 'entrega', 40),
  par('Q1', '201', 'Mercado Sol', 'entrega', 90), par('Q2', '202', 'Mercado Sol', 'entrega', 90)];
const pAntes = [par('P8', '108', 'Mercado Sol', 'entrega', 100), par('P9', '109', 'Farmácia Lua', 'entrega', 100)];
const seed = seedEmpresa({
  config: { deposito: { nome: 'CD Guarulhos', lat: -23.4245, lng: -46.3877 } },
  rotas_confirmadas: {
    R_ONTEM: rota('R_ONTEM', diaIso(1), 'Bia Lima', 'Fiorino', pOntem, 30),
    R_HOJE: rota('R_HOJE', diaIso(0), 'Caio Reis', 'VUC', pHoje, 40, { token: TOK }),
    R_ANTES: rota('R_ANTES', diaIso(35), 'Bia Lima', 'Fiorino', pAntes, 25),   // período anterior (30 a 59 dias atrás)
  },
  pedidos_rota: {
    P1: ped('P1', '101', 'Mercado Sol', 'entrega', 100, { status: 'entregue', baixa: { rota: 'R_ONTEM', hora: agora - dia, recebedor: 'Ana', foto: true } }),
    P2: ped('P2', '102', 'Mercado Sol', 'entrega', 150, { status: 'entregue', tentativas: 1, baixa: { rota: 'R_ONTEM', hora: agora - dia, recebedor: 'Rui', foto: false } }),
    P3: ped('P3', '103', 'Farmácia Lua', 'entrega', 80, { status: 'pendente', tentativas: 1,
      ocorrencia: { rota: 'R_ONTEM', motivo: 'Mercadoria com avaria', hora: agora - dia },
      reentrega: { sit: 'instrucao', prio: 1, resp: 'transp', motivo: 'Mercadoria com avaria', desde: agora - 2 * dia } }),
    P4: ped('P4', '104', 'Loja Azul', 'entrega', 60, { status: 'despachado', rota_atual: 'R_ONTEM' }),          // sem baixa ontem
    P5: ped('P5', '105', 'Fábrica Norte', 'coleta', 300, { status: 'coletado', baixa: { rota: 'R_HOJE', hora: agora - 3600e3 } }),
    P6: ped('P6', '106', 'Fábrica Norte', 'coleta', 200, { status: 'pendente', tentativas: 1,
      ocorrencia: { rota: 'R_HOJE', motivo: 'Estabelecimento fechado', hora: agora - 3000e3 }, reentrega: { sit: 'fila', prio: 2, resp: 'dest', desde: agora - 3000e3 } }),
    P7: ped('P7', '107', 'Loja Azul', 'entrega', 40, { status: 'despachado', rota_atual: 'R_HOJE' }),           // sem baixa hoje: ainda não é pendência
    Q1: ped('Q1', '201', 'Mercado Sol', 'entrega', 90, { status: 'despachado', rota_atual: 'R_HOJE' }),         // a baixa chega pelo link (com foto)
    Q2: ped('Q2', '202', 'Mercado Sol', 'entrega', 90, { status: 'despachado', rota_atual: 'R_HOJE' }),         // a baixa chega sem foto; a foto vem depois
    P8: ped('P8', '108', 'Mercado Sol', 'entrega', 100, { status: 'entregue', baixa: { rota: 'R_ANTES', hora: agora - 35 * dia, foto: true } }),
    P9: ped('P9', '109', 'Farmácia Lua', 'entrega', 100, { status: 'pendente', tentativas: 1, ocorrencia: { rota: 'R_ANTES', motivo: 'Cliente ausente', hora: agora - 35 * dia } }),
    P10: ped('P10', '110', 'Loja Azul', 'entrega', 50, { status: 'pendente', tentativas: 1,
      reentrega: { sit: 'endereco', prio: 2, resp: 'dest', motivo: 'Endereço não encontrado', desde: agora - 3 * dia } }),
  },
  entregador: { [TOK]: { eid: 'emp1', expira: agora + dia, paradas: { 3: { nf: '201' }, 4: { nf: '202' } }, baixas: {
    3: { status: 'feito', hora: agora - 1800e3, recebedor: 'Gil', temFoto: true },
    4: { status: 'feito', hora: agora - 1700e3, recebedor: 'Lia' },
  } } },
});
const init = (sd) => { window.__FAKE = { user: { uid: 'uid-ana', email: 'ana@empresa.com.br', getIdToken: async () => 'T' }, db: sd }; };
const sem = (t) => (t || '').replace(/\s+/g, ' ').trim();

(async () => {
  const b = await chromium.launch();
  const { ctx, p, errs } = await open(b, 'index.html', 1280, 900, init, false, seed);
  await ctx.route(/viacep|nominatim/, (r) => r.fulfill({ contentType: 'application/json', body: '[]' }));
  await p.waitForTimeout(1500);   // as baixas do link chegam e são aplicadas

  // foto gravada na baixa do pedido
  let db = await p.evaluate(() => window.__FAKE.db.empresas.emp1.pedidos_rota);
  ok(db.Q1.status === 'entregue' && db.Q1.baixa && db.Q1.baixa.foto === true, 'baixa com foto: o pedido guarda foto=true ' + J(db.Q1.baixa));
  ok(db.Q2.status === 'entregue' && db.Q2.baixa && db.Q2.baixa.foto === false, 'baixa sem foto: o pedido guarda foto=false ' + J(db.Q2.baixa));
  await p.evaluate((t) => { window.__FAKE.setAt('entregador/' + t + '/baixas/4/temFoto', true); window.__FAKE.fire(); }, TOK);
  await p.waitForTimeout(400);
  db = await p.evaluate(() => window.__FAKE.db.empresas.emp1.pedidos_rota);
  ok(db.Q2.baixa.foto === true && db.Q2.baixa.recebedor === 'Lia', 'a foto que chega depois marca a baixa, sem mexer no resto ' + J(db.Q2.baixa));

  await p.evaluate(() => window.irParaPagina('relatorios')); await p.waitForTimeout(600);
  const txt = sem(await p.textContent('#rel-corpo'));

  // Precisa de atenção
  const acao = sem(await p.textContent('.rel-acao'));
  ok(/1 parada ficou sem baixa em rotas de dias anteriores/.test(acao), 'sem baixa: só a de ontem (a de hoje ainda está na rua): ' + acao);
  ok(/1 entrega feita está sem a foto do canhoto/.test(acao), 'sem foto: 1 (a que chegou depois já conta)');
  ok(/2 pedidos esperam há mais de 1 dia a correção do endereço ou a instrução do embarcador/.test(acao), 'esperando resposta há mais de 1 dia: 2');
  await p.click('.rel-acao li:nth-child(2) button'); await p.waitForTimeout(200);
  ok(sem(await p.textContent('#par-tit')) === '1 entrega sem foto do canhoto' && /NF 102/.test(await p.textContent('#par-corpo')) && /recebido por Rui · sem foto/.test(await p.textContent('#par-corpo')),
    '"Ver quais" lista a entrega sem foto');
  await p.keyboard.press('Escape'); await p.waitForTimeout(150);
  await p.click('.rel-acao li:nth-child(1) button'); await p.waitForTimeout(200);
  ok(/NF 104/.test(await p.textContent('#par-corpo')) && /Sem baixa na rota de \d\d\/\d\d · Fiorino · Bia Lima/.test(sem(await p.textContent('#par-corpo'))), '"Ver quais" das paradas sem baixa diz a rota');
  await p.keyboard.press('Escape'); await p.waitForTimeout(150);

  // cartões
  const k = await p.$$eval('#rel-corpo > .kpis .kpi', (l) => l.map((e) => ({ l: e.querySelector('.kpi-lbl').textContent.trim(), v: e.querySelector('.kpi-val').textContent.trim(),
    de: (e.querySelector('.kpi-de') || {}).textContent || '', c: (e.querySelector('.kpi-cmp') || {}).textContent || '', cls: (e.querySelector('.kpi-cmp') || {}).className || '' })));
  const kk = (n) => k.find((x) => x.l === n) || {};
  ok(J(k.map((x) => x.l)) === J(['SUCESSO NAS ENTREGAS', 'SUCESSO NAS COLETAS', 'FEITOS NA 1ª TENTATIVA', 'CANHOTOS COM FOTO', 'CUSTO POR PARADA FEITA']), 'os 5 cartões: ' + J(k.map((x) => x.l)));
  ok(kk('SUCESSO NAS ENTREGAS').v === '80%' && kk('SUCESSO NAS ENTREGAS').de === '4 de 5 entregas com baixa' && kk('SUCESSO NAS ENTREGAS').c === '▲ 30 pontos acima dos 30 dias anteriores' && /bom/.test(kk('SUCESSO NAS ENTREGAS').cls),
    'entregas: 80% (4 de 5), 30 pontos acima dos 50% de antes: ' + J(kk('SUCESSO NAS ENTREGAS')));
  ok(kk('SUCESSO NAS COLETAS').v === '50%' && kk('SUCESSO NAS COLETAS').c === 'Sem dado dos 30 dias anteriores para comparar', 'coletas: 50%, sem período anterior: ' + J(kk('SUCESSO NAS COLETAS')));
  ok(kk('FEITOS NA 1ª TENTATIVA').v === '57%' && kk('FEITOS NA 1ª TENTATIVA').de === '4 de 7 pedidos' && kk('FEITOS NA 1ª TENTATIVA').c === '▲ 7 pontos acima dos 30 dias anteriores',
    '1ª tentativa: 4 de 7, contra 1 de 2 antes: ' + J(kk('FEITOS NA 1ª TENTATIVA')));
  ok(kk('CANHOTOS COM FOTO').v === '75%' && kk('CANHOTOS COM FOTO').de === '3 de 4 entregas feitas' && kk('CANHOTOS COM FOTO').c === '▼ 25 pontos abaixo dos 30 dias anteriores' && /pior/.test(kk('CANHOTOS COM FOTO').cls),
    'canhotos: 3 de 4, contra 100% antes: ' + J(kk('CANHOTOS COM FOTO')));
  ok(/^≈R\$\s?\d/.test(kk('CUSTO POR PARADA FEITA').v) && /(acima|abaixo|Igual)/.test(kk('CUSTO POR PARADA FEITA').c), 'custo por parada feita, estimado (≈) e comparado: ' + J(kk('CUSTO POR PARADA FEITA')));
  ok(/^2 rotas · 9 paradas planejadas · 5 feitas · 2 não feitas · 1\.110 kg · 70 km planejados · custo estimado R\$/.test(sem(await p.textContent('.rel-volume'))), 'linha de volume: ' + sem(await p.textContent('.rel-volume')));

  // motivos com o responsável
  const mot = await p.$$eval('.rel-mot-l', (l) => l.map((e) => e.firstElementChild.textContent.replace(/\s+/g, ' ').trim()));
  ok(mot.includes('Mercadoria com avariatransportadora') && mot.includes('Estabelecimento fechadocliente'), 'motivos marcam o responsável: ' + J(mot));
  ok(/Não feitos: 1 entrega e 1 coleta/.test(txt), 'motivos separam entrega e coleta');

  // por cliente
  const cli = await p.$$eval('.rel-sec', (secs) => { const s = secs.find((x) => x.querySelector('h3')?.textContent === 'Por cliente');
    return s ? [...s.querySelectorAll('tbody tr')].map((tr) => [...tr.children].map((td) => td.textContent.trim())) : null; });
  const sol = cli && cli.find((l) => l[0] === 'Mercado Sol');
  ok(sol && sol.slice(0, 7).join('|') === 'Mercado Sol|4|4|0|100%|75%|430 kg', 'Mercado Sol: 4 paradas, 4 feitas, 1ª tentativa 3 de 4: ' + J(sol));
  const lua = cli && cli.find((l) => l[0] === 'Farmácia Lua');
  ok(lua && lua.slice(0, 6).join('|') === 'Farmácia Lua|1|0|1|0%|0%', 'Farmácia Lua: 1 não feita: ' + J(lua));
  ok(cli && cli[0][0] === 'Mercado Sol' && sol.length === 9 && /^R\$/.test(sol[7]) && /^R\$/.test(sol[8]), 'ordenado por paradas, com custo e custo por kg');

  // por motorista com 1ª tentativa
  const mt = await p.$$eval('.rel-sec', (secs) => { const s = secs.find((x) => x.querySelector('h3')?.textContent === 'Por motorista');
    return [...s.querySelectorAll('thead th')].map((t) => t.textContent.trim()); });
  ok(mt.includes('1ª tentativa'), 'por motorista ganha a coluna 1ª tentativa');

  // rotas: enxuta, "Mais colunas"
  const vis = async () => p.$$eval('.rel-sec', (secs) => { const s = secs.find((x) => /^Rotas do período/.test(x.querySelector('h3')?.textContent));
    return [...s.querySelectorAll('thead th')].filter((t) => getComputedStyle(t).display !== 'none').map((t) => t.textContent.trim()); });
  let cols = await vis();
  ok(J(cols) === J(['Data', 'Veículo', 'Motorista', 'Paradas', 'Feitas', 'Não feitas', 'Sem baixa', 'Km', 'Ocupação', 'Custo ≈']), 'tabela de rotas com 10 colunas: ' + J(cols));
  await p.click('.rel-sec h3 button:has-text("Mais colunas")'); await p.waitForTimeout(100);
  cols = await vis();
  ok(cols.length === 15 && cols.includes('Km GPS') && (await p.getAttribute('.rel-sec h3 button:has-text("Menos colunas")', 'aria-expanded')) === 'true', '"Mais colunas" mostra as 15');

  // eficiência recolhível, aberta na impressão
  ok(await p.evaluate(() => !document.getElementById('rel-efic').open) && /Planejado × realizado/.test(txt) && /Custo das rotas/.test(txt), 'eficiência começa fechada, com os blocos dentro');
  await p.evaluate(() => window.dispatchEvent(new Event('beforeprint')));
  ok(await p.evaluate(() => document.getElementById('rel-efic').open), 'na impressão, abre');
  await p.evaluate(() => window.dispatchEvent(new Event('afterprint'))); await p.waitForTimeout(50);
  ok(await p.evaluate(() => !document.getElementById('rel-efic').open), 'depois da impressão, volta a fechar');
  await p.click('#rel-efic summary'); await p.evaluate(() => document.querySelector('#rel-periodo button[data-p="7"]').click()); await p.waitForTimeout(300);
  ok(await p.evaluate(() => document.getElementById('rel-efic').open), 'aberta pela pessoa, continua aberta ao trocar o período');

  // ajustes separados das ações
  ok(await p.evaluate(() => !!document.querySelector('.rel-ajustes #rel-custos') && !!document.querySelector('.rel-ajustes #rel-ssw-cod') && !!document.querySelector('.rel-acoes #rel-ssw')),
    'custos e códigos do SSW ficam em "Ajustes"; baixas para o SSW continua nas ações');

  // planilha
  await p.evaluate(() => document.querySelector('#rel-periodo button[data-p="30"]').click()); await p.waitForTimeout(300);
  const csv = await p.evaluate(async () => {
    let cap = null; const o = URL.createObjectURL; URL.createObjectURL = (b) => { cap = b; return 'blob:x'; };
    const c = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () {};
    document.getElementById('rel-csv').click();
    HTMLAnchorElement.prototype.click = c; URL.createObjectURL = o;
    return cap ? cap.text() : ''; });
  ok(/\r\nEntregas;4;1;80%\r\nColetas;1;1;50%\r\nFeitos na 1ª tentativa;4;7;57%\r\nEntregas com foto do canhoto;3;4;75%/.test(csv), 'planilha: resumo por tipo, 1ª tentativa e canhotos');
  ok(/Mercadoria com avaria;1;transportadora/.test(csv) && /Estabelecimento fechado;1;cliente/.test(csv), 'planilha: motivos com o responsável');
  ok(/\r\nMercado Sol;4;4;0;3;4;430;430;\d/.test(csv), 'planilha: por cliente completo');

  ok(!errs.length, 'notebook sem erros no console ' + J(errs.slice(0, 3)));
  await p.screenshot({ path: path.join(__dirname, 'relatorios-1280.png'), fullPage: true });
  await ctx.close();

  // celular
  const c2 = await open(b, 'index.html', 390, 844, init, true, seed);
  await c2.p.waitForTimeout(1200);
  await c2.p.evaluate(() => window.irParaPagina('relatorios')); await c2.p.waitForTimeout(600);
  const lay = await c2.p.evaluate(() => ({ sw: document.documentElement.scrollWidth, kpis: [...document.querySelectorAll('#rel-corpo > .kpis .kpi')].map((e) => Math.round(e.getBoundingClientRect().right)) }));
  ok(lay.sw <= 390 && lay.kpis.every((r) => r <= 390), 'celular: cartões e faixa cabem na tela ' + J(lay));
  await c2.p.screenshot({ path: path.join(__dirname, 'relatorios-390.png'), fullPage: false });
  ok(!c2.errs.length, 'celular sem erros no console ' + J(c2.errs.slice(0, 3)));
  await c2.ctx.close();
  await b.close();
  console.log(falhas ? `\n${falhas} falha(s)` : '\ntudo certo');
  process.exit(falhas ? 1 : 0);
})();
