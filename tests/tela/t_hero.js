const { chromium } = require('playwright');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
(async () => {
  const b = await chromium.launch();
  for (const [W, H, mob] of [[1440, 900, false], [1100, 800, false], [820, 1100, true], [390, 844, true], [360, 740, true], [320, 640, true]]) {
    const ctx = await b.newContext({ viewport: { width: W, height: H }, isMobile: mob, hasTouch: mob, deviceScaleFactor: mob ? 2 : 1 });
    await ctx.route(/fonts\.googleapis|fonts\.gstatic|tile|basemaps|cartocdn|unpkg|jsdelivr|cdnjs/, (r) => r.abort());
    const p = await ctx.newPage(); const errs = [];
    p.on('pageerror', (e) => errs.push(e.message));
    await p.goto('http://127.0.0.1:8772/', { waitUntil: 'load' }); await p.waitForTimeout(900);
    // v9 (27/12/2026): um botão principal, um secundário e o preço com unidade no topo
    const bts = await p.$$eval('.hero__acoes .btn', (x) => x.map((e) => [e.textContent.trim().replace(/\s+/g, ' '), e.className.includes('btn--ouro'), e.dataset.abrir]));
    ok(bts.length === 2 && bts[0][1] && !bts[1][1] && bts[0][2] === 'agendar' && bts[1][2] === 'acesso', `${W}px: um botão principal e um secundário (${bts.map((b) => b[0]).join(' / ')})`);
    ok(/a partir de três veículos/.test(await p.textContent('.hero__texto')), `${W}px: diz para quem é`);
    ok(/R\$\s45,90 por veículo por mês/.test(await p.textContent('.hero__nota')), `${W}px: preço com unidade no topo`);
    ok(await p.isVisible('.dor'), `${W}px: a dor da rota na planilha está na página`);
    const sw = await p.evaluate(() => document.documentElement.scrollWidth);
    ok(sw <= W, `${W}px: sem rolagem lateral (${sw})`);
    await p.screenshot({ path: `../notas/hero-${W}.png`, fullPage: false });
    await p.click('.hero__nota a');
    await p.evaluate(async () => { let last = -1, igual = 0; for (let i = 0; i < 60 && igual < 8; i++) { await new Promise((r) => setTimeout(r, 200)); if (scrollY === last) igual++; else { igual = 0; last = scrollY; } } });
    const alvo = await p.evaluate(() => { const s = document.getElementById('precos').getBoundingClientRect(); return Math.round(s.top); });
    ok(Math.abs(alvo) < 200, `${W}px: toque no preço leva à seção de preço (topo a ${alvo} px)`);
    ok(!errs.length, 'sem erros: ' + JSON.stringify(errs.slice(0, 2)));
    await ctx.close();
  }
  console.log(falhas ? falhas + ' FALHA(S)' : 'TUDO OK'); await b.close();
})();
