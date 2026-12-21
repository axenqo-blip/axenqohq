// Phantom connection and one-use-nonce sign-in. AXENQO never sees a private key; the wallet signs a message locally.
import { ON } from './network.js';
import { api } from './api.js';
import { store, loadConfig } from './store.js';
import { toast } from './util.js';

const provider = () => window.phantom?.solana;
const b64 = bytes => btoa(String.fromCharCode(...bytes));

export async function connect() {
  const p = provider();
  if (!p) throw new Error(`Phantom was not found. Install Phantom, switch it to Solana ${ON()}, then reload this page. You can keep browsing without a wallet.`);
  let key;
  try {
    const { publicKey } = await p.connect();
    key = b64(publicKey.toBytes());
    const { message } = await api.post('challenge', { key });
    const { signature } = await p.signMessage(new TextEncoder().encode(message), 'utf8');
    await api.post('login', { key, message, signature: b64(signature) });
  } catch (e) {
    if (e?.code === 4001 || /reject|denied|cancel/i.test(e?.message || '')) throw new Error('Sign-in was cancelled in your wallet. Nothing was sent or charged.');
    throw e;
  }
  await loadConfig();
  toast('Wallet connected');
}
export async function disconnect() {
  try { await api.post('logout'); } catch { /* already signed out */ }
  try { await provider()?.disconnect(); } catch { /* ignore */ }
  await loadConfig();
  toast('Signed out');
}
export function watchAccount(onChange) {
  provider()?.on?.('accountChanged', async () => {
    if (!store.wallet) return;
    await api.post('logout').catch(() => {});
    await loadConfig();
    toast('Wallet account changed. Sign in again to continue.', 'error');
    onChange();
  });
}
