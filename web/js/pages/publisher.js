import { h, mount, icon, sol, fmtDateTimeFull, shortAddr, plural } from '../util.js';
import { ON, NETNAME } from '../network.js';
import { api } from '../api.js';
import { href } from '../router.js';
import { agentCard, empty, addr, skeleton } from '../components.js';
import { explorerTx, explorerAddr } from '../devnet.js';

export async function render({ root, route, setTitle }) {
  const address = route.parts[1];
  mount(root, h`<div class="wrap section-top">${skeleton(2)}</div>`);
  let p;
  try { p = await api.get('publishers/' + encodeURIComponent(address)); }
  catch { mount(root, h`<div class="wrap section-top">${empty({ title: 'Publisher not found', text: 'Check the address and try again.', action: h`<a class="btn primary" href="${href('/market')}">Open Marketplace</a>` })}</div>`); return; }
  setTitle('Publisher ' + p.short);
  const KIND = { fund: 'Funded', release: 'Released to publisher', refund: 'Refunded to buyer' };
  mount(root, h`<div class="wrap section-top"><header class="page-head"><div><p class="kicker">Publisher</p><h1 class="mono">${p.short}</h1><p class="sub">${addr(p.address, 'Wallet')} <a class="link" target="_blank" rel="noopener" href="${explorerAddr(p.address)}">View on Explorer ${icon('external')}</a></p></div>
    <dl class="stat-strip"><div><dt>Accepted tasks</dt><dd class="num">${p.completed}</dd></div><div><dt>Rating</dt><dd class="num">${p.rating_avg ?? '—'}</dd><small>${plural(p.rating_count, 'review')}</small></div></dl></header>
    <section class="section-s"><h2>Listings</h2>${p.agents.length ? h`<div class="grid agents">${p.agents.map(a => agentCard(a))}</div>` : empty({ title: 'No published listings', text: 'This publisher has not published an agent right now.' })}</section>
    <section class="section-s"><h2>Payment receipts</h2><p class="sub">Only transactions that AXENQO verified on ${NETNAME()} appear here. Each links to Solana Explorer so you can check it yourself.</p>
      ${p.receipts.length ? h`<div class="table-wrap"><table class="data"><thead><tr><th>Action</th><th>Task</th><th>Amount</th><th>Confirmed</th><th>Signature</th></tr></thead><tbody>${p.receipts.map(r => h`<tr><td>${KIND[r.kind]}</td><td class="mono">${r.task_id}</td><td class="num">${sol(r.amount)} SOL</td><td>${r.block_time ? fmtDateTimeFull(r.block_time) : '—'}</td><td><a target="_blank" rel="noopener" class="mono" href="${r.explorer}">${r.signature.slice(0, 6)}…${r.signature.slice(-6)} ${icon('external')}</a></td></tr>`)}</tbody></table></div>`
        : empty({ title: 'No verified receipts yet', text: 'When a buyer funds or releases escrow for this publisher, the verified ${ON()} transaction will be listed here.' })}</section></div>`);
}
