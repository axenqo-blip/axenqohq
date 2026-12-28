import { h, raw, icon, logo, shortAddr, sol, ago, copy } from './util.js';
import { isMain } from './network.js';
import { preview } from './previews.js';
import { href } from './router.js';

export const SOCIAL = { github: 'https://github.com/axenqo-blip/axenqohq', x: 'https://x.com/axenqo', reddit: '' }; // Reddit stays hidden until filled in

export const STATUS = {
  draft: ['s_draft', 'muted', 'Draft'], open: ['s_open', 'info', 'Open for offers'], awaiting_funding: ['s_fund', 'warn', 'Awaiting funding'],
  in_progress: ['s_prog', 'info', 'In progress'], ready_for_review: ['s_review', 'review', 'Ready for review'], revision_requested: ['s_rev', 'warn', 'Revision requested'],
  accepted: ['s_done', 'ok', 'Accepted'], cancelled: ['s_cancel', 'muted', 'Cancelled'], failed: ['s_fail', 'bad', 'Needs attention'], preview: ['s_preview', 'muted', 'Preview'],
};
export const STATUS_ORDER = ['ready_for_review', 'revision_requested', 'in_progress', 'awaiting_funding', 'open', 'draft', 'preview', 'failed', 'accepted', 'cancelled'];
export const PAY = { none: ['No escrow', 'muted', 'receipt'], submitted: ['Payment submitted', 'warn', 'clock'], funded: ['Funded', 'info', 'lock'], released: ['Released', 'ok', 'check'], refunded: ['Refunded', 'muted', 'refresh'], failed: ['Payment failed', 'bad', 'alert'] };

export const statusBadge = s => { const [i, tone, label] = STATUS[s] || STATUS.draft; return h`<span class="badge ${tone}">${icon(i)}<span>${label}</span></span>`; };
export const payBadge = (p, always = false) => { if (p === 'none' && !always) return ''; const [label, tone, i] = PAY[p] || PAY.none; return h`<span class="badge outline ${tone}">${icon(i)}<span>${label}</span></span>`; };
export const idChip = id => h`<button class="idchip" type="button" data-copy="${id}" title="Copy task ID" aria-label="Copy task ID ${id}"><span>${id}</span>${icon('copy')}</button>`;
export const addr = (a, label = '') => a ? h`<button class="addr" type="button" data-copy="${a}" title="${a}" aria-label="Copy wallet address">${label ? h`<small>${label}</small> ` : ''}<span class="mono">${shortAddr(a)}</span>${icon('copy')}</button>` : h`<span class="muted">—</span>`;
export const money = l => l ? h`<span class="num">${sol(l)} SOL</span>` : h`<span class="muted">—</span>`;

const TINTS = ['#c5ee88', '#b9e3cf', '#e6d8a8', '#bdd9e6', '#d9c8ec'];
export const personaImg = (p, size, alt = '') => h`<img class="p-${size}" src="/assets/personas/${p.slug}-${size}.webp" alt="${alt}" ${raw({ avatar: 'width="192" height="192"', card: 'width="660" height="440"', portrait: 'width="640" height="760"' }[size])} decoding="async">`;
export function glyph(a) {
  if (a.persona) return h`<span class="glyph photo" aria-hidden="true">${personaImg(a.persona, 'avatar')}</span>`;
  let n = 0; for (const c of a.id) n = (n * 31 + c.charCodeAt(0)) >>> 0;
  return h`<span class="glyph tint${n % TINTS.length}" aria-hidden="true">${(a.name || '?')[0].toUpperCase()}</span>`;
}
export const priceLine = a => a.price_lamports ? h`<span class="num">${sol(a.price_lamports)} SOL</span> <small>${isMain() ? '' : 'devnet '}escrow</small>` : h`<span>Included</span> <small>built-in</small>`;
export function statLine(a) {
  const s = a.stats || {}, bits = [];
  if (s.rating_count) bits.push(h`<span title="${s.rating_count} verified reviews">${icon('star')} <span class="num">${s.rating_avg}</span> <small>(${s.rating_count})</small></span>`);
  if (s.completed) bits.push(h`<span><span class="num">${s.completed}</span> <small>accepted</small></span>`);
  return bits.length ? h`<div class="stats">${bits}</div>` : h`<div class="stats"><small class="muted">New</small></div>`;
}
export function agentCard(a, { compare = false, picked = false } = {}) {
  return h`<article class="agent-card" data-id="${a.id}">
    <a class="stretch" href="${href('/agent/' + a.id)}" aria-label="Open ${a.name}"></a>
    <div class="agent-preview" aria-hidden="true"><span class="ex-tag">Example</span>${preview(a, { compact: true })}</div>
    <div class="agent-body">
      <div class="agent-head">${glyph(a)}<div><h3>${a.name}</h3><small>${a.persona ? a.persona.title + ' · AI persona' : a.role}${a.builtin ? '' : h` · by <span class="mono">${a.publisher_short}</span>`}</small></div></div>
      <p>${a.tagline}</p>
      <dl class="meta"><div><dt>Delivers</dt><dd>${a.deliverable}</dd></div><div><dt>Cost</dt><dd>${priceLine(a)}</dd></div></dl>
      ${statLine(a)}
    </div>
    ${compare ? h`<label class="cmp-pick"><input type="checkbox" data-compare="${a.id}" ${picked ? 'checked' : ''}> Compare</label>` : ''}
  </article>`;
}
export const empty = ({ title, text, action }) => h`<div class="empty"><div class="empty-mark">${logo()}</div><h3>${title}</h3><p>${text}</p>${action || ''}</div>`;
export const skeleton = (n = 3) => h`<div class="skeleton-list" aria-busy="true" aria-label="Loading">${Array.from({ length: n }, () => h`<div class="skeleton"></div>`)}</div>`;
export const errorBox = (msg, retry = true) => h`<div class="notice bad" role="alert">${icon('alert')}<div><b>Let us try that again</b><p>${msg}</p>${retry ? h`<button class="btn secondary sm" data-retry>Try again</button>` : ''}</div></div>`;
export const notice = (tone, title, text) => h`<div class="notice ${tone}">${icon(tone === 'bad' ? 'alert' : tone === 'ok' ? 'check' : 'info')}<div>${title ? h`<b>${title}</b>` : ''}<p>${text}</p></div></div>`;

// Copy buttons anywhere on the page.
document.addEventListener('click', e => {
  const b = e.target.closest('[data-copy]');
  if (b) { e.preventDefault(); copy(b.dataset.copy, 'Copied to clipboard'); }
});
