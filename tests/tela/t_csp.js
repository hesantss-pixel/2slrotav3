// Política de segurança de conteúdo (CSP) e proteção contra a página ser aberta dentro de
// outro site (12/12/2026). Confere que tudo o que o sistema usa está liberado, que um site
// estranho é recusado, e que index.html e a rota do motorista não aparecem num quadro.
const { chromium } = require('playwright');
const { open } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const VIGIA = () => { window.__csp = []; document.addEventListener('securitypolicyviolation', (e) => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI)); };

// tenta cada tipo de carga e devolve as recusas da CSP que aconteceram
async function tentar(p, itens) {
  return p.evaluate(async (itens) => {
    window.__csp = [];
    for (const [tipo, url] of itens) {
      try {
        if (tipo === 'fetch') await fetch(url, { mode: 'no-cors' }).catch(() => {});
        else if (tipo === 'ws') { try { const w = new WebSocket(url); setTimeout(() => { try { w.close(); } catch (e) {} }, 50); } catch (e) { window.__csp.push('ws-exc ' + url); } }
        else if (tipo === 'script') { const s = document.createElement('script'); s.src = url; document.head.appendChild(s); }
        else if (tipo === 'img') { const i = new Image(); i.src = url; }
        else if (tipo === 'style') { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = url; document.head.appendChild(l); }
        else if (tipo === 'worker') { try { new Worker(url); } catch (e) { window.__csp.push('worker-exc ' + url); } }
      } catch (e) { /* rede fora: o que importa é a CSP */ }
    }
    await new Promise((r) => setTimeout(r, 600));
    return window.__csp.slice();
  }, itens);
}

