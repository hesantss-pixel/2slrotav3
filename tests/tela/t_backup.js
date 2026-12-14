// Cópia do banco na página Acessos (14/12/2026): estado da cópia diária, "Baixar cópia agora" e
// "Abrir cópia que chegou por e-mail" com um .rv3 trancado pelo próprio backend/backup.py.
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const ADMIN = 'PGblgW7V26SJ6W8UYPFj3dqlDGm2';
const BACKEND = path.join(__dirname, '..', '..', 'backend');

(async () => {
  // .rv3 de verdade, gerado pelo servidor (mesmo formato do e-mail)
  const pasta = fs.mkdtempSync(path.join(os.tmpdir(), 'rv3bk-'));
  const rv3 = path.join(pasta, 'rotav3-backup-2026-12-14.rv3');
  const DADOS = { empresas: { emp1: { info: { nome: 'Transportadora Exemplo' }, pedidos_rota: { 7: { nf: '7', cidade: 'São Paulo' } } } } };
  execFileSync('python3', ['-I', '-c', `import sys,json; sys.path.insert(0, sys.argv[1]); import backup; open(sys.argv[2],'wb').write(backup.trancar(json.dumps(json.loads(sys.argv[3]), ensure_ascii=False).encode(), 'senha do backup 123'))`, BACKEND, rv3, JSON.stringify(DADOS)]);

  const b = await chromium.launch();
  const agora = Date.now();
  const seed = { ...seedEmpresa({ acesso: { [ADMIN]: true }, membros: { [ADMIN]: 'principal' } }, ADMIN, 'principal'),
    seguranca: { backup: { config: { ligado: true, hora: 3, meio: 'resend', para: 'he***@gmail.com' },
      auto: { dia: '2026-12-14', ok: true, em: agora - 3600e3, bytes: 2.5 * 1048576, empresas: 2, pedidos: 340 } } } };
  let pedidosBackup = 0;
  const A = await open(b, 'index.html', 390, 844, (sd) => {
    window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', getIdToken: async () => 'T' }, db: sd };
  }, true, seed, async (ctx) => {
    await ctx.route(/railway\.app\/backup/, (r) => {
      pedidosBackup++;
      const auth = r.request().headers()['authorization'];
      if (r.request().method() === 'OPTIONS') return r.fulfill({ status: 204, headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Authorization' } });
      r.fulfill({ status: auth === 'Bearer T' ? 200 : 401, contentType: 'application/json', headers: { 'Access-Control-Allow-Origin': '*' }, body: JSON.stringify({ empresas: { principal: { info: { nome: 'Sua operação' } } } }) });
    });
  });
  A.p.on('dialog', (d) => d.accept());
  await A.p.evaluate(() => irParaPagina('acessos')); await A.p.waitForTimeout(500);
  const est = await A.p.textContent('#ac-backup');
  ok(est.includes('Cópia diária ligada') && est.includes('he***@gmail.com') && est.includes('2,5 MB') && est.includes('340 pedidos'), 'mostra a cópia diária ligada, para quem vai e a última enviada: ' + est.slice(0, 160));
  ok(!est.includes('Nenhuma cópia nos últimos 7 dias'), 'com cópia recente, sem aviso');
  await A.p.screenshot({ path: 'backup-acessos-390.png', fullPage: true });

  const [dl] = await Promise.all([A.p.waitForEvent('download', { timeout: 8000 }), A.p.click('#bk-baixar')]);
  const baixado = JSON.parse(fs.readFileSync(await dl.path(), 'utf8'));
  ok(/^rotav3-backup-\d{4}-\d{2}-\d{2}\.json$/.test(dl.suggestedFilename()) && baixado.empresas.principal.info.nome === 'Sua operação', '"Baixar cópia agora" baixa o .json do servidor com o login do administrador: ' + dl.suggestedFilename());
  await A.p.waitForTimeout(200);
  ok((await A.p.textContent('#bk-msg')).includes('Cópia baixada'), 'avisa que baixou e que tem dados dos clientes');

  // abrir a cópia do e-mail
  await A.p.click('.bk-abrir summary');
  await A.p.setInputFiles('#bk-arq', rv3);
  await A.p.fill('#bk-senha', 'senha errada');
  await A.p.click('#bk-abrir-btn'); await A.p.waitForTimeout(2500);
  ok((await A.p.textContent('#bk-msg')).includes('Senha errada'), 'senha errada: avisa e não abre');
  await A.p.fill('#bk-senha', 'senha do backup 123');
  const [dl2] = await Promise.all([A.p.waitForEvent('download', { timeout: 15000 }), A.p.click('#bk-abrir-btn')]);
  const aberto = JSON.parse(fs.readFileSync(await dl2.path(), 'utf8'));
  ok(dl2.suggestedFilename() === 'rotav3-backup-2026-12-14.json' && aberto.empresas.emp1.pedidos_rota['7'].cidade === 'São Paulo', 'senha certa: a cópia trancada pelo servidor abre no navegador e vira o .json para importar');
  ok((await A.p.inputValue('#bk-senha')) === '', 'a senha some do campo depois de abrir');
  const lixo = path.join(pasta, 'outro.rv3'); fs.writeFileSync(lixo, 'nao sou backup nenhum, só um texto qualquer para testar');
  await A.p.setInputFiles('#bk-arq', lixo); await A.p.fill('#bk-senha', 'x'); await A.p.click('#bk-abrir-btn'); await A.p.waitForTimeout(300);
  ok((await A.p.textContent('#bk-msg')).includes('não é uma cópia do ROTAV3'), 'arquivo que não é cópia: avisa');
  ok(!A.errs.length, 'sem erros: ' + JSON.stringify(A.errs.slice(0, 3)));

  // cópia desligada e antiga: diz o que falta e avisa dos 7 dias
  const seed2 = { ...seed, seguranca: { backup: { config: { ligado: false, motivo: 'falta o envio de e-mail (RESEND_API_KEY), a senha do backup (BACKUP_SENHA)', hora: 3 },
    auto: { dia: '2026-12-01', ok: false, em: agora - 13 * 864e5, erro: 'Resend recusou (HTTP 403)' } } } };
  const B2 = await open(b, 'index.html', 1280, 800, (sd) => { window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', getIdToken: async () => 'T' }, db: sd }; }, false, seed2);
  await B2.p.evaluate(() => irParaPagina('acessos')); await B2.p.waitForTimeout(500);
  const e2 = await B2.p.textContent('#ac-backup');
  ok(e2.includes('Cópia diária desligada') && e2.includes('RESEND_API_KEY') && e2.includes('BACKUP_SENHA'), 'desligada: diz o que falta no servidor');
  ok(e2.includes('A última tentativa falhou') && e2.includes('HTTP 403'), 'mostra a falha da última tentativa');
  ok(e2.includes('Nenhuma cópia nos últimos 7 dias'), 'sem cópia boa há mais de 7 dias: avisa');
  // regras antigas (sem seguranca): não quebra a página
  const B3 = await open(b, 'index.html', 1280, 800, (sd) => { window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', getIdToken: async () => 'T' }, db: sd, deny: ['seguranca'] }; }, false, seed);
  await B3.p.evaluate(() => irParaPagina('acessos')); await B3.p.waitForTimeout(500);
  ok((await B3.p.textContent('#ac-backup')).includes('regras novas') && !B3.errs.length, 'regras antigas: explica e não dá erro');
  await b.close();
  fs.rmSync(pasta, { recursive: true, force: true });
  console.log(falhas ? `${falhas} FALHA(S)` : 'Tudo certo');
  process.exit(falhas ? 1 : 0);
})();
