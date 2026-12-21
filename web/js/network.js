// Network-aware wording. The server decides the network (AXENQO_NETWORK); every user-facing mention goes through here
// so the same build reads correctly on devnet (no real funds) and on mainnet (real SOL).
import { store } from './store.js';

export const isMain = () => store.config.network === 'mainnet';
export const ON = () => (isMain() ? 'mainnet' : 'devnet');
export const NETNAME = () => (isMain() ? 'Solana mainnet' : 'Solana devnet');
export const SOLTAG = () => (isMain() ? 'SOL' : 'devnet SOL');
