// Tiny shared state: the signed-in wallet and server configuration.
import { api } from './api.js';

export const store = { wallet: '', config: { live: false, program: '', network: 'devnet', price_lamports: 10000000, refund_slots: 1512000 }, listeners: new Set() };
export const subscribe = fn => { store.listeners.add(fn); return () => store.listeners.delete(fn); };
export async function loadConfig() {
  try {
    const c = await api.get('config');
    store.wallet = c.wallet || '';
    store.config = c;
  } catch { /* the page shows its own error state */ }
  store.listeners.forEach(f => f());
}
