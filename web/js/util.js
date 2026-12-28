// Safe-by-default templating. Every interpolated value is HTML-escaped unless it is already a Safe fragment.
// AI output and user text therefore can never become markup.
class Safe { constructor(s) { this.s = s; } toString() { return this.s; } }
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = s => String(s).replace(/[&<>"']/g, c => ESC[c]);
export const raw = s => new Safe(s);
const val = v => v == null || v === false ? '' : v instanceof Safe ? v.s : Array.isArray(v) ? v.map(val).join('') : esc(v);
export function h(strings, ...vals) { let out = strings[0]; vals.forEach((v, i) => { out += val(v) + strings[i + 1]; }); return new Safe(out); }

// Elements cannot carry inline style attributes under our CSP; dynamic sizing goes through data-* and CSSOM.
export function mount(node, safe) {
  node.innerHTML = safe.s;
  dyn(node);
  return node;
}
export function dyn(root) {
  root.querySelectorAll('[data-w]').forEach(e => { e.style.width = e.dataset.w + '%'; });
  root.querySelectorAll('[data-d]').forEach(e => { e.style.animationDelay = e.dataset.d + 's'; });
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export function on(root, type, selector, fn) {
  root.addEventListener(type, e => { const t = e.target.closest(selector); if (t && root.contains(t)) fn(e, t); });
}

// ---------------------------------------------------------------- icons (24px grid, stroke)
const I = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>', plus: '<path d="M12 5v14M5 12h14"/>', check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>', right: '<path d="M5 12h14m-6-6 6 6-6 6"/>', left: '<path d="M19 12H5m6-6-6 6 6 6"/>', up_right: '<path d="M7 17 17 7M8 7h9v9"/>',
  chev_r: '<path d="m9 6 6 6-6 6"/>', chev_l: '<path d="m15 6-6 6 6 6"/>', chev_d: '<path d="m6 9 6 6 6-6"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  inbox: '<path d="M4 13h4l1.5 3h5l1.5-3h4"/><path d="m4 13 2-7h12l2 7v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>', eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  wallet: '<path d="M4 7a2 2 0 0 1 2-2h12v4"/><path d="M4 7v10a2 2 0 0 0 2 2h14V9H6a2 2 0 0 1-2-2z"/><path d="M16 14h.01"/>',
  agent: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>', panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  play: '<path d="M7 5v14l12-7z"/>', pause: '<path d="M8 5v14M16 5v14"/>', replay: '<path d="M4 12a8 8 0 1 0 3-6.2"/><path d="M4 4v5h5"/>',
  filter: '<path d="M4 5h16l-6 8v6l-4-2v-4z"/>', star: '<path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z"/>',
  shield: '<path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z"/><path d="m9 12 2 2 4-4"/>', lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>', alert: '<path d="M12 4 3 20h18z"/><path d="M12 10v4M12 17h.01"/>', info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  bookmark: '<path d="M7 4h10v16l-5-4-5 4z"/>', command: '<path d="M9 9h6v6H9zM9 9V6a3 3 0 1 0-3 3h3M15 9h3a3 3 0 1 0-3-3v3M9 15H6a3 3 0 1 0 3 3v-3M15 15h3a3 3 0 1 1-3 3v-3"/>',
  trash: '<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/>', edit: '<path d="M4 20h4L19 9l-4-4L4 16zM13 7l4 4"/>', external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5H5V6h5"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 20a8 8 0 0 1 16 0"/>', receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6"/>', send: '<path d="M4 12 20 4l-4 16-4-7z"/>',
  refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.7"/><path d="M20 4v5h-5"/>', menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', home: '<path d="M4 11 12 4l8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>',
  s_draft: '<circle cx="12" cy="12" r="8" stroke-dasharray="3 3"/>', s_open: '<circle cx="12" cy="12" r="8"/>', s_fund: '<circle cx="12" cy="12" r="8"/><path d="M12 8v8M9.5 10h4a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 0 0 3h4"/>',
  s_prog: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>', s_review: '<circle cx="12" cy="12" r="8"/><path d="M8.5 12h7M12 8.5v7"/>',
  s_rev: '<circle cx="12" cy="12" r="8"/><path d="M15 9.5A4 4 0 1 0 15.5 14M15.5 9.5v3h-3"/>', s_done: '<circle cx="12" cy="12" r="8"/><path d="m8.5 12.2 2.4 2.4 4.6-5"/>',
  s_cancel: '<circle cx="12" cy="12" r="8"/><path d="M9 9l6 6M15 9l-6 6"/>', s_fail: '<circle cx="12" cy="12" r="8"/><path d="M12 8v5M12 16h.01"/>', s_preview: '<circle cx="12" cy="12" r="8"/><path d="M8 12h8" stroke-dasharray="2 2"/>',
  sparkle: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M18 6l-2.5 2.5M8.5 15.5 6 18"/>', keyboard: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/>',
  file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>', stop: '<rect x="7" y="7" width="10" height="10" rx="1.5"/>', history: '<path d="M4 12a8 8 0 1 0 2.5-5.8"/><path d="M4 4v5h5M12 8v4l3 2"/>',
  table: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M9 10v9"/>', code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4"/>', compare: '<path d="M8 4v16M16 4v16M4 8h8M12 16h8"/>'
};
export const icon = (name, cls = '') => raw(`<svg class="i ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${I[name] || ''}</svg>`);

export const LOGO = `<svg class="mark" viewBox="0 0 365 255" aria-hidden="true" focusable="false"><path fill="currentColor" d="M143 0h83l-3 22q-1 7-4 13L100 255H0zM215 68h50l14 12 86 174v1H245L180 133z"/></svg>`;
const WORDMARK = `<svg class="wordmark" viewBox="0 0 983 187" aria-hidden="true" focusable="false"><path fill="currentColor" d="M64 5L103 5L165 159L128 159L113 120L51 120L36 159L0 159zM82 41L62 92L103 92zM165 5L207 5L240 54L273 5L315 5L261 80L318 159L277 159L240 106L204 159L165 159L220 80zM333 5L445 5L445 35L368 35L368 66L436 66L436 96L368 96L368 129L448 129L448 159L333 159zM471 5L505 5L583 106L583 5L617 5L617 159L584 159L505 59L505 159L471 159zM634 82a84 82 0 1 1 168 0a84 82 0 1 1 -168 0zM671 82a47 49 0 1 0 94 0a47 49 0 1 0 -94 0zM729 161L767 149L798 187L752 187zM815 82a84 82 0 1 1 168 0a84 82 0 1 1 -168 0zM852 82a47 49 0 1 0 94 0a47 49 0 1 0 -94 0z"/></svg>`;
export const logo = () => raw(LOGO);
export const wordmark = () => raw(WORDMARK);

// ---------------------------------------------------------------- formatting
export function sol(lamports, max = 6) {
  const n = Number(lamports) / 1e9;
  let s = n.toFixed(max);
  s = s.replace(/0+$/, '').replace(/\.$/, '');
  return s.includes('.') ? s : s + '.00';
}
export const solLabel = l => sol(l) + ' SOL';
export const shortAddr = a => a ? a.slice(0, 4) + '…' + a.slice(-4) : '';
export function ago(ts) {
  const d = Math.max(0, Date.now() / 1000 - ts);
  if (d < 45) return 'just now';
  if (d < 3600) return Math.round(d / 60) + 'm ago';
  if (d < 86400) return Math.round(d / 3600) + 'h ago';
  if (d < 86400 * 14) return Math.round(d / 86400) + 'd ago';
  return fmtDate(ts);
}
export const fmtDate = ts => new Date(ts * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
export const fmtTime = ts => new Date(ts * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
export const fmtDateTimeFull = ts => new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
export const plural = (n, a, b = a + 's') => `${n} ${n === 1 ? a : b}`;

// ---------------------------------------------------------------- safe Markdown (escape first, then add our own tags)
function inline(s) {
  return esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, '$1<em>$2</em>');
}
export function markdown(src) {
  const lines = String(src || '').replace(/\r/g, '').split('\n');
  const out = [];
  let i = 0, list = null;
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^```\s*([\w-]*)/);
    if (fence) {
      closeList();
      const body = []; i++;
      while (i < lines.length && !/^```/.test(lines[i])) body.push(lines[i++]);
      i++;
      const lang = fence[1].toLowerCase();
      const rows = body.map(l => lang === 'diff' && /^[+-]/.test(l) ? `<span class="${l[0] === '+' ? 'add' : 'del'}">${esc(l)}</span>` : `<span>${esc(l)}</span>`).join('\n');
      out.push(`<pre class="code"><code>${rows}</code></pre>`);
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1] || '')) {
      closeList();
      const cells = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
      const head = cells(line); i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
      out.push(`<div class="table-wrap"><table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`);
      continue;
    }
    const hd = line.match(/^(#{1,4})\s+(.*)$/);
    if (hd) { closeList(); const n = Math.min(hd[1].length + 2, 5); out.push(`<h${n}>${inline(hd[2])}</h${n}>`); i++; continue; }
    const ul = line.match(/^\s*[-*]\s+(.*)$/), ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (ul || ol) {
      const tag = ul ? 'ul' : 'ol';
      if (list !== tag) { closeList(); out.push(`<${tag}>`); list = tag; }
      out.push(`<li>${inline((ul || ol)[1])}</li>`); i++; continue;
    }
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { closeList(); out.push('<hr>'); i++; continue; }
    if (!line.trim()) { closeList(); i++; continue; }
    closeList();
    const para = [line]; i++;
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*[-*]\s|\s*\d+[.)]\s|\s*\|)/.test(lines[i])) para.push(lines[i++]);
    out.push(`<p>${para.map(inline).join('<br>')}</p>`);
  }
  closeList();
  return raw(`<div class="md">${out.join('')}</div>`);
}

