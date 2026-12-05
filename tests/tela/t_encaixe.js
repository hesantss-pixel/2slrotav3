// Coleta no meio do dia (05/12/2026): o sistema mostra quais veículos na rua podem buscar,
// o operador escolhe e a parada entra na rota e no link do motorista, na ordem certa.
// As baixas do motorista são gravadas pelo número da parada: a coleta encaixada vai para o
// fim da lista e o campo "ordem" diz onde ela entra.
const { chromium } = require('playwright');
const path = require('path');
const { open } = require('./harness');
let falhas = 0;
const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const hoje = iso(new Date()), ontem = iso(new Date(Date.now() - 864e5));
const TOK1 = 'tokRota1aaaaaaaaaaaaaaaaaa', TOK2 = 'tokRota2bbbbbbbbbbbbbbbbbb';

const seed = (arg) => {
  const parada = (nf, lat, lng, peso, extra = {}) => ({ id: nf, nf, tipo: 'entrega', dest: 'Cliente ' + nf, endereco: 'Rua ' + nf + ', 1', bairro: 'Centro',
    cidade: 'Guarulhos', uf: 'SP', cep: '07010000', peso, itens: 1, lat, lng, chegada_min: null, janela_ini: null, janela_fim: null, ...extra });
  const semId = (p) => { const { id, ...r } = p; return r; };
  arg = { ...arg, parada, semId };
  const ped = (nf, st, rota, extra = {}) => ({ nf, tipo: 'entrega', cidade: 'Guarulhos', uf: 'SP', dest: 'Cliente ' + nf, endereco: 'Rua ' + nf + ', 1',
    cep: '07010000', peso: 200, itens: 1, status: st, rota_atual: rota, geoStatus: 'ok', geoPrec: 'numero', lat: -23.45, lng: -46.5, ...extra });
  const r1p = [arg.parada('6001', -23.44, -46.52, 200), arg.parada('6002', -23.46, -46.49, 150), arg.parada('6003', -23.48, -46.45, 100)];
  const r2p = [arg.parada('6101', -23.40, -46.40, 300), arg.parada('6102', -23.42, -46.38, 300)];
  const rota = (id, nome, mot, ps, tok, data, extra = {}) => ({ id, data, saida: 450, veiculo: nome, motorista: mot, cap_kg: 1000, status: 'em_rota', token: tok,
    link_expira: Date.now() + 5 * 864e5, volta: true, km: 30, tempo_min: 200, peso_total: ps.reduce((s, p) => s + p.peso, 0), num_paradas: ps.length,
    entregas: ps.length, coletas: 0, paradas: ps, criada_em: new Date().toISOString(), fonte_dist: 'OSRM', tracado: 'linha_velha', ...extra });
  window.__FAKE = {
    user: { uid: 'uid-ana', email: 'ana@t.com.br', getIdToken: async () => 'T' },
    db: { acesso: { 'uid-ana': true }, membros: { 'uid-ana': 'emp1' },
      entregador: {
        [arg.TOK1]: { eid: 'emp1', expira: Date.now() + 5 * 864e5, info: { veiculo: 'VUC', motorista: 'João' }, paradas: r1p.map(arg.semId),
          baixas: { 0: { status: 'feito', hora: Date.now() - 15 * 60e3 } } },
        [arg.TOK2]: { eid: 'emp1', expira: Date.now() + 5 * 864e5, info: { veiculo: 'Toco', motorista: 'Pedro' }, paradas: r2p.map(arg.semId),
          posicao: { lat: -23.41, lng: -46.39, hora: Date.now() - 2 * 60e3 } },
      },
      empresas: { emp1: { info: { nome: 'Emp 1' }, config: { deposito: { nome: 'CD', lat: -23.4245, lng: -46.3877 } },
        rotas_confirmadas: {
          r1: rota('r1', 'VUC', 'João', r1p, arg.TOK1, arg.hoje, { placa: 'ABC1D23' }),
          r2: rota('r2', 'Toco', 'Pedro', r2p, arg.TOK2, arg.hoje, { cap_kg: 8000, volta: false }),
          r0: rota('r0', 'Antiga', 'Zé', [arg.parada('5001', -23.4, -46.4, 10)], 'tokVelhoccccccccccccccc', arg.ontem),
        },
        pedidos_rota: {
          6001: ped('6001', 'entregue', 'r1'), 6002: ped('6002', 'despachado', 'r1'), 6003: ped('6003', 'despachado', 'r1'),
          6101: ped('6101', 'despachado', 'r2'), 6102: ped('6102', 'despachado', 'r2'),
          C_7001: { nf: '7001', tipo: 'coleta', cidade: 'Guarulhos', uf: 'SP', dest: 'Fornecedor Alfa', endereco: 'Av. Coleta, 500', bairro: 'Bonsucesso',
            cep: '07175000', peso: 120, itens: 3, status: 'pendente', geoStatus: 'ok', geoPrec: 'numero', lat: -23.455, lng: -46.48, origem: 'manual' },
        } } } },
  };
};

