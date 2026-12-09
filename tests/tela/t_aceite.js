// Contrato e termo de uso (09/12/2026): aceite no primeiro acesso, com registro; quem não
// responde pela empresa aceita só o termo e vê a faixa; demonstração aceita só o termo;
// rascunho não pede nada; aviso ao motorista no link com registro da ciência.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const { open } = require('./harness');
let falhas = 0;
const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };

const real = JSON.parse(fs.readFileSync(path.join(__dirname, '../../legal/versoes.json'), 'utf8'));
const EM_VIGOR = JSON.stringify({ ...real, provisorio: false, vigencia: '2027-01-04' });
const RASCUNHO = JSON.stringify({ ...real, provisorio: true });
const H_CONTRATO = real.docs.contrato.hash, H_USUARIO = real.docs.usuario.hash;
const CD = { nome: 'CD Cumbica', lat: -23.4245, lng: -46.3877 };

const seedBase = (arg) => {
  const base = (nf, lat, lng) => ({ nf, tipo: 'entrega', cidade: 'Guarulhos', uf: 'SP', dest: 'Cliente ' + nf, endereco: 'Rua ' + nf + ', 10',
    cep: '07010000', peso: 100, itens: 1, status: 'pendente', geoStatus: 'ok', geoPrec: 'numero', lat, lng });
  const db = arg.db || {
    acesso: { 'uid-ana': true, 'uid-bia': true, 'uid-caio': true, 'uid-vis': 'demo' },
    membros: { 'uid-ana': 'emp1', 'uid-bia': 'emp1', 'uid-caio': 'emp2' },
    demos: { 'uid-vis': { email: 'v@x.com', criado: Date.now(), expira: Date.now() + 864e5 } },
    empresas: {
      emp1: { info: { nome: 'Transportadora Alfa' }, config: { deposito: arg.cd },
        pedidos_rota: { 9001: base('9001', -23.45, -46.53), 9002: base('9002', -23.44, -46.50) } },
      emp2: { info: { nome: 'Beta Logística' }, config: { deposito: arg.cd } },
    },
  };
  window.__FAKE = { user: { uid: arg.uid, email: arg.email, getIdToken: async () => 'T' }, db };
};

