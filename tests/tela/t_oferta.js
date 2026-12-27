const { chromium } = require('playwright');
const { open } = require('./harness');
let falhas = 0; const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const seed = (uid) => { window.__FAKE = { user: { uid, email: 'x@y.com', getIdToken: async () => 'T' },
  db: { acesso: { [uid]: true }, membros: { [uid]: uid === 'PGblgW7V26SJ6W8UYPFj3dqlDGm2' ? 'principal' : 'emp1' }, empresas: { emp1: { config: { deposito: { nome: 'CD', lat: -23.42, lng: -46.38 } } }, principal: { config: { deposito: { nome: 'CD', lat: -23.42, lng: -46.38 } } } } } }; };
(async () => {
  const b = await chromium.launch();
  for (const [W, H, mob] of [[1440, 900, false], [390, 844, true], [320, 640, true]]) {
    const { ctx, p, errs } = await open(b, 'index.html', W, H, seed, mob, 'uid-ana');
    await p.evaluate(() => window.irParaPagina('mapa')); await p.waitForTimeout(600);
    // 19/11/2026: a oferta de rastreador saiu do sistema (cliente que já tem rastreador estranhava)
    ok(!(await p.$('#rastr-oferta')) && !/rastreador 4G/.test(await p.textContent('#page-mapa')), `${W}px: a página Mapa não oferece rastreador`);
    const sw = await p.evaluate(() => document.documentElement.scrollWidth);
    ok(sw <= W, `${W}px: sem rolagem lateral (${sw})`);
    ok(!errs.length, 'sem erros: ' + JSON.stringify(errs.slice(0, 2)));
    await ctx.close();
  }
  // página de vendas
  for (const [W, H, mob] of [[1440, 900, false], [390, 844, true], [320, 640, true]]) {
    const ctx = await b.newContext({ viewport: { width: W, height: H }, isMobile: mob, hasTouch: mob, deviceScaleFactor: mob ? 2 : 1 });
    await ctx.route(/fonts\.googleapis|fonts\.gstatic|tile|basemaps|cartocdn|unpkg|jsdelivr|cdnjs/, (r) => r.abort());
    const p = await ctx.newPage(); const errs = [];
    p.on('pageerror', (e) => errs.push(e.message));
    await p.goto('http://127.0.0.1:8772/', { waitUntil: 'load' }); await p.waitForTimeout(800);
    // v9 (27/12/2026): só o sistema, R$ 45,90 por veículo e 15 dias de teste
    const sw = await p.evaluate(() => document.documentElement.scrollWidth);
    ok(sw <= W, `site ${W}px: sem rolagem lateral (${sw})`);
    const fonte = await p.evaluate(async () => (await (await fetch('index.html')).text()) + (await (await fetch('js/main.js')).text()));
    const texto = await p.evaluate(() => document.body.textContent + ' ' + [...document.querySelectorAll('meta[content],[alt],[aria-label]')].map((e) => [e.content, e.alt, e.getAttribute('aria-label')].join(' ')).join(' '));
    for (const [re, nome] of [[/rastre/i, 'rastreador ou rastreamento'], [/\b4G\b/i, '4G'], [/anatel/i, 'Anatel'], [/\bchip\b/i, 'chip'], [/instala(ção|mos|do por)/i, 'instalação'], [/R\$\s*197|"197"/, 'R$ 197'],
      [/30 dias/, '30 dias'], [/por escrito/i, '"por escrito"'], [/3 a 30/, '"3 a 30"'], [/valor exato|primeira conversa/i, 'valor só na conversa'], [/identidade visual|cores e (o )?logo/i, 'marca própria'], [/✨|robot/i, 'brilho ou robô'], [/opção 081/i, 'opção 081'], [/jornada de (até )?8 h/i, 'jornada de 8 h'], [/pode errar|experimental/i, '"pode errar"']])
      ok(!re.test(fonte) && !re.test(texto), `site ${W}px: sem ${nome}`);
    const precos = (await p.evaluate(() => document.querySelector('main').textContent)).replace(/\s+/g, ' ').match(/R\$ ?[\d.,]*\d[^.;]{0,40}/g) || [];
    const tabela = await p.$$eval('.preco__tabela tbody tr', (x) => x.map((r) => [parseInt(r.cells[0].textContent, 10), parseFloat(r.cells[1].textContent.replace(/[^\d,]/g, '').replace(',', '.'))]));
    ok(tabela.length === 3 && tabela.every(([n, v]) => Math.abs(n * 45.9 - v) < 0.005), `site ${W}px: exemplos batem com 45,90 × veículos (${JSON.stringify(tabela)})`);
    ok(precos.length >= 6, `site ${W}px: ${precos.length} preços na página`);
    const wa = await p.$$eval('a[href*="wa.me"]', (x) => x.map((e) => e.href));
    ok(wa.length > 5 && wa.every((u) => u.startsWith('https://wa.me/5511918506103')), `site ${W}px: ${wa.length} links de WhatsApp no número certo`);
    ok(/Henrique/.test(await p.textContent('#quem-faz')) && await p.$eval('.quem__foto', async (i) => { i.loading = 'eager'; await i.decode(); return i.naturalWidth > 800; }), `site ${W}px: quem faz, com foto`);
    // cada botão abre a janela certa e a mensagem do WhatsApp diz o que o botão prometeu
    await p.evaluate(() => { window.__url = ''; window.open = (u) => { window.__url = u; return { opener: null }; }; });
    for (const [sel, titulo, frase] of [['.hero__acoes .btn--ouro', 'Ver com as notas da minha empresa', 'com as notas de um dia'], ['.fundador .btn', 'Quero os 15 dias de teste', '15 dias de teste do ROTAV3 como Cliente Fundador']]) {
      await p.click(sel); await p.waitForTimeout(250);
      ok((await p.textContent('#agendar-titulo')).trim() === titulo, `site ${W}px: botão abre "${titulo}"`);
      await p.fill('#modal-agendar [name=nome]', 'Teste'); await p.fill('#modal-agendar [name=empresa]', 'Empresa Exemplo');
      await p.check('#modal-agendar [name=frota][value="até 5"]', { force: true }); await p.click('#modal-agendar [type=submit]');
      const u = decodeURIComponent(await p.evaluate(() => window.__url));
      ok(u.includes('5511918506103') && u.includes(frase) && u.includes('Temos até 5 veículos'), `site ${W}px: mensagem coerente (${u.split('text=')[1]})`);
      await p.keyboard.press('Escape'); await p.waitForTimeout(150);
    }
    await p.click('.hero__acoes .btn--linha'); await p.waitForTimeout(250);
    ok(await p.isVisible('#modal-acesso'), `site ${W}px: botão secundário abre o pedido de acesso`);
    await p.keyboard.press('Escape');
    // âncoras internas existem
    const soltas = await p.$$eval('a[href^="#"]', (x) => x.map((e) => e.getAttribute('href')).filter((h) => h.length > 1 && !document.querySelector(h)));
    ok(!soltas.length, `site ${W}px: todos os links internos têm destino ${soltas}`);
    ok(!errs.length, 'site sem erros: ' + JSON.stringify(errs.slice(0, 2)));
    await ctx.close();
  }
  console.log(falhas ? falhas + ' FALHA(S)' : 'TUDO OK'); await b.close();
})();
