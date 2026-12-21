// Devnet escrow client. Builds the program's transactions locally; the wallet shows them and the user approves each one.
// AXENQO never holds keys, never signs for the user and never retries a payment on its own.
import { api } from './api.js';
import { store } from './store.js';

const alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
const SYSTEM = '11111111111111111111111111111111', CLOCK = 'SysvarC1ock11111111111111111111111111111111';
// The network always comes from the server (one network per deployment). Mainnet uses the public endpoint only for read-only
// vault checks, relayed by the AXENQO server (the endpoint key stays on the server); every transaction is still built, shown and signed in the wallet.
const net = () => store.config.network === 'mainnet' ? 'mainnet' : 'devnet';
const NAME = () => net() === 'mainnet' ? 'Mainnet' : 'Devnet';
const RPC_URLS = { devnet: 'https://api.devnet.solana.com', mainnet: '/api/rpc' };
export function base58(bytes) { let n = 0n, out = ''; for (const b of bytes) n = n * 256n + BigInt(b); while (n) { out = alphabet[Number(n % 58n)] + out; n /= 58n; } for (const b of bytes) { if (b) break; out = '1' + out; } return out; }
function publicBytes(s) { let n = 0n; for (const c of s) { const v = alphabet.indexOf(c); if (v < 0) throw Error('Invalid public address'); n = n * 58n + BigInt(v); } const b = []; while (n) { b.unshift(Number(n % 256n)); n /= 256n; } for (const c of s) { if (c !== '1') break; b.unshift(0); } if (b.length !== 32) throw Error('Invalid public address length'); return Uint8Array.from(b); }
const join = (...parts) => Uint8Array.from(parts.flatMap(p => Array.from(p)));
function le(value, size) { let n = BigInt(value); return Uint8Array.from({ length: size }, () => { const b = Number(n % 256n); n /= 256n; return b; }); }
const encodeText = s => new TextEncoder().encode(s);

// Wallet Standard registry: wallets announce themselves through window events.
const registered = new Set();
const walletApi = { register(...wallets) { wallets.forEach(w => registered.add(w)); return () => wallets.forEach(w => registered.delete(w)); } };
window.addEventListener('wallet-standard:register-wallet', e => e.detail(walletApi));
window.dispatchEvent(new CustomEvent('wallet-standard:app-ready', { detail: walletApi }));

async function rpc(method, params) {
  const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 10000);
  try {
    const relay = net() === 'mainnet';
    const r = await fetch(RPC_URLS[net()], { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(relay ? { method, params } : { jsonrpc: '2.0', id: 1, method, params }), signal: ctl.signal });
    if (!r.ok) throw Error();
    const j = await r.json();
    if (j.error) throw Error(j.error.message || j.error);
    return j.result;
  } catch (e) {
    throw Error(e.name === 'AbortError' ? `${NAME()} RPC timed out. Nothing was sent. Try again in a moment.` : `${NAME()} RPC is unavailable. Nothing was sent. Try again shortly.`);
  } finally { clearTimeout(timer); }
}