async function abrir(b, uid, email, manifesto, db, W = 1440, Hh = 900) {
  const chamadas = [];
  const rotas = async (ctx) => {
    await ctx.route(/\/legal\/versoes\.json/, (r) => r.fulfill({ contentType: 'application/json', body: manifesto }));
    await ctx.route(/railway\.app\/registro/, (r) => { chamadas.push(JSON.parse(r.request().postData())); r.fulfill({ contentType: 'application/json', body: '{"ok":true}' }); });
    await ctx.route(/railway\.app\/solve/, (r) => {
      const body = JSON.parse(r.request().postData());
      r.fulfill({ contentType: 'application/json', body: JSON.stringify({ routes: [{ veiculo: 'Fiorino', veiculo_id: 'fiorino', pedidos: body.pedidos, km: 20, mins: 90, volta: false, tracado: null }], nao_alocados: [], fonte_distancia: 'OSRM' }) });
    });
    await ctx.route(/railway\.app\/(avaliar|tracado|km-rastro)/, (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{}' }));
  };
  const o = await open(b, 'index.html', W, Hh, seedBase, false, { uid, email, cd: CD, db }, rotas);
  o.p.on('dialog', (d) => d.accept());
  await o.p.waitForTimeout(700);
  return { ...o, chamadas };
}
const tela = (p) => p.evaluate(() => ({
  aceite: !document.getElementById('aceite-screen').hidden,
  app: document.body.classList.contains('autorizado'),
  login: !document.getElementById('auth-screen').hidden,
  tit: document.getElementById('ac-tit').textContent,
  p: document.getElementById('ac-p').textContent.replace(/\s+/g, ' '),
  radio: !document.getElementById('ac-op').hidden,
  check: !document.getElementById('ac-check-l').hidden,
  checkTxt: document.getElementById('ac-check-t').textContent.replace(/\s+/g, ' '),
  docs: [...document.querySelectorAll('#ac-docs a')].map((a) => a.getAttribute('href')),
  btn: document.getElementById('ac-btn').disabled,
  btnTxt: document.getElementById('ac-btn').textContent,
  aviso: document.getElementById('ac-aviso').hidden ? '' : document.getElementById('ac-aviso').textContent,
  faixa: document.getElementById('faixa-contrato').hidden ? '' : document.getElementById('faixa-contrato').textContent.replace(/\s+/g, ' '),
}));
const banco = (p) => p.evaluate(() => JSON.parse(JSON.stringify(window.__FAKE.db)));

(async () => {
  const b = await chromium.launch();

  // ── 1. rascunho: nada é pedido ────────────────────────────────────────────
  {
    const { p, errs } = await abrir(b, 'uid-ana', 'ana@t.com.br', RASCUNHO);
    const t = await tela(p);
    ok(t.app && !t.aceite, 'documentos em rascunho: entra direto, sem pedir aceite');
    ok(!errs.length, 'sem erros (rascunho)');
    await p.context().close();
  }

  // ── 2. responsável aceita o contrato e o termo ────────────────────────────
  let dbDepois;
  {
    const { p, errs, chamadas } = await abrir(b, 'uid-ana', 'ana@t.com.br', EM_VIGOR);
    let t = await tela(p);
    ok(t.aceite && !t.app, 'documentos em vigor e nada aceito: a tela de aceite aparece antes do sistema');
    ok(t.tit === 'Contrato do ROTAV3' && t.p.includes('Transportadora Alfa precisa aceitar o contrato'), 'pede o contrato da empresa, pelo nome: ' + t.p);
    ok(t.radio && !t.check && t.btn, 'primeiro pergunta quem está aceitando; o botão fica travado');
    await p.screenshot({ path: 'aceite-1440.png' });
    await p.click('input[name="ac-resp"][value="sim"]'); await p.waitForTimeout(100);
    t = await tela(p);
    ok(t.docs.join() === 'legal/contrato.html,legal/usuario.html,legal/privacidade.html', 'mostra os links do contrato, do termo e da privacidade: ' + t.docs.join());
    ok(t.check && t.checkTxt.includes('em nome de Transportadora Alfa') && t.checkTxt.includes('Acordo de Tratamento de Dados') && t.checkTxt.includes('como usuário, o Termo de Uso'), 'caixa diz o que está sendo aceito: ' + t.checkTxt);
    ok(t.btn, 'sem marcar a caixa, não aceita');
    await p.check('#ac-check'); await p.waitForTimeout(50);
    ok(!(await tela(p)).btn, 'marcou: o botão libera');
    await p.click('#ac-btn'); await p.waitForTimeout(800);
    t = await tela(p);
    ok(t.app && !t.aceite && !t.faixa, 'aceitou: entra no sistema, sem faixa');
    const db = await banco(p);
    const u = db.aceites['uid-ana']['usuario_1-0'], c = db.aceites['uid-ana']['contrato_1-0'], e = db.empresas.emp1.aceite_contrato['1-0'];
    ok(u && u.doc === 'usuario' && u.versao === '1.0' && u.hash === H_USUARIO && typeof u.em === 'number' && u.eid === 'emp1' && u.responsavel === true && /HeadlessChrome|Mozilla/.test(u.ua),
      'registro do termo: versão, hash, hora, navegador, empresa e "responsável"');
    ok(c && c.doc === 'contrato' && c.hash === H_CONTRATO && c.empresa === 'Transportadora Alfa', 'registro do contrato no usuário, com o nome da empresa');
    ok(e && e.uid === 'uid-ana' && e.email === 'ana@t.com.br' && e.versao === '1.0' && e.hash === H_CONTRATO && e.registro === 'contrato_1-0', 'e na empresa: quem aceitou, versão e hash');
    ok(chamadas.some((x) => x.tipo === 'aceite' && x.chaves.join() === 'usuario_1-0,contrato_1-0'), 'pede ao servidor para completar o IP dos dois aceites');
    ok(chamadas.some((x) => x.tipo === 'acesso'), 'e registra o acesso (Marco Civil)');

    // a rota confirmada leva o aviso ao motorista no link
    await p.evaluate(() => window.irParaPagina('roteirizacao')); await p.waitForTimeout(300);
    await p.click('#veh-grid .veh-card >> nth=0'); await p.fill('#cap-kg-d', '2000');
    await p.click('text=Continuar →'); await p.waitForTimeout(150); await p.click('text=Gerar Rota Agora'); await p.waitForTimeout(1000);
    await p.click('#btn-confirmar-rota'); await p.waitForTimeout(1300);
    dbDepois = await banco(p);
    const ent = Object.values(dbDepois.entregador || {})[0];
    ok(ent && ent.info.aviso && ent.info.aviso.versao === '1.0' && ent.info.aviso.empresa === 'Transportadora Alfa', 'o link do motorista leva o aviso (versão e nome da transportadora)');
    ok(!errs.length, 'sem erros (responsável): ' + JSON.stringify(errs.slice(0, 2)));
    await p.context().close();
  }

  // ── 3. mesma pessoa de novo: entra direto ─────────────────────────────────
  {
    const { p, chamadas } = await abrir(b, 'uid-ana', 'ana@t.com.br', EM_VIGOR, dbDepois);
    const t = await tela(p);
    ok(t.app && !t.aceite, 'próximo acesso: entra direto');
    ok(chamadas.filter((x) => x.tipo === 'acesso').length === 1 && !chamadas.some((x) => x.tipo === 'aceite'), 'registra só o acesso');
    await p.context().close();
  }

  // ── 4. outra pessoa da mesma empresa: só o termo ──────────────────────────
  {
    const { p, errs } = await abrir(b, 'uid-bia', 'bia@t.com.br', EM_VIGOR, dbDepois);
    let t = await tela(p);
    ok(t.aceite && t.tit === 'Termo de uso do ROTAV3' && !t.radio && t.check, 'contrato já aceito pela empresa: pede só o termo de usuário');
    ok(t.docs.join() === 'legal/usuario.html,legal/privacidade.html' && t.checkTxt === 'Li e aceito o Termo de Uso para Usuários do ROTAV3.', 'com os links do termo e da privacidade');
    await p.check('#ac-check'); await p.click('#ac-btn'); await p.waitForTimeout(600);
    const db = await banco(p);
    const u = db.aceites['uid-bia']['usuario_1-0'];
    ok((await tela(p)).app && u && !('responsavel' in u) && !db.aceites['uid-bia']['contrato_1-0'], 'aceitou o termo e entrou (sem registro de contrato)');
    ok(!errs.length, 'sem erros (segundo usuário)');
    await p.context().close();
  }

  // ── 5. quem não responde pela empresa ─────────────────────────────────────
  let dbCaio;
  {
    const { p, errs } = await abrir(b, 'uid-caio', 'caio@b.com.br', EM_VIGOR, dbDepois, 390, 844);
    await p.click('input[name="ac-resp"][value="nao"]'); await p.waitForTimeout(100);
    let t = await tela(p);
    ok(t.aviso.includes('O contrato de Beta Logística continua pendente') && t.docs.join() === 'legal/usuario.html,legal/privacidade.html', '"não sou o responsável": avisa que o contrato fica pendente e mostra só o termo');
    await p.screenshot({ path: 'aceite-nao-390.png', fullPage: true });
    await p.check('#ac-check'); await p.click('#ac-btn'); await p.waitForTimeout(600);
    t = await tela(p);
    dbCaio = await banco(p);
    ok(t.app && dbCaio.aceites['uid-caio']['usuario_1-0'].responsavel === false && !dbCaio.empresas.emp2.aceite_contrato, 'entra no sistema; o termo fica com "não é o responsável"; a empresa continua sem contrato');
    ok(t.faixa.includes('O contrato de Beta Logística com a ROTAV3 ainda não foi aceito'), 'faixa avisa no topo do sistema');
    await p.screenshot({ path: 'aceite-faixa-390.png' });
    ok(!errs.length, 'sem erros (não responsável)');
    await p.context().close();
  }
  {
    const { p, errs } = await abrir(b, 'uid-caio', 'caio@b.com.br', EM_VIGOR, dbCaio);
    let t = await tela(p);
    ok(t.app && !t.aceite && t.faixa.includes('ainda não foi aceito'), 'no próximo acesso não pergunta de novo: entra com a faixa');
    await p.click('#faixa-contrato-btn'); await p.waitForTimeout(200);
    t = await tela(p);
    ok(t.aceite && t.radio, '"Sou o responsável: aceitar agora" abre o contrato');
    await p.click('input[name="ac-resp"][value="sim"]'); await p.waitForTimeout(80);
    t = await tela(p);
    ok(t.docs.join() === 'legal/contrato.html,legal/privacidade.html' && !t.checkTxt.includes('Termo de Uso'), 'como o termo já foi aceito, pede só o contrato');
    await p.check('#ac-check'); await p.click('#ac-btn'); await p.waitForTimeout(600);
    t = await tela(p);
    const db = await banco(p);
    ok(t.app && !t.faixa && db.empresas.emp2.aceite_contrato['1-0'].uid === 'uid-caio' && db.aceites['uid-caio']['contrato_1-0'], 'aceitou: contrato registrado e a faixa some');
    ok(!errs.length, 'sem erros (aceite pela faixa)');
    await p.context().close();
  }

  // ── 6. demonstração: só o termo ───────────────────────────────────────────
  {
    const { p, errs } = await abrir(b, 'uid-vis', 'v@x.com', EM_VIGOR);
    let t = await tela(p);
    ok(t.aceite && t.tit === 'Termo de uso do ROTAV3' && t.p.includes('conta de demonstração, com dados fictícios') && !t.radio, 'demonstração: pede só o termo e avisa que os dados são fictícios');
    await p.check('#ac-check'); await p.click('#ac-btn'); await p.waitForTimeout(700);
    const db = await banco(p);
    ok((await tela(p)).app && db.aceites['uid-vis']['usuario_1-0'].eid === 'demo_uid-vis' && !db.empresas['demo_uid-vis']?.aceite_contrato, 'aceitou e entrou na demonstração, sem contrato');
    ok(!errs.length, 'sem erros (demonstração)');
    await p.context().close();
  }

  // ── 7. sair na tela de aceite ─────────────────────────────────────────────
  {
    const { p } = await abrir(b, 'uid-bia', 'bia@t.com.br', EM_VIGOR);
    await p.click('#ac-sair'); await p.waitForTimeout(500);
    const t = await tela(p);
    ok(t.login && !t.app && !t.aceite, '"Sair" volta para o login sem entrar no sistema');
    await p.context().close();
  }

  // ── 8. motorista: aviso antes da rota ─────────────────────────────────────
  {
    const token = Object.keys(dbDepois.entregador)[0];
    const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
    await ctx.route(/gstatic\.com\/firebasejs\/[\d.]+\/(firebase-[a-z]+\.js)/, (r) => { const f = r.request().url().match(/(firebase-[a-z]+\.js)/)[1]; r.fulfill({ path: path.join(__dirname, 'fakefb', f), contentType: 'text/javascript' }); });
    await ctx.route(/fonts\.googleapis|fonts\.gstatic/, (r) => r.abort());
    await ctx.addInitScript((sd) => { window.__FAKE = { user: null, db: sd }; }, { entregador: dbDepois.entregador });
    const m = await ctx.newPage();
    const merrs = [];
    m.on('pageerror', (e) => merrs.push(e.message));
    await m.goto('http://127.0.0.1:8771/motorista.html#' + token); await m.waitForTimeout(700);
    const av = await m.$('.aviso-mot');
    const txt = av ? (await av.textContent()).replace(/\s+/g, ' ') : '';
    ok(!!av && txt.includes('gerenciada pela Transportadora Alfa') && txt.includes('Localização:') && txt.includes('Não repasse este link'), 'motorista vê o aviso antes da rota, com o nome da transportadora');
    ok(!(await m.$('.lista')), 'a lista de paradas só aparece depois');
    ok(await m.$eval('.aviso-mot a', (a) => a.getAttribute('href')) === 'legal/motorista.html', 'com link para o aviso completo');
    await m.screenshot({ path: 'aviso-motorista-390.png' });
    await m.click('[data-acao="ciente"]'); await m.waitForTimeout(500);
    const ci = await m.evaluate((t) => window.__FAKE.db.entregador[t].ciencia, token);
    ok(ci && ci.versao === '1.0' && typeof ci.em === 'number', 'registra a ciência (versão e hora) no link');
    ok(!!(await m.$('.lista')) && !(await m.$('.aviso-mot')), 'e mostra a rota');
    await m.reload(); await m.waitForTimeout(700);
    ok(!(await m.$('.aviso-mot')) && !!(await m.$('.lista')), 'abrindo de novo, vai direto para a rota');
    ok(!merrs.length, 'sem erros na tela do motorista: ' + JSON.stringify(merrs.slice(0, 2)));
    await ctx.close();
  }

  await b.close();
  console.log(falhas ? `\n${falhas} FALHA(S)` : '\nTudo certo');
  process.exit(falhas ? 1 : 0);
})();
