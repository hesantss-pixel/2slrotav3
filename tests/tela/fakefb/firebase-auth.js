// Firebase Auth simulado (só para testes locais)
const F = (window.__FAKE = window.__FAKE || {});
F.accounts = F.accounts || { 'henrique@rotav3.com.br': 'senha123' };
F.authCbs = F.authCbs || [];
// O uid de verdade do Firebase é só letras e números. Aqui ele sai do e-mail, então os
// sinais (o ponto de "demo.abc123@…") são tirados: com ponto, o caminho acesso/<uid>
// seria recusado pelo banco, e isso seria um defeito do simulado, não do sistema.
const mkUser = (email) => ({ uid: 'uid-' + email.split('@')[0].replace(/[^A-Za-z0-9_-]/g, ''), email, displayName: null, emailVerified: (F.verificados || []).includes(email), getIdToken: async () => 'token-' + email });
const erro = (code) => Object.assign(new Error(code), { code });
const AUTH = { fake: true, get currentUser() { return F.user || null; } };
const OUTRAS = {};
export function getAuth(app) {
  if (app && app.name && app.name !== '[DEFAULT]') return (OUTRAS[app.name] = OUTRAS[app.name] || { fake: true, secundaria: app.name, currentUser: null });
  return AUTH;
}
export const inMemoryPersistence = 'memory';
export async function createUserWithEmailAndPassword(auth, email, pw) {
  await new Promise((r) => setTimeout(r, 30));
  if (email in F.accounts) throw Object.assign(new Error('auth/email-already-in-use'), { code: 'auth/email-already-in-use' });
  if (!pw || pw.length < 6) throw Object.assign(new Error('auth/weak-password'), { code: 'auth/weak-password' });
  F.accounts[email] = pw;
  const u = mkUser(email);
  F.criados = (F.criados || []).concat([{ email, pw, uid: u.uid, auth: auth.secundaria || 'principal' }]);
  if (auth === AUTH) { F.user = u; notify(); } else auth.currentUser = u;
  return { user: u };
}
export const browserLocalPersistence = 'local';
export async function setPersistence() {}
export function onAuthStateChanged(auth, cb) { F.authCbs.push(cb); setTimeout(() => cb(F.user || null), 10); return () => {}; }
function notify() { for (const cb of F.authCbs) cb(F.user || null); }
export async function signInWithEmailAndPassword(auth, email, pw) {
  await new Promise((r) => setTimeout(r, 50));
  if (!(email in F.accounts)) throw Object.assign(new Error('auth/invalid-credential'), { code: 'auth/invalid-credential' });
  if (F.accounts[email] !== pw) throw Object.assign(new Error('auth/invalid-credential'), { code: 'auth/invalid-credential' });
  // conta com duas etapas: o Firebase não entra com a senha só, pede o código
  if (((F.mfa || {})[email] || []).length) throw Object.assign(erro('auth/multi-factor-auth-required'), { _email: email });
  F.user = mkUser(email); notify(); return { user: F.user };
}
// ── senha e e-mail ──
export async function updatePassword(user, pw) {
  await new Promise((r) => setTimeout(r, 30));
  if (F.exigeLoginRecente) throw erro('auth/requires-recent-login');
  if (!pw || pw.length < 6) throw erro('auth/weak-password');
  F.accounts[user.email] = pw;
  F.senhasTrocadas = (F.senhasTrocadas || []).concat([user.email]);
}
export const EmailAuthProvider = { credential: (email, password) => ({ email, password, providerId: 'password' }) };
export async function reauthenticateWithCredential(user, cred) {
  await new Promise((r) => setTimeout(r, 20));
  if (F.accounts[cred.email] !== cred.password) throw erro('auth/invalid-credential');
  F.reautenticou = (F.reautenticou || 0) + 1;
  return { user };
}
export async function sendEmailVerification(user) { F.verificacaoEnviada = (F.verificacaoEnviada || 0) + 1; }
export async function reload(user) { if ((F.verificados || []).includes(user.email)) user.emailVerified = true; }
// ── duas etapas (TOTP) ──
// F.totpLigado: o projeto tem o TOTP ligado; F.codigoCerto: o código que o "aplicativo" mostra agora
export function multiFactor(user) {
  return {
    get enrolledFactors() { return (F.mfa || {})[user.email] || []; },
    async getSession() { return { user }; },
    async enroll(assertion, nome) {
      await new Promise((r) => setTimeout(r, 20));
      if (assertion.code !== F.codigoCerto) throw erro('auth/invalid-verification-code');
      F.mfa = F.mfa || {};
      F.mfa[user.email] = [{ uid: 'fator-1', factorId: 'totp', displayName: nome, enrollmentTime: new Date().toUTCString() }];
    },
  };
}
export const TotpMultiFactorGenerator = {
  FACTOR_ID: 'totp',
  async generateSecret(sessao) {
    if (!F.totpLigado) throw erro('auth/operation-not-allowed');
    if (!sessao.user.emailVerified) throw erro('auth/unverified-email');
    const k = 'JBSWY3DPEHPK3PXP';
    return { secretKey: k, generateQrCodeUrl: (conta, emissor) => `otpauth://totp/${encodeURIComponent(emissor)}:${encodeURIComponent(conta)}?secret=${k}&issuer=${encodeURIComponent(emissor)}&algorithm=SHA1&digits=6&period=30` };
  },
  assertionForEnrollment(segredo, code) { return { code }; },
  assertionForSignIn(uid, code) { return { uid, code }; },
};
export function getMultiFactorResolver(auth, err) {
  const email = err._email;
  return {
    hints: (F.mfa || {})[email] || [],
    async resolveSignIn(assertion) {
      await new Promise((r) => setTimeout(r, 20));
      if (assertion.code !== F.codigoCerto) throw erro('auth/invalid-verification-code');
      F.user = mkUser(email); F.user.segundaEtapa = true; notify(); return { user: F.user };
    },
  };
}
export async function signOut(auth) { if (auth && auth.secundaria) { auth.currentUser = null; return; } F.user = null; notify(); }
export async function sendPasswordResetEmail(auth, email) { F.resetSent = email; }
