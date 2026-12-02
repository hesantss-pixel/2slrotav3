// m³ na lista de pedidos e na ficha do pedido (02/12/2026): "0,36 m³", "sem m³", "~" quando estimado,
// peso cubado quando passa do real e aviso de medida que não combina com o peso (inclusive m³ absurdo
// de grande, que antes arredondava para zero). Dados inventados.
const { chromium } = require('playwright');
const path = require('path');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const J = JSON.stringify, dia = 864e5, agora = Date.now();
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const ped = (nf, extra) => ({ nf, tipo: 'entrega', dest: 'Cliente ' + nf, cidade: 'Guarulhos', uf: 'SP', itens: 2, status: 'pendente',
  geoStatus: 'ok', geoPrec: 'numero', endereco: 'Rua Teste, 1', cep: '07010000', lat: -23.45, lng: -46.53, ...extra });
const P = {
  P1: ped('8101', { peso: 120, m3: 0.36, m3Fonte: 'planilha' }),   // cubado 108 < 120
  P2: ped('8102', { peso: 40, m3: 0.6, m3Fonte: 'nota' }),         // cubado 180 > 40
  P3: ped('8103', { peso: 80 }),                                    // sem m³
  P4: ped('8104', { peso: 10, m3: 60, m3Fonte: 'digitado' }),       // 60 m³ em vez de 0,06: 0,2 kg por m³
};
const par = (id) => ({ id, nf: P[id].nf, tipo: 'entrega', dest: P[id].dest, cidade: 'Guarulhos', uf: 'SP', peso: P[id].peso, itens: 2, lat: -23.45, lng: -46.53 });
const ontem = iso(new Date(agora - dia));
const seed = seedEmpresa({
  config: { deposito: { nome: 'CD', lat: -23.4245, lng: -46.3877 } },
  pedidos_rota: P,
  rotas_confirmadas: { R1: { id: 'R1', data: ontem, motorista: 'Bia', veiculo: 'Fiorino', km: 10, tempo_min: 60, num_paradas: 4, status: 'em_rota',
    criada_em: new Date(agora - dia).toISOString(), paradas: [par('P1'), par('P2'), par('P3'), par('P4')] } },
});
const init = (sd) => { window.__FAKE = { user: { uid: 'uid-ana', email: 'ana@empresa.com.br', getIdToken: async () => 'T' }, db: sd }; };
const sem = (t) => (t || '').replace(/\s+/g, ' ').trim();
(async () => {
  const b = await chromium.launch();
  for (const [w, h, mob] of [[1280, 900, false], [390, 844, true]]) {
    const { ctx, p, errs } = await open(b, 'index.html', w, h, init, mob, seed);
    await ctx.route(/viacep|nominatim|railway/, (r) => r.fulfill({ contentType: 'application/json', body: '[]' }));
    await p.waitForTimeout(900);
    await p.evaluate(() => window.irParaPagina('pedidos')); await p.waitForTimeout(500);
    const metas = await p.$$eval('.nf-mini', (l) => l.map((e) => [e.querySelector('.nf-mini-code').textContent.trim().slice(0, 7), e.querySelector('.nf-mini-meta').textContent.trim()]));
    const m = Object.fromEntries(metas);
    ok(/^120 kg · 2 vol\. · 0,36 m³$/.test(m['NF 8101'] || ''), `${w}: lista mostra o m³: ${m['NF 8101']}`);
    ok(/· sem m³$/.test(m['NF 8103'] || ''), `${w}: pedido sem medida diz "sem m³": ${m['NF 8103']}`);
    ok(/· 60 m³ ⚠$/.test(m['NF 8104'] || ''), `${w}: m³ que não combina com o peso ganha ⚠: ${m['NF 8104']}`);
    if (!mob) {
      await p.evaluate(() => window.irParaPagina('relatorios')); await p.waitForTimeout(500);
      await p.click('.rel-acao li:nth-child(1) button'); await p.waitForTimeout(250);
      const corpo = sem(await p.textContent('#par-corpo'));
      ok(/NF 8101.*120 kg · 2 volumes · 0,36 m³ \(planilha\)/.test(corpo) && !/NF 8101[^N]*Peso cubado/.test(corpo), 'ficha: m³ com a origem; cubado menor que o real não aparece');
      ok(/NF 8102.*0,6 m³ \(nota\).*Peso cubado 180 kg: o frete-peso costuma ir pelo cubado \(fator 300 kg\/m³\)\./.test(corpo), 'ficha: peso cubado quando passa do real');
      ok(/NF 8103.*sem m³/.test(corpo), 'ficha: sem m³');
      ok(/NF 8104.*⚠ Medida não combina com o peso \(0,2 kg por m³\): confira o m³\./.test(corpo), 'ficha: 60 m³ para 10 kg avisa (antes arredondava para zero)');
    } else {
      const lay = await p.evaluate(() => ({ sw: document.documentElement.scrollWidth }));
      ok(lay.sw <= 390, 'celular: a lista cabe na tela ' + J(lay));
      await p.screenshot({ path: path.join(__dirname, 'cubagem-lista-390.png') });
    }
    ok(!errs.length, `${w}: sem erros no console ` + J(errs.slice(0, 3)));
    await ctx.close();
  }
  await b.close();
  console.log(falhas ? `\n${falhas} falha(s)` : '\ntudo certo');
  process.exit(falhas ? 1 : 0);
})();