// ---------------------------------------------------------------- feedback: toasts, dialogs, clipboard
let toastBox;
export function toast(message, kind = 'info') {
  toastBox ||= Object.assign(document.body.appendChild(document.createElement('div')), { className: 'toasts', role: 'status' });
  toastBox.setAttribute('aria-live', 'polite');
  const t = document.createElement('div');
  t.className = 'toast ' + kind;
  t.textContent = message;
  toastBox.append(t);
  setTimeout(() => t.classList.add('out'), kind === 'error' ? 6000 : 3200);
  setTimeout(() => t.remove(), kind === 'error' ? 6400 : 3600);
}
export async function copy(text, label = 'Copied') {
  try { await navigator.clipboard.writeText(text); toast(label); }
  catch { const t = Object.assign(document.createElement('textarea'), { value: text }); document.body.append(t); t.select(); document.execCommand('copy'); t.remove(); toast(label); }
}

let lastFocus;
export function dialog({ title, body, actions = [], wide = false, onClose, label }) {
  lastFocus = document.activeElement;
  const root = document.createElement('div');
  root.className = 'overlay';
  root.innerHTML = `<div class="dialog${wide ? ' wide' : ''}" role="dialog" aria-modal="true" aria-label="${esc(label || title || 'Dialog')}"><header><h2>${esc(title || '')}</h2><button class="icon-btn" data-close aria-label="Close">${icon('x')}</button></header><div class="dialog-body"></div><footer></footer></div>`;
  const box = root.querySelector('.dialog');
  const bodyEl = root.querySelector('.dialog-body');
  if (body instanceof Safe) mount(bodyEl, body); else bodyEl.append(body);
  const foot = root.querySelector('footer');
  const api = {
    root, body: bodyEl, close() {
      document.removeEventListener('keydown', key, true); root.remove();
      document.body.classList.remove('modal-open');
      if (lastFocus?.focus) lastFocus.focus();
      onClose?.();
    },
    setActions(list) {
      foot.innerHTML = '';
      list.forEach(a => {
        const b = document.createElement('button');
        b.className = 'btn ' + (a.kind || 'secondary'); b.textContent = a.label; if (a.disabled) b.disabled = true;
        b.onclick = async () => { if (a.keepOpen) return a.onClick?.(api, b); await a.onClick?.(api, b); api.close(); };
        foot.append(b);
      });
    }
  };
  function key(e) {
    if (e.key === 'Escape') { e.stopPropagation(); api.close(); }
    if (e.key === 'Tab') {
      const f = [...box.querySelectorAll('button:not([disabled]),input,select,textarea,a[href],[tabindex]:not([tabindex="-1"])')].filter(x => x.offsetParent !== null);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }
  document.addEventListener('keydown', key, true);
  root.addEventListener('mousedown', e => { if (e.target === root) api.close(); });
  root.querySelector('[data-close]').onclick = () => api.close();
  api.setActions(actions);
  document.body.append(root);
  document.body.classList.add('modal-open');
  (box.querySelector('[autofocus]') || box.querySelector('footer .btn.primary') || box.querySelector('[data-close]')).focus();
  return api;
}
export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
export const debounce = (fn, ms = 160) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

/** Show a server validation error next to the field it belongs to: mark it, explain it, scroll to it, focus it. */
export function showFieldError(form, banner, error) {
  clearFieldErrors(form);
  banner.textContent = error.message; banner.hidden = false;
  const input = error.field && form.elements[error.field];
  if (!input || !input.closest) return;
  input.setAttribute('aria-invalid', 'true');
  const label = input.closest('label') || input.parentElement;
  const note = document.createElement('small');
  note.className = 'field-error'; note.id = 'fe-' + error.field; note.textContent = error.message;
  label.appendChild(note); input.setAttribute('aria-describedby', note.id);
  input.scrollIntoView({ block: 'center', behavior: reducedMotion() ? 'auto' : 'smooth' });
  input.focus({ preventScroll: true });
  input.addEventListener('input', () => clearFieldErrors(form), { once: true });
}
export function clearFieldErrors(form) {
  form.querySelectorAll('[aria-invalid]').forEach(el => { el.removeAttribute('aria-invalid'); el.removeAttribute('aria-describedby'); });
  form.querySelectorAll('.field-error').forEach(el => el.remove());
}
