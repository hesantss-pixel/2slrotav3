// Segurança da entrada (12/12/2026): senha provisória com troca obrigatória, duas etapas do
// administrador (login com código e ativação na página Acessos) e alertas de segurança.
const { chromium } = require('playwright');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const ADMIN = 'PGblgW7V26SJ6W8UYPFj3dqlDGm2';
(async () => {
  const b = await chromium.launch();

  // ── 1. Acesso criado pelo administrador: senha provisória e troca obrigatória ──
  const seedAdm = seedEmpresa({ acesso: { [ADMIN]: true }, membros: { [ADMIN]: 'principal' } }, ADMIN, 'principal');
  const A = await open(b, 'index.html', 1440, 900, (sd) => {
    window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', emailVerified: false, getIdToken: async () => 'T' }, db: sd };
    try { localStorage.setItem('rv3_senha_demo', 'senhaVelha1'); } catch (e) {}
  }, false, seedAdm);
  A.p.on('dialog', (d) => d.accept());
  await A.p.evaluate(() => { window.__abertos = []; window.open = (u) => { window.__abertos.push(u); return null; }; });
  await A.p.click('#sb-acessos'); await A.p.waitForTimeout(500);
  ok(!(await A.p.$('#ac-senha')), 'não existe mais campo para digitar a senha do acesso');
  ok((await A.p.evaluate(() => localStorage.getItem('rv3_senha_demo'))) === null, 'a senha que ficava lembrada no navegador foi apagada');
  const senhas = [];
  for (const [nome, email] of [['Bia', 'bia@x.com.br'], ['Caio', 'caio@x.com.br']]) {
    await A.p.fill('#ac-nome', nome); await A.p.fill('#ac-email', email);
    await A.p.click('#ac-criar'); await A.p.waitForTimeout(500);
    const c = (await A.p.evaluate(() => window.__FAKE.criados)).find((x) => x.email === email);
    senhas.push(c && c.pw);
  }
  ok(senhas.every((x) => /^rv3-[a-z2-9]{10}$/.test(x || '')) && senhas[0] !== senhas[1], 'cada acesso recebe uma senha provisória própria, de 10 caracteres: ' + JSON.stringify(senhas));
  let db = await A.p.evaluate(() => window.__FAKE.db);
  ok(db.senhas && db.senhas['uid-bia'] && db.senhas['uid-bia'].provisoria === true && db.senhas['uid-caio'].provisoria === true, 'o banco marca a senha como provisória (senhas/<uid>)');
  const res = await A.p.textContent('#ac-resultado');
  ok(res.includes('Senha provisória') && res.includes('No primeiro login a pessoa cria a senha dela'), 'o resultado diz que a senha é provisória');
  await A.p.click('#ac-resultado .btn-wa'); await A.p.waitForTimeout(100);
  const msg = decodeURIComponent((await A.p.evaluate(() => window.__abertos[0] || '')).split('text=')[1] || '');
  ok(msg.includes('Senha provisória: ' + senhas[1]) && msg.includes('No primeiro acesso o sistema pede para você criar a sua senha.'), 'a mensagem do WhatsApp avisa que a senha é provisória');
  await A.p.screenshot({ path: 'seg-acessos-1440.png', fullPage: true });
  ok((await A.p.textContent('#ac-demos')).includes('senha provisória'), 'a lista mostra quem ainda está com senha provisória');
  // conta antiga (sem marca): o administrador pede a troca
  await A.p.evaluate(() => { const F = window.__FAKE; F.db.acesso['uid-velho'] = 'demo'; F.db.demos['uid-velho'] = { nome: 'Velho', email: 'velho@x.com.br', criado: Date.now() - 864e5, expira: Date.now() + 5 * 864e5 }; });
  await A.p.click('#sb-dashboard, .sb-item[data-page="dashboard"]'); await A.p.click('#sb-acessos'); await A.p.waitForTimeout(500);
  await A.p.click('#ac-demos .ac-row:has-text("velho@x.com.br") button:has-text("Pedir nova senha")'); await A.p.waitForTimeout(400);
  db = await A.p.evaluate(() => window.__FAKE.db);
  ok(db.senhas['uid-velho'] && db.senhas['uid-velho'].provisoria === true, '"Pedir nova senha" marca a conta para trocar no próximo login');
  ok(!(await A.p.isVisible('#ac-demos .ac-row:has-text("velho@x.com.br") button:has-text("Pedir nova senha")')), 'depois de pedir, o botão some e aparece "senha provisória"');
  ok(!A.errs.length, 'administrador sem erros: ' + JSON.stringify(A.errs.slice(0, 3)));

  // a pessoa entra com a senha provisória e precisa criar a dela
  const seedBia = { acesso: { 'uid-bia': 'demo' }, demos: { 'uid-bia': { email: 'bia@x.com.br', criado: Date.now(), expira: Date.now() + 7 * 864e5 } }, senhas: { 'uid-bia': { provisoria: true, em: Date.now() } } };
  const P = await open(b, 'index.html', 390, 844, (arg) => { window.__FAKE = { db: arg.sd, accounts: { 'bia@x.com.br': arg.pw } }; }, true, { sd: seedBia, pw: senhas[0] });
  await P.p.fill('#login-email', 'bia@x.com.br'); await P.p.fill('#login-senha', senhas[0]); await P.p.click('#login-btn'); await P.p.waitForTimeout(700);
  ok(await P.p.isVisible('#senha-screen') && !(await P.p.isVisible('.sidebar')) && !(await P.p.evaluate(() => document.body.classList.contains('autorizado'))), 'entrou com a senha provisória: aparece "Crie a sua senha" e o sistema fica fechado');
  await P.p.screenshot({ path: 'seg-crie-senha-390.png' });
  const tenta = async (a, c) => { await P.p.fill('#sn-nova', a); await P.p.fill('#sn-conf', c); await P.p.click('#sn-btn'); await P.p.waitForTimeout(250); return P.p.textContent('#sn-msg'); };
  ok((await tenta('curta1', 'curta1')).includes('8 caracteres'), 'senha curta é recusada');
  ok((await tenta('sonumerosaqui', 'sonumerosaqui')).includes('letras e números'), 'senha sem número é recusada');
  ok((await tenta(senhas[0], senhas[0])).includes('provisória'), 'repetir a senha provisória é recusado');
  ok((await tenta('Transporte2026', 'Transporte2027')).includes('não são iguais'), 'senhas diferentes são recusadas');
  await tenta('Transporte2026', 'Transporte2026'); await P.p.waitForTimeout(700);
  const FB = await P.p.evaluate(() => ({ acc: window.__FAKE.accounts['bia@x.com.br'], sn: window.__FAKE.db.senhas['uid-bia'] }));
  ok(FB.acc === 'Transporte2026' && FB.sn.provisoria === false, 'senha trocada no Firebase e marcada como própria');
  ok(await P.p.evaluate(() => document.body.classList.contains('autorizado')) && !(await P.p.isVisible('#senha-screen')), 'depois de criar a senha, entra no sistema');
  ok(!P.errs.length, 'sem erros: ' + JSON.stringify(P.errs.slice(0, 3)));
  // sessão antiga: o Firebase pede login recente
  const P2 = await open(b, 'index.html', 390, 844, (sd) => { window.__FAKE = { user: { uid: 'uid-bia', email: 'bia@x.com.br', getIdToken: async () => 'T' }, db: sd, exigeLoginRecente: true }; }, true, seedBia);
  await P2.p.waitForTimeout(400);
  await P2.p.fill('#sn-nova', 'Transporte2026'); await P2.p.fill('#sn-conf', 'Transporte2026'); await P2.p.click('#sn-btn'); await P2.p.waitForTimeout(300);
  ok((await P2.p.textContent('#sn-msg')).includes('saia e entre de novo'), 'sessão antiga: pede para sair e entrar de novo antes de trocar');
  ok((await P2.p.evaluate(() => window.__FAKE.db.senhas['uid-bia'].provisoria)) === true, 'e continua marcada como provisória');
  // regras do banco sem o nó "senhas": a entrada não trava
  const P3 = await open(b, 'index.html', 390, 844, (sd) => { window.__FAKE = { user: { uid: 'uid-bia', email: 'bia@x.com.br', getIdToken: async () => 'T' }, db: sd, deny: ['senhas'] }; }, true, seedBia);
  await P3.p.waitForTimeout(500);
  ok(!(await P3.p.isVisible('#senha-screen')) && await P3.p.evaluate(() => document.body.classList.contains('autorizado')), 'regras antigas (sem "senhas"): entra normalmente, sem travar');

  // ── 2. Duas etapas: login com código ──
  const seedJoao = seedEmpresa({}, 'uid-joao', 'emp1');
  const L = await open(b, 'index.html', 1440, 900, (sd) => {
    window.__FAKE = { db: sd, accounts: { 'joao@empresa.com.br': 'SenhaBoa123' }, codigoCerto: '482913',
      mfa: { 'joao@empresa.com.br': [{ uid: 'fator-1', factorId: 'totp', displayName: 'App', enrollmentTime: new Date().toUTCString() }] } };
  }, false, seedJoao);
  await L.p.fill('#login-email', 'joao@empresa.com.br'); await L.p.fill('#login-senha', 'SenhaBoa123'); await L.p.click('#login-btn'); await L.p.waitForTimeout(400);
  ok(await L.p.isVisible('#login-codigo') && !(await L.p.isVisible('#login-senha')) && (await L.p.textContent('#login-btn')) === 'Confirmar código', 'senha certa numa conta com duas etapas: pede o código do aplicativo');
  ok(!(await L.p.evaluate(() => document.body.classList.contains('autorizado'))), 'só a senha não abre o sistema');
  await L.p.screenshot({ path: 'seg-login-codigo-1440.png' });
  await L.p.fill('#login-codigo', '111111'); await L.p.click('#login-btn'); await L.p.waitForTimeout(300);
  ok((await L.p.textContent('#login-msg')).includes('Código errado') && await L.p.isVisible('#login-codigo'), 'código errado: avisa e continua pedindo o código');
  await L.p.fill('#login-codigo', '4829'); await L.p.click('#login-btn'); await L.p.waitForTimeout(150);
  ok((await L.p.textContent('#login-msg')).includes('6 números'), 'código incompleto: pede os 6 números');
  await L.p.click('#login-reset'); await L.p.waitForTimeout(100);
  ok(await L.p.isVisible('#login-senha') && !(await L.p.isVisible('#login-codigo')), '"Voltar" volta para e-mail e senha');
  await L.p.fill('#login-senha', 'SenhaBoa123'); await L.p.click('#login-btn'); await L.p.waitForTimeout(400);
  await L.p.fill('#login-codigo', '482913'); await L.p.click('#login-btn'); await L.p.waitForTimeout(900);
  ok(await L.p.evaluate(() => document.body.classList.contains('autorizado')), 'código certo: entra no sistema');
  ok(!L.errs.length, 'sem erros: ' + JSON.stringify(L.errs.slice(0, 3)));

  // ── 3. Duas etapas: o administrador liga na página Acessos ──
  const seedAdm2 = { ...seedAdm, seguranca: { eventos: { '2026-12': {
    'k1': { tipo: 'ip_bloqueado', ip: '45.1.2.3', falhas: 30, minutos: 15, em: Date.now() - 3600e3 },
    'k2': { tipo: 'admin_aparelho_novo', ip: '189.5.6.7', ua: 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36', em: Date.now() - 60e3 },
    'k3': { tipo: '<img src=x onerror=alert(1)>', em: Date.now() - 30e3 } } } } };
  const E = await open(b, 'index.html', 390, 844, (sd) => {
    window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', emailVerified: false, getIdToken: async () => 'T' }, db: sd,
      accounts: { 'henrique@rotav3.com.br': 'SenhaAdmin1' }, codigoCerto: '135790' };
  }, true, seedAdm2);
  E.p.on('dialog', (d) => d.accept());
  await E.p.waitForTimeout(400);
  ok(await E.p.evaluate(() => document.getElementById('sb-acessos').classList.contains('tem-alerta')), 'alerta não visto: ponto vermelho em "Acessos" no menu');
  await E.p.evaluate(() => irParaPagina('acessos')); await E.p.waitForTimeout(500);
  const seg = await E.p.textContent('#ac-seg');
  ok(seg.includes('IP 45.1.2.3 bloqueado por 15 minutos depois de 30 tentativas') && seg.includes('Chrome no Android, IP 189.5.6.7'), 'alertas listados em português, com o navegador resumido');
  ok(seg.indexOf('189.5.6.7') < seg.indexOf('45.1.2.3'), 'o alerta mais recente vem primeiro');
  ok(!(await E.p.$('#ac-seg img')), 'texto vindo do banco não vira HTML (sem injeção)');
  ok(!(await E.p.evaluate(() => document.getElementById('sb-acessos').classList.contains('tem-alerta'))), 'abrir a página tira o ponto vermelho');
  ok((await E.p.textContent('#ac-2fa')).includes('Desligado'), 'duas etapas aparece como desligado');
  await E.p.click('#ac-2fa button:has-text("Ligar duas etapas")'); await E.p.waitForTimeout(300);
  ok((await E.p.textContent('#ac-2fa')).includes('confirme o seu e-mail') && (await E.p.evaluate(() => window.__FAKE.verificacaoEnviada)) === 1, 'e-mail não confirmado: manda o link de confirmação primeiro');
  await E.p.click('#ac-2fa button:has-text("Já confirmei")'); await E.p.waitForTimeout(300);
  ok((await E.p.textContent('#f2-msg')).includes('ainda não aparece como confirmado'), '"Já confirmei" sem ter confirmado: avisa');
  await E.p.evaluate(() => { window.__FAKE.verificados = ['henrique@rotav3.com.br']; });
  await E.p.click('#ac-2fa button:has-text("Já confirmei")'); await E.p.waitForTimeout(300);
  ok(await E.p.isVisible('#f2-senha'), 'e-mail confirmado: pede a senha atual');
  await E.p.fill('#f2-senha', 'SenhaAdmin1'); await E.p.click('#f2-cont'); await E.p.waitForTimeout(300);
  ok((await E.p.textContent('#f2-msg')).includes('Identity Platform'), 'TOTP ainda desligado no Firebase: explica o que falta');
  await E.p.evaluate(() => { window.__FAKE.totpLigado = true; });
  await E.p.fill('#f2-senha', 'errada'); await E.p.click('#f2-cont'); await E.p.waitForTimeout(300);
  ok((await E.p.textContent('#f2-msg')).includes('Senha incorreta'), 'senha errada: avisa');
  await E.p.fill('#f2-senha', 'SenhaAdmin1'); await E.p.click('#f2-cont'); await E.p.waitForTimeout(400);
  const href = await E.p.getAttribute('#ac-2fa a.btn-sm', 'href');
  ok(/^otpauth:\/\/totp\/ROTAV3:henrique%40rotav3\.com\.br\?secret=JBSWY3DPEHPK3PXP/.test(href || '') && (await E.p.textContent('#f2-chave')) === 'JBSWY3DPEHPK3PXP', 'mostra o link que abre o aplicativo autenticador e a chave para digitar');
  await E.p.screenshot({ path: 'seg-2fa-codigo-390.png', fullPage: true });
  await E.p.fill('#f2-cod', '000000'); await E.p.click('#f2-conf'); await E.p.waitForTimeout(300);
  ok((await E.p.textContent('#f2-msg')).includes('Código errado'), 'código errado na ativação: avisa');
  await E.p.fill('#f2-cod', '135790'); await E.p.click('#f2-conf'); await E.p.waitForTimeout(400);
  ok((await E.p.textContent('#ac-2fa')).includes('Ligado') && ((await E.p.evaluate(() => window.__FAKE.mfa['henrique@rotav3.com.br'])) || []).length === 1, 'código certo: duas etapas ligadas');
  ok(!E.errs.length, 'sem erros: ' + JSON.stringify(E.errs.slice(0, 3)));
  // registro de acesso do administrador leva o código do navegador; o de cliente não
  const corpos = [];
  const R = await open(b, 'index.html', 1440, 900, (sd) => { window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', getIdToken: async () => 'T' }, db: sd }; }, false, seedAdm,
    async (ctx) => { await ctx.route(/railway\.app\/registro/, (r) => { corpos.push(JSON.parse(r.request().postData() || '{}')); r.fulfill({ contentType: 'application/json', body: '{"ok":true}', headers: { 'Access-Control-Allow-Origin': '*' } }); }); });
  await R.p.waitForTimeout(800);
  ok(corpos.length && corpos[0].tipo === 'acesso' && /^[0-9a-f]{24}$/.test(corpos[0].aparelho || ''), 'administrador: o registro de acesso leva o código aleatório do navegador');
  const cod1 = corpos[0] && corpos[0].aparelho;
  await R.p.reload(); await R.p.waitForTimeout(800);
  ok(corpos[1] && corpos[1].aparelho === cod1, 'o mesmo navegador manda o mesmo código');
  const corposC = [];
  const RC = await open(b, 'index.html', 1440, 900, (sd) => { window.__FAKE = { user: { uid: 'uid-joao', email: 'joao@empresa.com.br', getIdToken: async () => 'T' }, db: sd }; }, false, seedJoao,
    async (ctx) => { await ctx.route(/railway\.app\/registro/, (r) => { corposC.push(JSON.parse(r.request().postData() || '{}')); r.fulfill({ contentType: 'application/json', body: '{"ok":true}', headers: { 'Access-Control-Allow-Origin': '*' } }); }); });
  await RC.p.waitForTimeout(800);
  ok(corposC.length && !('aparelho' in corposC[0]), 'cliente: o registro de acesso não leva código de navegador');
  await b.close();
  console.log(falhas ? `${falhas} FALHA(S)` : 'Tudo certo');
  process.exit(falhas ? 1 : 0);
})();