(async () => {
  const b = await chromium.launch();
  const { ctx, p, errs } = await open(b, 'index.html', 1440, 900, seed, false, { hoje, ontem, TOK1, TOK2 });
  let pedido = null, chamadas = 0;
  await ctx.route(/railway\.app\/sugerir-coleta/, (r) => {
    chamadas++;
    pedido = JSON.parse(r.request().postData());
    r.fulfill({ contentType: 'application/json', body: JSON.stringify({
      opcoes: [
        { id: 'r1', depois_de: 0, desvio_min: 14, desvio_km: 3.2, chegada_coleta_min: 905, termino_min: 1010, termino_antes_min: 996,
          sobra_kg: 610, sobra_m3: null, antes_de_entregas: true, atrasa: [] },
        { id: 'r2', depois_de: -1, desvio_min: 31, desvio_km: 9.8, chegada_coleta_min: 880, termino_min: 1100, termino_antes_min: 1069,
          sobra_kg: 7280, sobra_m3: null, antes_de_entregas: true, atrasa: [1] },
      ], total_que_servem: 2, descartados: { sem_espaco: 1, fora_do_horario: 0, jornada: 0 }, fonte_distancia: 'OSRM' }) });
  });
  await ctx.route(/railway\.app\/(avaliar|tracado|km-rastro)/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  const dialogos = [];
  p.on('dialog', (d) => { dialogos.push(d.message()); d.accept(); });
  await p.evaluate(() => { window.__abertos = []; window.open = (u) => { window.__abertos.push(u); return null; }; });
  await p.waitForTimeout(900);

  // ── 1. alerta no painel ───────────────────────────────────────────────────
  const alerta = await p.$('#alert-list .alert-row.clicavel');
  const txtAlerta = alerta ? (await alerta.textContent()).replace(/\s+/g, ' ') : '';
  ok(!!alerta && /Coletas pendentes com veículo na rua/.test(txtAlerta) && /1$/.test(txtAlerta.trim()), 'painel avisa: 1 coleta pendente com veículo na rua — ' + txtAlerta);
  ok(await p.evaluate(() => document.getElementById('bell').classList.contains('has')), 'o sino acende');
  await alerta.click(); await p.waitForTimeout(900);
  ok(await p.evaluate(() => document.getElementById('modal-pedido').classList.contains('open')), 'clicar no alerta abre a coleta');
  ok(chamadas === 1, 'e já calcula quem pode buscar (1 chamada ao servidor)');

  // ── 2. o que vai para o servidor ──────────────────────────────────────────
  const vs = (pedido && pedido.veiculos) || [];
  ok(vs.length === 2 && !vs.some((v) => v.id === 'r0'), 'só as rotas de hoje entram (a de ontem fica de fora): ' + vs.map((v) => v.id).join(','));
  const v1 = vs.find((v) => v.id === 'r1') || {}, v2 = vs.find((v) => v.id === 'r2') || {};
  ok(pedido && pedido.coleta.lat === -23.455 && pedido.coleta.peso === 120 && pedido.coleta.janela_ini === null, 'coleta vai com o ponto e o peso');
  ok(v1.restantes && v1.restantes.length === 2 && v1.restantes[0].lat === -23.46 && v1.restantes[1].lat === -23.48, 'r1: o que falta são as paradas sem baixa, na ordem (6002, 6003)');
  ok(v1.lat === -23.44 && v1.lng === -46.52, 'r1 sem GPS: posição pela última baixa (6001)');
  ok(v1.carga_kg === 250, 'r1: a bordo as entregas ainda não feitas (150 + 100 = 250 kg): ' + v1.carga_kg);
  ok(v1.cap_kg === 1000 && v1.volta === true && v1.saida_min === 450, 'r1: capacidade, volta ao CD e saída');
  const agoraMin = new Date().getHours() * 60 + new Date().getMinutes();
  ok(Math.abs(v1.inicio_min - agoraMin) <= 1, 'r1: conta a partir de agora');
  ok(v2.lat === -23.41 && v2.lng === -46.39 && v2.volta === false && v2.carga_kg === 600, 'r2: posição pelo GPS do celular, sem volta, 600 kg a bordo');

  // ── 3. a tela das opções ──────────────────────────────────────────────────
  const caixa = (await p.textContent('#ped-enc')).replace(/\s+/g, ' ');
  ok(caixa.includes('Melhor opção: VUC — João · ABC-1D23') || caixa.includes('Melhor opção: VUC — João · ABC1D23'), 'melhor opção com veículo, motorista e placa: ' + caixa.slice(0, 120));
  ok(caixa.includes('+14 min') && caixa.includes('+3,2 km') && caixa.includes('chega na coleta ~15:05'), 'mostra o tempo e o km a mais e a chegada na coleta');
  ok(caixa.includes('Entra depois da NF 6002 (Guarulhos)'), 'diz onde a coleta entra na sequência');
  ok(caixa.includes('sobram 610 kg') && caixa.includes('volta ao CD ~16:50 (era 16:36)'), 'diz quanto sobra de espaço e o novo horário de volta');
  ok(caixa.includes('Posição estimada pela última baixa (NF 6001)'), 'explica de onde veio a posição (r1)');
  ok(caixa.includes('Posição pelo celular do motorista'), 'e da r2 (GPS)');
  ok(caixa.includes('Entra agora, antes da próxima parada (NF 6101') && caixa.includes('termina ~18:20'), 'r2: entra antes da próxima e "termina" (rota sem volta)');
  ok(caixa.includes('Atrasa 1 parada com horário marcado: NF 6102'), 'avisa quando atrasa parada com horário marcado');
  ok(caixa.includes('Não servem: 1 sem espaço'), 'conta os que não servem e por quê');
  await p.screenshot({ path: 'encaixe-1440.png' });

  // ── 4. encaixar ───────────────────────────────────────────────────────────
  await p.click('#ped-enc .enc-op.melhor button'); await p.waitForTimeout(900);
  ok(dialogos.some((d) => d.includes('Encaixar a coleta NF 7001 na rota VUC — João') && d.includes('O link do motorista mostra a nova parada')), 'pede confirmação antes de gravar');
  const db = await p.evaluate(() => JSON.parse(JSON.stringify(window.__FAKE.db)));
  const r1 = db.empresas.emp1.rotas_confirmadas.r1, ent = db.entregador[TOK1];
  const nova = r1.paradas[3];
  ok(r1.paradas.length === 4 && nova && nova.nf === '7001' && nova.tipo === 'coleta' && nova.id === 'C_7001', 'a coleta entra no FIM da lista da rota (parada 4)');
  ok(nova && nova.ordem === 2 && nova.encaixe === true && nova.chegada_min === 905 && nova.peso === 120, 'com ordem 2 (depois da 6002), marcada como encaixada e com a chegada');
  ok(r1.paradas[2].ordem === 3 && r1.paradas[0].ordem === undefined && r1.paradas[1].ordem === undefined, 'só a 6003 muda de ordem (passa para 3)');
  ok(r1.num_paradas === 4 && r1.coletas === 1 && r1.peso_total === 570 && r1.km === 33.2 && r1.tempo_min === 214, 'totais da rota atualizados (paradas, coletas, kg, km, tempo)');
  ok(r1.tracado === undefined, 'a linha pelas ruas antiga sai (é medida de novo com a parada nova)');
  const reg = Object.values(r1.encaixes || {})[0] || {};
  ok(reg.pedido === 'C_7001' && reg.depois_de === '6002' && reg.desvio_min === 14, 'a rota guarda o registro do encaixe');
  ok(ent.paradas.length === 4 && ent.paradas[3].nf === '7001' && ent.paradas[3].ordem === 2 && !('id' in ent.paradas[3]) && ent.paradas[2].ordem === 3, 'o link do motorista recebe a parada nova e a ordem, sem chaves internas');
  ok(ent.baixas[0].status === 'feito' && Object.keys(ent.baixas).length === 1, 'as baixas que já existiam não mudam');
  const pc = db.empresas.emp1.pedidos_rota.C_7001;
  ok(pc.status === 'despachado' && pc.rota_atual === 'r1', 'a coleta passa a despachada nessa rota');
  ok(db.empresas.emp1.rotas_confirmadas.r2.paradas.length === 2, 'a outra rota não muda');
  const fim = (await p.textContent('#ped-enc')).replace(/\s+/g, ' ');
  ok(fim.includes('✓ Coleta encaixada na rota VUC — João') && fim.includes('O link do motorista já mostra a nova parada'), 'confirma na tela: ' + fim.slice(0, 120));
  ok(await p.evaluate(() => document.getElementById('ped-salvar').hidden && document.getElementById('ped-nf').disabled), 'o pedido fica travado (está numa rota)');
  await p.click('#ped-enc .btn-wa'); await p.waitForTimeout(100);
  const wa = await p.evaluate(() => window.__abertos[0] || '');
  const msg = decodeURIComponent(wa.split('text=')[1] || '');
  ok(wa.startsWith('https://wa.me/?text=') && msg.includes('Nova coleta na sua rota: NF 7001 — Fornecedor Alfa') && msg.includes('Av. Coleta, 500') && msg.includes('motorista.html#' + TOK1),
    'avisar o motorista pelo WhatsApp leva NF, endereço e o link: ' + msg.replace(/\n/g, ' | '));
  await p.screenshot({ path: 'encaixe-feito-1440.png' });
  await p.evaluate(() => window.fecharPedido()); await p.waitForTimeout(300);
  const alerta2 = await p.$('#alert-list .alert-row.clicavel');
  ok(!alerta2, 'sem coleta pendente, o alerta some');

  // ── 5. página Rotas: ordem de visita ──────────────────────────────────────
  await p.evaluate(() => window.irParaPagina('rotas')); await p.waitForTimeout(600);
  const chips = await p.$$eval('#rotas-confirmadas-lista .card', (cs) => {
    const c = cs.find((x) => x.textContent.includes('VUC')); return c ? [...c.querySelectorAll('.parada-chip')].map((x) => x.textContent.replace(/\s+/g, ' ').trim()) : [];
  });
  ok(chips.length === 4 && chips[0].startsWith('1. Entrega NF 6001') && chips[1].startsWith('2. Entrega NF 6002') && chips[2].startsWith('3. Coleta NF 7001 (encaixada)') && chips[3].startsWith('4. Entrega NF 6003'),
    'Rotas mostra as paradas na ordem de visita: ' + chips.map((x) => x.slice(0, 32)).join(' / '));
  ok(chips[0].includes('✓ entregue'), 'com a baixa no lugar certo (6001 entregue)');
  const realizado = await p.evaluate(() => { const r = window.__FAKE.db.empresas.emp1.rotas_confirmadas.r1; return r && r.paradas.length; });
  ok(realizado === 4, 'rota com 4 paradas no banco');

  // ── 6. coleta nova enquanto o veículo está na rua: aviso ──────────────────
  await p.evaluate(() => window.irParaPagina('dashboard')); await p.waitForTimeout(300);
  await p.evaluate(() => { const F = window.__FAKE; F.setAt('empresas/emp1/pedidos_rota/C_7002', { nf: '7002', tipo: 'coleta', cidade: 'Arujá', uf: 'SP', dest: 'Fábrica Beta',
    endereco: 'Rua B, 2', cep: '07400000', peso: 80, itens: 1, status: 'pendente', geoStatus: 'ok', geoPrec: 'numero', lat: -23.39, lng: -46.32, origem: 'email' }); F.fire(); });
  await p.waitForTimeout(500);
  const aviso = await p.$('#aviso-coleta:not([hidden])');
  const avTxt = aviso ? (await aviso.textContent()).replace(/\s+/g, ' ') : '';
  ok(!!aviso && avTxt.includes('Nova coleta: NF 7002') && avTxt.includes('Fábrica Beta · Arujá · 80 kg') && avTxt.includes('2 veículos estão na rua hoje'), 'coleta nova chega e aparece o aviso: ' + avTxt);
  await p.screenshot({ path: 'encaixe-aviso-1440.png' });
  const antes = chamadas;
  await p.click('#aviso-coleta .btn-sm.on'); await p.waitForTimeout(800);
  ok(await p.evaluate(() => document.getElementById('modal-pedido').classList.contains('open') && document.getElementById('ped-tit').textContent.includes('7002')), '"Ver quem pode buscar" abre a coleta nova');
  ok(chamadas === antes + 1 && await p.evaluate(() => document.getElementById('aviso-coleta').hidden), 'calcula na hora e o aviso fecha');
  await p.evaluate(() => window.fecharPedido()); await p.waitForTimeout(200);
  // a mesma coleta não avisa de novo; entrega nova não avisa
  await p.evaluate(() => { const F = window.__FAKE; F.setAt('empresas/emp1/pedidos_rota/8001', { nf: '8001', tipo: 'entrega', cidade: 'Guarulhos', peso: 10, status: 'pendente', geoStatus: 'ok', lat: -23.45, lng: -46.5 }); F.fire(); });
  await p.waitForTimeout(400);
  ok(await p.evaluate(() => document.getElementById('aviso-coleta').hidden), 'entrega nova não abre o aviso de coleta');

  // ── 7. rota que mudou desde o cálculo: pede para calcular de novo ─────────
  await p.evaluate(() => window.abrirPedido('C_7002', { encaixe: true })); await p.waitForTimeout(800);
  await p.evaluate((t) => { const F = window.__FAKE; F.setAt('entregador/' + t + '/baixas/1', { status: 'feito', hora: Date.now() }); F.fire(); }, TOK1);
  await p.waitForTimeout(300);
  const ndlg = dialogos.length;
  await p.click('#ped-enc .enc-op.melhor button'); await p.waitForTimeout(400);
  const mudou = (await p.textContent('#ped-enc')).replace(/\s+/g, ' ');
  ok(dialogos.length === ndlg && mudou.includes('A rota mudou desde o cálculo'), 'baixa nova depois do cálculo: não grava e pede para calcular de novo');
  await p.evaluate(() => window.fecharPedido());

  // ── 8. celular: a caixa cabe na tela ──────────────────────────────────────
  await p.setViewportSize({ width: 390, height: 844 }); await p.waitForTimeout(200);
  await p.evaluate(() => window.abrirPedido('C_7002', { encaixe: true })); await p.waitForTimeout(800);
  const larg = await p.evaluate(() => { const e = document.getElementById('ped-enc'); return { w: e.scrollWidth, c: e.clientWidth }; });
  ok(larg.w <= larg.c + 1, 'no celular as opções cabem sem rolagem lateral');
  await p.evaluate(() => document.getElementById('ped-enc').scrollIntoView());
  await p.screenshot({ path: 'encaixe-390.png' });

  ok(errs.length === 0, 'nenhum erro de JavaScript no painel: ' + JSON.stringify(errs.slice(0, 3)));

  // ── 9. motorista: a parada nova aparece na ordem e as baixas continuam no número certo ──
  const dbFinal = await p.evaluate(() => JSON.parse(JSON.stringify(window.__FAKE.db.entregador)));
  const dctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  await dctx.route(/gstatic\.com\/firebasejs\/[\d.]+\/(firebase-[a-z]+\.js)/, (r) => { const f = r.request().url().match(/(firebase-[a-z]+\.js)/)[1]; r.fulfill({ path: path.join(__dirname, 'fakefb', f), contentType: 'text/javascript' }); });
  await dctx.route(/fonts\.googleapis|fonts\.gstatic/, (r) => r.abort());
  const e1 = dbFinal[TOK1]; delete e1.baixas[1];   // volta ao estado do encaixe: só a 6001 com baixa
  await dctx.addInitScript((sd) => { window.__FAKE = { user: null, db: sd }; }, { entregador: { [TOK1]: e1 } });
  const m = await dctx.newPage();
  const merrs = [];
  m.on('pageerror', (e) => merrs.push(e.message));
  m.on('console', (x) => { if (x.type() === 'error' && !/net::|Failed to load resource/.test(x.text())) merrs.push(x.text()); });
  await m.goto('http://127.0.0.1:8771/motorista.html#' + TOK1); await m.waitForTimeout(800);
  const ordem = await m.$$eval('.lista > li', (ls) => ls.map((l) => l.id + ':' + l.querySelector('.num').textContent + ':' + l.querySelector('.nf').textContent));
  ok(ordem.join(' ') === 'p-0:1:NF 6001 p-1:2:NF 6002 p-3:3:NF 7001 p-2:4:NF 6003', 'motorista vê a coleta encaixada no lugar certo: ' + ordem.join(' '));
  ok((await m.$$('#p-1.prox')).length === 1, 'a próxima continua sendo a 6002');
  const t3 = (await m.textContent('#p-3')).replace(/\s+/g, ' '), tr = (await m.textContent('.resumo')).replace(/\s+/g, ' ');
  ok(t3.includes('Nova') && tr.includes('1 de 4'), 'a coleta aparece marcada como "Nova" e o total vira 4: ' + t3.slice(0, 80) + ' | ' + tr);
  // escritório encaixa mais uma enquanto a página está aberta
  await m.evaluate((t) => { const F = window.__FAKE; F.setAt('entregador/' + t + '/paradas/4', { nf: '7002', tipo: 'coleta', dest: 'Fábrica Beta', cidade: 'Arujá', lat: -23.39, lng: -46.32, peso: 80, itens: 1, ordem: 4 });
    F.setAt('entregador/' + t + '/paradas/2/ordem', 5); F.fire(); }, TOK1);
  await m.waitForTimeout(400);
  const banner = await m.$('.nova');
  ok(!!banner && (await banner.textContent()).includes('Nova parada na sua rota'), 'parada nova chega com a página aberta: aparece o aviso');
  const ordem2 = await m.$$eval('.lista > li', (ls) => ls.map((l) => l.querySelector('.nf').textContent).join(' '));
  ok(ordem2 === 'NF 6001 NF 6002 NF 7001 NF 7002 NF 6003', 'e entra na ordem: ' + ordem2);
  await m.screenshot({ path: 'encaixe-motorista-390.png', fullPage: true });
  await m.click('.nova button'); await m.waitForTimeout(150);
  ok(!(await m.$('.nova')), '"Ok" fecha o aviso');
  // baixa na coleta encaixada: grava no número dela (3), não na posição da lista
  await m.click('#p-3 [data-acao="feito"]'); await m.waitForTimeout(150);
  await m.click('#p-3 button[type="submit"]'); await m.waitForTimeout(1200);
  const bx = await m.evaluate((t) => window.__FAKE.db.entregador[t].baixas, TOK1);
  ok(bx[3] && bx[3].status === 'feito' && !bx[2], 'a baixa da coleta encaixada vai para a parada 3 (a dela); a 6003 continua sem baixa');
  ok(merrs.length === 0, 'nenhum erro de JavaScript na tela do motorista: ' + JSON.stringify(merrs.slice(0, 3)));

  await b.close();
  console.log(falhas ? `\n${falhas} FALHA(S)` : '\nTudo certo');
  process.exit(falhas ? 1 : 0);
})();
