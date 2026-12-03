// Máximo de paradas opcional (28/11/2026): vazio = sem limite; jornada de 10 h desde 02/12/2026
// fecham a viagem. Com número, vale o número. Dados inventados.
const { chromium } = require('playwright');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const J = JSON.stringify;
const ped = (nf, lat) => ({ nf, tipo: 'entrega', dest: 'Cliente ' + nf, cidade: 'Guarulhos', uf: 'SP', status: 'pendente', peso: 100, itens: 2,
  geoStatus: 'ok', geoPrec: 'numero', endereco: 'Rua Teste, ' + nf, lat, lng: -46.5 });
const seed = seedEmpresa({ config: { deposito: { nome: 'CD', lat: -23.4245, lng: -46.3877 } },
  pedidos_rota: { A: ped('8001', -23.44), B: ped('8002', -23.45), C: ped('8003', -23.46) } });
const init = (sd) => { window.__FAKE = { user: { uid: 'uid-ana', email: 'a@t.com', getIdToken: async () => 'T' }, db: sd }; };
let req = null;
const rotas = async (c) => {
  await c.route(/nominatim|viacep|maps\.googleapis|railway\.app\/(tracado|avaliar|geocode)/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  await c.route(/railway\.app\/solve/, (r) => { req = JSON.parse(r.request().postData()); const v = req.veiculos[0];
    r.fulfill({ contentType: 'application/json', body: J({ routes: [{ veiculo: v.nome, veiculo_id: v.id, pedidos: req.pedidos.slice(0, 2), km: 10, mins: 60 }],
      nao_alocados: [req.pedidos[2].id], fonte_distancia: 'OSRM' }) }); });
};
(async () => {
  const b = await chromium.launch();
  const { p, errs } = await open(b, 'index.html', 1280, 900, init, false, seed, rotas);
  const alertas = []; p.on('dialog', (d) => { alertas.push(d.message()); d.accept(); });
  await p.evaluate(() => window.irParaPagina('roteirizacao')); await p.waitForTimeout(300);
  await p.evaluate(() => window.selVeicD('vuc')); await p.waitForTimeout(200);
  ok((await p.inputValue('#cap-maxped-d')) === '' && (await p.getAttribute('#cap-maxped-d', 'placeholder')) === 'Sem limite'
    && /Vazio: sem limite\. A viagem fecha quando o veículo enche \(peso ou m³\) ou quando acaba a jornada de 10 horas\. Com um número/.test(await p.textContent('#cap-maxped-nota'))
    && !/1 a 20/.test(await p.textContent('#cap-maxped-lbl')), 'máximo de paradas começa vazio (sem limite) e explica o que fecha a viagem');
  await p.fill('#cap-kg-d', '3000');
  await p.fill('#cap-maxped-d', '0'); await p.click('text=Continuar →'); await p.waitForTimeout(200);
  ok(alertas.some((a) => /Máximo de paradas: escreva um número, como 20, ou deixe vazio/.test(a)) && await p.isVisible('#rot-step-cap'), 'zero: avisa e não segue');
  await p.fill('#cap-maxped-d', ''); await p.click('text=Continuar →'); await p.waitForTimeout(200);
  ok(/Máx\. de paradas: sem limite/.test(await p.textContent('#confirm-details-d')), 'confirmação: "Máx. de paradas: sem limite"');
  await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(1500);
  ok(req && req.veiculos[0].maxPed === 500, 'o motor recebe um limite que nunca é alcançado (500): ' + (req && req.veiculos[0].maxPed));
  const res = (await p.textContent('#rot-step-results')).replace(/\s+/g, ' ');
  ok(/levou 2 de 3 pedidos: o limite foi a capacidade do veículo \(3\.000 kg[^)]*\) e a jornada de 10 horas/.test(res), 'resultado explica pela capacidade e pela jornada de 10 h, não por paradas: ' + (res.match(/levou.{0,160}/) || [''])[0]);
  await p.evaluate(() => window.renderVeiculosD()); await p.waitForTimeout(200);
  await p.evaluate(() => window.selVeicD('vuc')); await p.waitForTimeout(200);
  await p.fill('#cap-kg-d', '3000'); await p.fill('#cap-maxped-d', '30'); await p.click('text=Continuar →'); await p.waitForTimeout(200);
  ok(/Máx\. de paradas: até 30/.test(await p.textContent('#confirm-details-d')), 'com número (30, acima do antigo 20): "até 30"');
  await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(1500);
  ok(req.veiculos[0].maxPed === 30 && /o limite foi de 30 paradas e 3\.000 kg/.test(await p.textContent('#rot-step-results')), 'o motor recebe 30 e o resultado fala das 30 paradas');
  ok(!errs.length, 'sem erros no console ' + J(errs.slice(0, 2)));
  await b.close();
  console.log(falhas ? `\n${falhas} falha(s)` : '\ntudo certo');
  process.exit(falhas ? 1 : 0);
})();
