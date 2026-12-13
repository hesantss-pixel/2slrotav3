// Regras do banco da senha provisória (senhas/<uid>) e dos alertas de segurança (seguranca/),
// de 12/12/2026. Usa o avaliador simplificado de regras.js.
const { pode } = require('./regras');
let falhas = 0;
const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };
const now = Date.now();
const ADMIN = { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2' }, ANA = { uid: 'uid-ana' }, BIA = { uid: 'uid-bia' };
const banco = {
  acesso: { [ADMIN.uid]: true, 'uid-ana': 'demo', 'uid-bia': true },
  senhas: { 'uid-ana': { provisoria: true, em: now - 1e6 }, 'uid-bia': { provisoria: false, em: now - 1e6 } },
  seguranca: { eventos: { '2026-12': { k: { tipo: 'ip_bloqueado', ip: '1.2.3.4', em: now } } }, aparelhos_admin: { x: { ua: 'a' } } },
};
const W = (c, v, auth = null) => pode('write', banco, c, v, { auth, now });
const R = (c, auth = null) => pode('read', banco, c, undefined, { auth, now });

ok(W('senhas/uid-novo', { provisoria: true, em: now }, ADMIN), 'administrador marca senha provisória ao criar o acesso');
ok(W('senhas/uid-bia', { provisoria: true, em: now }, ADMIN), 'e pede nova senha numa conta que já existe');
ok(W('senhas/uid-ana', { provisoria: false, em: now }, ANA), 'a pessoa marca a própria senha como própria depois de trocar');
ok(!W('senhas/uid-ana', { provisoria: true, em: now }, ANA), 'a pessoa não volta a própria senha para provisória');
ok(!W('senhas/uid-ana', null, ANA), 'nem apaga a marca (para fugir da troca)');
ok(!W('senhas/uid-bia', { provisoria: false, em: now }, ANA), 'ninguém mexe na marca de outra pessoa');
ok(!W('senhas/uid-ana', { provisoria: false, em: now }, null), 'sem login não grava');
ok(!W('senhas/uid-ana', { provisoria: false, em: now - 3600e3 }, ANA), 'a hora tem de ser a do servidor');
ok(!W('senhas/uid-ana', { provisoria: false, em: now, senha: 'x' }, ANA), 'só os campos conhecidos (a senha nunca vai para o banco)');
ok(!W('senhas/uid-ana', { provisoria: 'nao', em: now }, ADMIN), 'provisoria é verdadeiro ou falso');
ok(R('senhas/uid-ana', ANA) && !R('senhas/uid-bia', ANA), 'cada um lê só a própria marca');
ok(R('senhas', ADMIN) && !R('senhas', ANA), 'o administrador lê todas');
ok(R('seguranca/eventos', ADMIN) && R('seguranca', ADMIN), 'alertas de segurança: o administrador lê');
ok(!R('seguranca/eventos', ANA) && !R('seguranca/aparelhos_admin', BIA) && !R('seguranca', null), 'ninguém mais lê');
ok(!W('seguranca/eventos/2026-12/k2', { tipo: 'x', em: now }, ADMIN) && !W('seguranca/eventos', null, ADMIN), 'nem o administrador grava ou apaga pela tela (só o servidor)');
ok(!W('seguranca/aparelhos_admin/y', { ua: 'b' }, ANA), 'ninguém registra aparelho pela tela');
console.log(falhas ? `${falhas} FALHA(S)` : 'Tudo certo');
process.exit(falhas ? 1 : 0);