(async () => {
  const b = await chromium.launch();
  // ── index.html ──
  const S = await open(b, 'index.html', 1280, 800, VIGIA);
  await S.p.route(/evil\.example\.com|www\.google\.com|gstatic\.com\/recaptcha|firebaseio\.com|firebasedatabase\.app|identitytoolkit|securetoken|www\.googleapis|apis\.google|cdnjs\.cloudflare\.com\/ajax\/libs\/pdf/, (r) => r.abort());
  const blobWorker = await S.p.evaluate(() => URL.createObjectURL(new Blob(['self.close()'], { type: 'text/javascript' })));
  const liberados = [
    ['fetch', 'https://rotainteligente2sl-production.up.railway.app/status'],
    ['fetch', 'https://slog-pedidos-default-rtdb.firebaseio.com/.json'],
    ['ws', 'wss://s-usc1a-nss-2001.firebaseio.com/.ws?v=5&ns=slog-pedidos-default-rtdb'],
    ['script', 'https://s-usc1a-nss-2001.firebaseio.com/.lp?start=t&ser=1&cb=1&v=5'],
    ['fetch', 'https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=x'],
    ['fetch', 'https://identitytoolkit.googleapis.com/v2/accounts/mfaEnrollment:start?key=x'],
    ['fetch', 'https://securetoken.googleapis.com/v1/token?key=x'],
    ['fetch', 'https://tile.googleapis.com/v1/createSession?key=x'],
    ['img', 'https://tile.googleapis.com/v1/2dtiles/1/1/1?session=x'],
    ['img', 'https://tile.openstreetmap.org/1/1/1.png'],
    ['img', 'https://developers.google.com/static/maps/documentation/images/google_on_non_white.png'],
    ['fetch', 'https://viacep.com.br/ws/07000000/json/'],
    ['fetch', 'https://nominatim.openstreetmap.org/search?q=x'],
    ['script', 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js'],
    ['script', 'https://cdn.sheetjs.com/xlsx-0.20.3/package/dist/xlsx.full.min.js'],
    ['script', 'https://www.gstatic.com/firebasejs/10.12.0/firebase-app.js'],
    ['style', 'https://fonts.googleapis.com/css2?family=Inter'],
    ['worker', blobWorker],
    ['fetch', 'legal/versoes.json'],
    // proteção contra robôs do Firebase (reCAPTCHA), pronta para quando for ligada no console
    ['script', 'https://www.google.com/recaptcha/enterprise.js?render=x'],
    ['script', 'https://www.gstatic.com/recaptcha/releases/x/recaptcha__pt_br.js'],
  ];
  const r1 = await tentar(S.p, liberados);
  ok(r1.length === 0, 'index.html: tudo o que o sistema usa passa pela CSP: ' + JSON.stringify(r1));
  const r2 = await tentar(S.p, [['fetch', 'https://evil.example.com/roubo'], ['script', 'https://evil.example.com/x.js'], ['script', 'https://www.google.com/outra-coisa.js']]);
  ok(r2.some((x) => /connect-src.*evil/.test(x)) && r2.some((x) => /script-src.*evil/.test(x)) && r2.some((x) => /script-src.*google\.com\/outra/.test(x)), 'index.html: conexão e script de um site estranho são recusados: ' + JSON.stringify(r2));
  ok(await S.p.evaluate(() => getComputedStyle(document.documentElement).display !== 'none' && !document.getElementById('anti-quadro')), 'index.html aberta direto: aparece normalmente');
  const recusas = S.errs.filter((e) => /Content Security Policy/i.test(e) && !/evil\.example|outra-coisa/.test(e));
  ok(!recusas.length, 'index.html: nenhuma recusa da CSP no carregamento do sistema: ' + JSON.stringify(recusas.slice(0, 3)));

  // eval/new Function: conferido por um <script> posto no fim do <head>, antes de qualquer
  // evaluate do teste (o Playwright libera o eval na página depois do primeiro evaluate)
  const EV = await open(b, 'index.html', 1280, 800, null, false, null, async (ctx) => {
    await ctx.route(/127\.0\.0\.1:8771\/index\.html/, async (r) => {
      const resp = await r.fetch(); let html = await resp.text();
      html = html.replace('</head>', '<script>try{ new Function("return 1")(); document.documentElement.setAttribute("data-eval","passou"); }catch(e){ document.documentElement.setAttribute("data-eval","recusado"); }</script></head>');
      r.fulfill({ response: resp, body: html });
    });
  });
  ok((await EV.p.getAttribute('html', 'data-eval')) === 'recusado', 'index.html: eval/new Function recusado (só os scripts da própria página rodam)');

  // index.html dentro de um quadro de outro site
  const Q = await open(b, 'index.html', 1280, 800);
  await Q.p.goto('http://localhost:8771/legal/index.html');   // outra origem (localhost ≠ 127.0.0.1)
  await Q.p.evaluate(() => { document.body.innerHTML = '<iframe id="q" src="http://127.0.0.1:8771/index.html" width="800" height="600"></iframe>'; });
  await Q.p.waitForTimeout(1500);
  const quadro = Q.p.frames().find((f) => f !== Q.p.mainFrame() && /127\.0\.0\.1:8771\/index\.html/.test(f.url()));
  const escondido = quadro ? await quadro.evaluate(() => getComputedStyle(document.documentElement).display === 'none') : false;
  const topoFoi = /127\.0\.0\.1:8771\/index\.html/.test(Q.p.url());
  ok(escondido || topoFoi, 'index.html dentro de outro site: fica escondida (ou toma a janela inteira) — ' + JSON.stringify({ escondido, topoFoi }));

  // ── motorista.html ──
  const M = await open(b, 'motorista.html#demo', 390, 844, VIGIA);
  await M.p.route(/evil\.example\.com|firebaseio\.com/, (r) => r.abort());
  const rm = await tentar(M.p, [['fetch', 'https://slog-pedidos-default-rtdb.firebaseio.com/.json'], ['ws', 'wss://s-usc1a-nss-2001.firebaseio.com/.ws?v=5'],
    ['script', 'https://www.gstatic.com/firebasejs/10.12.0/firebase-database.js'], ['style', 'https://fonts.googleapis.com/css2?family=Inter'], ['img', 'https://maps.googleapis.com/x.png']]);
  ok(rm.length === 0, 'motorista.html: o que a tela do motorista usa passa pela CSP: ' + JSON.stringify(rm));
  const rm2 = await tentar(M.p, [['fetch', 'https://evil.example.com/rastro']]);
  ok(rm2.some((x) => /connect-src.*evil/.test(x)), 'motorista.html: mandar dados para um site estranho é recusado');

  const MQ = await open(b, 'motorista.html#demo', 390, 844);
  await MQ.p.goto('http://localhost:8771/legal/index.html');
  await MQ.p.evaluate(() => { document.body.innerHTML = '<iframe src="http://127.0.0.1:8771/motorista.html#demo" width="390" height="700"></iframe><iframe src="http://127.0.0.1:8771/motorista.html#tokenDeVerdade1234567890abcdef" width="390" height="700"></iframe>'; });
  await MQ.p.waitForTimeout(1500);
  const fDemo = MQ.p.frames().find((f) => /#demo$/.test(f.url()));
  const fReal = MQ.p.frames().find((f) => /#tokenDeVerdade/.test(f.url()));
  ok(fDemo && await fDemo.evaluate(() => getComputedStyle(document.documentElement).display !== 'none'), 'rota de exemplo (#demo) continua aparecendo dentro da página de vendas');
  const realEsc = fReal ? await fReal.evaluate(() => getComputedStyle(document.documentElement).display === 'none') : false;
  ok(realEsc || /tokenDeVerdade/.test(MQ.p.url()), 'rota de verdade dentro de outro site: fica escondida');
  await b.close();
  console.log(falhas ? `${falhas} FALHA(S)` : 'Tudo certo');
  process.exit(falhas ? 1 : 0);
})();