export async function taskSeed(id) { const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', encodeText(id))); return encodeText(Array.from(hash.slice(0, 16), b => b.toString(16).padStart(2, '0')).join('')); }
export const vaultFor = async (task, program) => base58(new Uint8Array(await crypto.subtle.digest('SHA-256', join(publicBytes(task.buyer), await taskSeed(task.id), publicBytes(program)))));
export const quote = () => api.get('escrow/quote');
const cluster = () => net() === 'mainnet' ? '' : '?cluster=devnet';
export const explorerTx = sig => `https://explorer.solana.com/tx/${sig}${cluster()}`;
export const explorerAddr = a => `https://explorer.solana.com/address/${a}${cluster()}`;

function findWallet() {
  const w = [...registered].find(w => w.accounts.some(a => a.address === store.wallet) && w.features['solana:signAndSendTransaction']);
  if (!w) throw Error(`Reconnect Phantom on Solana ${net()}, then try again. Nothing was sent.`);
  return w;
}

// action: 'fund' | 'release' | 'refund'. onStage receives { stage, signature? } so the UI can show every state.
export async function execute(task, action, onStage) {
  const program = store.config.program;
  const buyer = task.buyer, seller = task.publisher;
  if (!program || !seller || buyer === seller) throw Error(`Escrow needs a deployed ${net()} program and two different wallets.`);
  onStage({ stage: 'checking' });
  const wallet = findWallet(), actor = store.wallet;
  const account = wallet.accounts.find(a => a.address === actor);
  const seed = await taskSeed(task.id), vault = await vaultFor(task, program);
  const info = (await rpc('getAccountInfo', [vault, { encoding: 'base64', commitment: 'confirmed' }])).value;
  const funding = action === 'fund';
  if (funding && info) throw Error(`This task already has a vault on ${net()}. Use "I already sent a transaction" to link it, or refresh the status.`);
  if (!funding && (!info || info.owner !== program)) throw Error(`No active vault was found on ${net()} for this task.`);
  if (!funding) {
    const data = atob(info.data[0]);
    if (data.length !== 73 || base58(Uint8Array.from(data.slice(1, 33), c => c.charCodeAt(0))) !== buyer || base58(Uint8Array.from(data.slice(33, 65), c => c.charCodeAt(0))) !== seller) throw Error('The vault does not match this task. Nothing was sent.');
    if (data.charCodeAt(0) !== 1) throw Error('This vault is already settled.');
  }
  if (funding && actor !== buyer) throw Error('Only the buyer can fund a task.');
  const destination = action === 'release' ? seller : buyer;
  const keys = [actor, vault], instructions = [];
  if (funding) {
    keys.push(seller, SYSTEM, program);
    const rent = await rpc('getMinimumBalanceForRentExemption', [73]);
    instructions.push([3, [0, 1], join(le(3, 4), publicBytes(buyer), le(seed.length, 8), seed, le(store.config.price_lamports + rent, 8), le(73, 8), publicBytes(program))], [4, [1, 0, 2], join([0], seed)]);
  } else {
    if (destination !== actor) keys.push(destination);
    keys.push(program);
    instructions.push([keys.length - 1, [1, 0, keys.indexOf(destination)], [action === 'release' ? 1 : 2]]);
  }
  keys.push(CLOCK);
  instructions[instructions.length - 1][1].push(keys.length - 1);
  const latest = await rpc('getLatestBlockhash', [{ commitment: 'confirmed' }]);
  const compiled = instructions.map(([programIndex, indices, data]) => join([programIndex, indices.length], indices, [data.length], data));
  const message = join([1, 0, funding ? 4 : 2, keys.length], ...keys.map(publicBytes), publicBytes(latest.value.blockhash), [compiled.length], ...compiled);
  onStage({ stage: 'awaiting_signature' });
  let signed;
  try {
    signed = await wallet.features['solana:signAndSendTransaction'].signAndSendTransaction({ account, chain: `solana:${net()}`, transaction: join([1], new Uint8Array(64), message) });
  } catch (e) {
    if (e?.code === 4001 || /reject|denied|declin|cancel/i.test(e?.message || '')) throw Error('You declined the request in your wallet. Nothing was sent and nothing was charged.');
    throw Error(`The wallet could not send the transaction. Nothing is confirmed. Check your ${net()} balance and try again.`);
  }
  const signature = base58(signed[0].signature);
  onStage({ stage: 'submitted', signature });
  await report(task.id, action, signature);
  return signature;
}

// The signature is registered with the server, which verifies the chain itself. A failed report is retried (never the payment).
export async function report(taskId, kind, signature) {
  const key = 'axenqo.pending.' + taskId;
  localStorage.setItem(key, JSON.stringify({ kind, signature }));
  let lastError;
  for (let i = 0; i < 3; i++) {
    try { await api.post(`tasks/${taskId}/payments`, { kind, signature }); localStorage.removeItem(key); return; }
    catch (e) { lastError = e; if (e.status && e.status < 500) break; await new Promise(r => setTimeout(r, 1200)); }
  }
  throw lastError;
}
export async function resumePending(taskId) {
  const raw = localStorage.getItem('axenqo.pending.' + taskId);
  if (!raw) return;
  const { kind, signature } = JSON.parse(raw);
  try { await report(taskId, kind, signature); } catch { /* shown by the payment panel */ }
}

// Poll the server (which re-reads the chain). Resolves with the latest payment row for the signature.
export async function waitForConfirmation(taskId, signature, onTick, tries = 20) {
  for (let i = 0; i < tries; i++) {
    await new Promise(r => setTimeout(r, 3000));
    await api.post(`tasks/${taskId}/payments/refresh`).catch(() => {});
    const t = await api.get(`tasks/${taskId}`);
    const p = (t.payments || []).find(x => x.signature === signature);
    onTick?.(p);
    if (p && p.status !== 'submitted') return p;
  }
  return null;
}
