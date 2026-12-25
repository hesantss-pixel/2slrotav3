// Voltar uma cópia do banco, fotos e ensaio de restauração na página Acessos (25/12/2026).
// O servidor é simulado aqui; backend/tests/test_restauro.py confere o servidor de verdade.
const { chromium } = require('playwright');
const fs = require('fs'), os = require('os'), path = require('path');
const { open, seedEmpresa } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const ADMIN = 'PGblgW7V26SJ6W8UYPFj3dqlDGm2';

(async () => {
  const pasta = fs.mkdtempSync(path.join(os.tmpdir(), 'rv3volta-'));
  const rv3 = path.join(pasta, 'rotav3-backup-2026-12-25.rv3'); fs.writeFileSync(rv3, 'RV3B1xxxx');
  const b = await chromium.launch();
  const agora = Date.now();
  const base = seedEmpresa({ acesso: { [ADMIN]: true }, membros: { [ADMIN]: 'principal' } }, ADMIN, 'principal');
  const comEstado = (backup, eventos) => ({ ...base, seguranca: { backup, ...(eventos ? { eventos } : {}) } });
  const cfg = { ligado: true, hora: 3, para: 'he***@gmail.com' };
  const abrir = async (seed, W, servidor) => {
    const chamadas = [];
    const S = await open(b, 'index.html', W, 844, (sd) => {
      window.__FAKE = { user: { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2', email: 'henrique@rotav3.com.br', getIdToken: async () => 'T' }, db: sd };
    }, W < 500, seed, async (ctx) => {
      await ctx.route(/railway\.app\/backup\//, (r) => {
        const q = r.request(), cab = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Authorization', 'Access-Control-Allow-Methods': 'GET,POST' };
        if (q.method() === 'OPTIONS') return r.fulfill({ status: 204, headers: cab });
        const rota = q.url().replace(/^.*railway\.app/, '');
        const corpo = (q.postDataBuffer() || Buffer.from('')).toString('latin1');
        chamadas.push({ m: q.method(), rota, corpo, auth: q.headers()['authorization'] });
        const [status, resp] = servidor(q.method(), rota, corpo);
        r.fulfill({ status, headers: cab, contentType: Buffer.isBuffer(resp) ? 'application/octet-stream' : 'application/json', body: Buffer.isBuffer(resp) ? resp : JSON.stringify(resp) });
      });
    });
    const dialogos = [];
    S.aceitar = true;
    S.p.on('dialog', (d) => { dialogos.push(d.message()); S.aceitar ? d.accept() : d.dismiss(); });
    await S.p.evaluate(() => irParaPagina('acessos')); await S.p.waitForTimeout(500);
    return Object.assign(S, { chamadas, dialogos });
  };

  // ── voltar uma empresa ───────────────────────────────────────────────────
  const EMP = [{ eid: 'emp1', nome: 'Transportadora <b>Exemplo</b>', copia: { pedidos: 340, rotas: 12 }, hoje: { pedidos: 1, rotas: 0 } },
    { eid: 'emp2', nome: 'Outra', copia: { pedidos: 5, rotas: 1 }, hoje: { pedidos: 6, rotas: 1 } }];
  let falharAntes = 0, resposta = { tipo: 'dados', nome: 'Transportadora Exemplo', pedidos: 340, rotas: 12, links: 2, conferido: true, diferencas: [], sem_acesso: 1 };
  const A = await abrir(comEstado({ config: cfg, auto: { dia: '2026-12-25', ok: true, em: agora - 3600e3, bytes: 1e6, empresas: 2, pedidos: 345 },
    fotos: { dia: '2026-12-25', ok: true, em: agora - 3600e3, fotos: 38, partes: 1, bytes: 4 * 1048576 } }), 390, (m, rota) => {
    if (rota === '/backup/conferir') return [200, { tipo: 'dados', empresas: EMP }];
    if (rota.startsWith('/backup/empresa')) return falharAntes ? [falharAntes, { detail: 'Banco indisponível.' }] : [200, Buffer.from('RV3B1antes')];
    if (rota === '/backup/voltar') return [200, resposta];
    return [404, { detail: 'rota errada no teste' }];
  });
  const est = await A.p.textContent('#ac-backup');
  ok(est.includes('Fotos do motorista em dia') && est.includes('38 fotos novas') && est.includes('4,0 MB'), 'mostra a cópia das fotos: ' + est.slice(-90));
  await A.p.click('#bk-volta summary');
  await A.p.click('#bk-conferir'); await A.p.waitForTimeout(100);
  ok((await A.p.textContent('#bk-msg')).includes('Escolha o arquivo') && !A.chamadas.length, 'sem arquivo: pede o arquivo e não chama o servidor');
  await A.p.setInputFiles('#bk-varq', rv3);
  await A.p.click('#bk-conferir'); await A.p.waitForTimeout(300);
  const lista = await A.p.textContent('#bk-volta-res');
  ok(lista.includes('Na cópia: 340 pedidos e 12 rotas. Hoje: 1 pedido e 0 rotas.') && lista.includes('Outra'), 'mostra cada empresa: na cópia e hoje');
  ok(!(await A.p.$('#bk-volta-res b b')), 'nome da empresa não vira HTML');
  ok(A.chamadas[0].auth === 'Bearer T' && A.chamadas[0].corpo.includes('rotav3-backup-2026-12-25.rv3') && !A.chamadas[0].corpo.includes('name="senha"'), 'manda o arquivo com o login; sem senha digitada, não manda o campo');
  await A.p.screenshot({ path: 'restauro-390.png', fullPage: true });

  A.aceitar = false; A.chamadas.length = 0;
  await A.p.click('#bk-volta-res .btn-sm >> nth=0'); await A.p.waitForTimeout(200);
  ok(A.dialogos[0].includes('sai do sistema') && A.dialogos[0].includes('As outras empresas não mudam') && !A.chamadas.length, 'pergunta antes, diz o que se perde; cancelar não chama nada');
  A.aceitar = true; falharAntes = 503;
  await A.p.click('#bk-volta-res .btn-sm >> nth=0'); await A.p.waitForTimeout(400);
  ok(!A.chamadas.some((c) => c.rota === '/backup/voltar') && (await A.p.textContent('#bk-msg')).includes('nada foi trocado'), 'sem conseguir guardar como está agora, não troca nada');
  falharAntes = 0; A.chamadas.length = 0;
  const [dl] = await Promise.all([A.p.waitForEvent('download', { timeout: 8000 }), A.p.click('#bk-volta-res .btn-sm >> nth=0')]);
  await A.p.waitForTimeout(400);
  ok(/^rotav3-antes-emp1-\d{4}-\d\d-\d\d-\d\d-\d\d\.rv3$/.test(dl.suggestedFilename()), 'baixa a empresa como está agora: ' + dl.suggestedFilename());
  ok(A.chamadas.map((c) => c.rota.split('?')[0]).join() === '/backup/empresa,/backup/voltar', 'primeiro guarda, depois troca');
  const v = A.chamadas[1].corpo;
  ok(/name="empresa"\r\n\r\nemp1\r\n/.test(v) && /name="confirmo"\r\n\r\nemp1\r\n/.test(v), 'manda a empresa certa e a confirmação');
  const msg = await A.p.textContent('#bk-msg');
  ok(msg.includes('voltou com 340 pedidos e 12 rotas, conferidos') && msg.includes('1 pessoa tinha acesso'), 'diz o que voltou e quem ficou sem acesso: ' + msg);
  ok((await A.p.inputValue('#bk-varq')) === '' && (await A.p.textContent('#bk-volta-res')) === '', 'limpa o arquivo e a lista: não repete sem querer');

  // empresa que sumiu inteira (nada para guardar) e conferência que não bate
  falharAntes = 404; resposta = { ...resposta, conferido: false, diferencas: ['pedidos_rota/1'] };
  await A.p.setInputFiles('#bk-varq', rv3); await A.p.click('#bk-conferir'); await A.p.waitForTimeout(300);
  await A.p.click('#bk-volta-res .btn-sm >> nth=0'); await A.p.waitForTimeout(400);
  ok((await A.p.textContent('#bk-msg')).includes('achou diferenças') && (await A.p.getAttribute('#bk-msg', 'class')).includes('err'), 'empresa sem dados hoje pode voltar; diferença na conferência aparece como erro');
  ok(!A.errs.length, 'sem erros: ' + JSON.stringify(A.errs.slice(0, 3)));
  const sw = await A.p.evaluate(() => document.documentElement.scrollWidth);
  ok(sw <= 390, 'sem rolagem lateral no celular (' + sw + ')');

  // ── voltar fotos; cópia que falhou; alertas ──────────────────────────────
  const F = await abrir(comEstado({ config: cfg, auto: { dia: '2026-12-25', ok: false, em: agora, erro: 'Resend recusou (HTTP 403)' },
    fotos: { dia: '2026-12-25', ok: false, em: agora, erro: 'Resend recusou (HTTP 403)' } },
  { '2026-12': { a: { tipo: 'copia_falhou', dia: '2026-12-25', o_que: 'dados', motivo: 'Resend recusou <img src=x>', em: agora }, c: { tipo: 'copia_desligada', motivo: 'falta X', em: agora - 5 },
    d: { tipo: 'copia_atrasada', horas: 30, em: agora - 6 }, e: { tipo: 'copia_voltada', empresa: 'Outra', pedidos: 5, ip: '1.1.1.1', em: agora - 7 } } }), 1280, (m, rota) => (
    rota === '/backup/conferir' ? [200, { tipo: 'fotos', dia: '2026-12-24', links: 2, fotos: 38 }] : [200, { tipo: 'fotos', voltaram: 30, ja_existiam: 7, sem_link: 1 }]));
  ok((await F.p.textContent('#ac-backup')).includes('As fotos não foram copiadas'), 'falha das fotos aparece');
  const seg = await F.p.textContent('#ac-seg');
  ok(seg.includes('A cópia do banco de 25/12/2026 não saiu (dados)') && seg.includes('está desligada: falta X') && seg.includes('mais de 30 horas') && seg.includes('empresa Outra voltaram'), 'os quatro alertas da cópia têm texto próprio');
  ok(!(await F.p.$('#ac-seg img')), 'motivo do alerta não vira HTML');
  await F.p.click('#bk-volta summary'); await F.p.setInputFiles('#bk-varq', rv3); await F.p.fill('#bk-vsenha', 'antiga');
  await F.p.click('#bk-conferir'); await F.p.waitForTimeout(300);
  ok((await F.p.textContent('#bk-volta-res')).includes('38 fotos do motorista, copiadas em 24/12/2026') && F.chamadas[0].corpo.includes('antiga'), 'arquivo de fotos: diz quantas e de quando; senha antiga vai junto');
  await F.p.click('#bk-volta-res .btn-sm'); await F.p.waitForTimeout(300);
  ok((await F.p.textContent('#bk-msg')).includes('30 fotos voltaram, 7 já existiam e 1 são de links') && !F.dialogos.length, 'volta só as que faltam, sem trocar as outras');
  ok(!F.errs.length, 'sem erros: ' + JSON.stringify(F.errs.slice(0, 3)));

  // ── ensaio ───────────────────────────────────────────────────────────────
  let st = 503;
  const E = await abrir(comEstado({ config: cfg }), 390, () => st === 200 ? [200, { iniciado: true }] : [st, { detail: 'Falta o projeto de teste no servidor (ENSAIO_FIREBASE_URL e ENSAIO_FIREBASE_SECRET).' }]);
  ok((await E.p.textContent('#ac-ensaio')).includes('Nenhum ensaio feito ainda'), 'sem ensaio: diz que nunca foi feito');
  await E.p.click('#bk-ensaio'); await E.p.waitForTimeout(200);
  ok((await E.p.textContent('#bk-msg')).includes('ENSAIO_FIREBASE_URL') && !(await E.p.isDisabled('#bk-ensaio')), 'sem projeto de teste: explica o que falta');
  st = 200;
  const por = (v) => E.p.evaluate((x) => { window.__FAKE.setAt('seguranca/backup/ensaio', x); }, v);
  await por({ rodando: true, em: agora });
  await E.p.click('#bk-ensaio'); await E.p.waitForTimeout(1500);
  ok((await E.p.textContent('#ac-ensaio')).includes('em andamento') && await E.p.isDisabled('#bk-ensaio'), 'rodando: mostra e trava o botão');
  await por({ ok: true, em: agora, empresas: 3, pedidos: 6000, links_motorista: 300, fotos: 10, segundos: { total: 13.1 } });
  await E.p.waitForTimeout(3500);
  const en = await E.p.textContent('#ac-ensaio');
  ok(en.includes('Restaurou igual ao original em 13,1 s') && en.includes('3 empresas, 6000 pedidos') && !(await E.p.isDisabled('#bk-ensaio')), 'terminou: aparece sozinho, com a duração: ' + en);
  await por({ ok: false, em: agora, erro: 'O projeto de teste já tem dados.' }); await E.p.evaluate(() => irParaPagina('acessos')); await E.p.waitForTimeout(400);
  ok((await E.p.textContent('#ac-ensaio')).includes('O ensaio reprovou') && (await E.p.textContent('#ac-ensaio')).includes('já tem dados'), 'reprovado: diz por quê');
  await por({ rodando: true, em: agora - 40 * 60e3 }); await E.p.evaluate(() => irParaPagina('acessos')); await E.p.waitForTimeout(400);
  ok((await E.p.textContent('#ac-ensaio')).includes('não terminou') && !(await E.p.isDisabled('#bk-ensaio')), 'servidor reiniciou no meio: não fica travado');
  await E.p.screenshot({ path: 'ensaio-390.png', fullPage: true });
  ok(!E.errs.length, 'sem erros: ' + JSON.stringify(E.errs.slice(0, 3)));

  await b.close();
  fs.rmSync(pasta, { recursive: true, force: true });
  console.log(falhas ? `${falhas} FALHA(S)` : 'Tudo certo');
  process.exit(falhas ? 1 : 0);
})();
