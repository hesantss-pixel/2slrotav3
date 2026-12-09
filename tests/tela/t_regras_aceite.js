// Regras do banco para o aceite do contrato e do termo, o registro de acesso e a ciência do
// motorista (09/12/2026). Usa o avaliador simplificado de regras.js.
const { pode } = require('./regras');
let falhas = 0;
const ok = (c, m) => { if (!c) falhas++; console.log((c ? 'OK   ' : 'FALHA ') + m); };

const now = Date.now();
const ADMIN = { uid: 'PGblgW7V26SJ6W8UYPFj3dqlDGm2' }, ANA = { uid: 'uid-ana' }, BIA = { uid: 'uid-bia' }, VIS = { uid: 'uid-vis' };
const TOKEN = 'AbCdEfGhIjKlMnOpQrStUv', VENCIDO = 'ZyXwVuTsRqPoNmLkJiHgFe';
const H = 'a'.repeat(64);
const banco = {
  acesso: { [ADMIN.uid]: true, 'uid-ana': true, 'uid-bia': true, 'uid-vis': 'demo' },
  membros: { [ADMIN.uid]: 'principal', 'uid-ana': 'emp1', 'uid-bia': 'emp2' },
  demos: { 'uid-vis': { expira: now + 864e5 } },
  empresas: { emp1: { info: { nome: 'Emp 1' }, aceite_contrato: { '0-9': { uid: 'uid-ana', versao: '0.9', hash: H, em: now - 1e6, registro: 'contrato_0-9' } } }, emp2: {} },
  aceites: { 'uid-ana': { 'usuario_0-9': { doc: 'usuario', versao: '0.9', hash: H, em: now - 1e6 } } },
  entregador: {
    [TOKEN]: { eid: 'emp1', expira: now + 3600e3, paradas: [{ nf: '1' }] },
    [VENCIDO]: { eid: 'emp1', expira: now - 1000, paradas: [{ nf: '1' }] },
  },
};
const W = (caminho, valor, auth = null) => pode('write', banco, caminho, valor, { auth, now });
const R = (caminho, auth = null) => pode('read', banco, caminho, undefined, { auth, now });
const reg = (doc, extra = {}) => ({ doc, versao: '1.0', hash: H, em: now, ua: 'Mozilla/5.0', eid: 'emp1', ...extra });

// ── aceite do usuário ─────────────────────────────────────────────────────
ok(W('aceites/uid-ana/usuario_1-0', reg('usuario', { responsavel: true }), ANA), 'usuário grava o próprio aceite do termo');
ok(W('aceites/uid-ana/contrato_1-0', reg('contrato', { empresa: 'Emp 1' }), ANA), 'e o do contrato');
ok(!W('aceites/uid-bia/usuario_1-0', reg('usuario'), ANA), 'não grava aceite em nome de outra pessoa');
ok(!W('aceites/uid-ana/usuario_1-0', reg('usuario'), null), 'sem login não grava');
ok(!W('aceites/uid-ana/usuario_0-9', reg('usuario', { versao: '0.9' }), ANA), 'aceite já gravado não pode ser trocado');
ok(!W('aceites/uid-ana/usuario_0-9', null, ANA), 'nem apagado');
ok(!W('aceites/uid-ana/usuario_1-0', reg('usuario', { em: now - 3600e3 }), ANA), 'a hora tem de ser a do servidor (não a do celular)');
ok(!W('aceites/uid-ana/usuario_1-0', reg('contrato'), ANA), 'a chave tem de bater com o documento');
ok(!W('aceites/uid-ana/outro_1-0', reg('usuario'), ANA), 'só termo e contrato');
ok(!W('aceites/uid-ana/usuario_1-0', reg('usuario', { ip: '1.2.3.4' }), ANA), 'o IP não vem do navegador (quem grava é o servidor)');
ok(!W('aceites/uid-ana/usuario_1-0', reg('usuario', { hash: 'abc' }), ANA), 'hash precisa ser SHA-256');
ok(W('aceites/uid-vis/usuario_1-0', reg('usuario', { eid: 'demo_uid-vis' }), VIS), 'conta de demonstração aceita o termo de uso');
ok(R('aceites/uid-ana', ANA) && !R('aceites/uid-ana', BIA), 'cada um lê só os próprios aceites');
ok(R('aceites', ADMIN) && !R('aceites', ANA), 'o administrador lê todos');

// ── contrato aceito em nome da empresa ────────────────────────────────────
const ce = (extra = {}) => ({ uid: 'uid-ana', email: 'ana@t.com.br', versao: '1.0', hash: H, em: now, registro: 'contrato_1-0', ...extra });
ok(W('empresas/emp1/aceite_contrato/1-0', ce(), ANA), 'membro da empresa grava o aceite do contrato da empresa');
ok(!W('empresas/emp2/aceite_contrato/1-0', ce(), ANA), 'não grava em outra empresa');
ok(!W('empresas/emp1/aceite_contrato/1-0', ce({ uid: 'uid-bia' }), ANA), 'o aceite leva o uid de quem aceitou');
ok(!W('empresas/emp1/aceite_contrato/0-9', ce({ versao: '0.9', registro: 'contrato_0-9' }), ANA), 'aceite da empresa não é trocado');
ok(!W('empresas/emp1/aceite_contrato/1-0', ce({ em: now + 3600e3 }), ANA), 'hora tem de ser a do servidor');
ok(!W('empresas/demo_uid-vis/aceite_contrato/1-0', ce({ uid: 'uid-vis' }), VIS), 'conta de demonstração não aceita contrato');
ok(R('empresas/emp1/aceite_contrato', ANA), 'membros da empresa veem se o contrato foi aceito');

// ── registro de acesso: só o servidor ─────────────────────────────────────
ok(!W('registros_acesso/2026-12/x', { uid: 'uid-ana', ip: '1.1.1.1' }, ANA), 'ninguém grava registro de acesso pela tela');
ok(!R('registros_acesso', ANA) && R('registros_acesso', ADMIN), 'só o administrador lê os registros de acesso');

// ── ciência do motorista ──────────────────────────────────────────────────
ok(W(`entregador/${TOKEN}/ciencia`, { versao: '1.0', em: now }), 'motorista (sem login) registra que leu o aviso');
ok(!W(`entregador/${TOKEN}/ciencia`, { versao: '1.0', em: now - 3600e3 }), 'com a hora do servidor');
ok(!W(`entregador/${TOKEN}/ciencia`, { versao: '1.0', em: now, nome: 'x' }), 'sem campo a mais');
ok(!W(`entregador/${VENCIDO}/ciencia`, { versao: '1.0', em: now }), 'link vencido não grava');
const banco2 = JSON.parse(JSON.stringify(banco)); banco2.entregador[TOKEN].ciencia = { versao: '1.0', em: now - 1000 };
ok(!pode('write', banco2, `entregador/${TOKEN}/ciencia`, { versao: '1.0', em: now }, { auth: null, now }), 'ciência registrada não é trocada');

console.log(falhas ? `\n${falhas} FALHA(S)` : '\nTudo certo');
process.exit(falhas ? 1 : 0);
