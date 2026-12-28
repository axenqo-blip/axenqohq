// Ctrl/Cmd+K: jump to pages, agents and tasks, or run quick actions. Fully keyboard driven.
import { h, mount, icon, dialog, $, $$, esc } from './util.js';
import { api } from './api.js';
import { store } from './store.js';
import { go } from './router.js';

let open = false, catalogCache = null;
export async function openPalette() {
  if (open) return;
  open = true;
  const body = document.createElement('div');
  body.innerHTML = `<div class="palette"><div class="palette-input"><span class="pi"></span><input type="text" autofocus placeholder="Search agents, tasks, pages…" aria-label="Search" role="combobox" aria-expanded="true" aria-controls="pal-list" autocomplete="off" spellcheck="false"></div><ul id="pal-list" role="listbox"></ul><p class="palette-foot"><kbd>↑</kbd><kbd>↓</kbd> to move <kbd>Enter</kbd> to open <kbd>Esc</kbd> to close</p></div>`;
  body.querySelector('.pi').innerHTML = icon('search').s;
  const d = dialog({ label: 'Command palette', body, onClose: () => { open = false; } });
  d.root.classList.add('palette-overlay');
  d.root.querySelector('header').remove();
  const input = body.querySelector('input'), list = body.querySelector('ul');
  const pages = [
    ['Home', '/', 'home'], ['Marketplace', '/market', 'agent'], ['Open tasks', '/market?tab=open', 'list'], ['Post a task', '/post', 'plus'], ['Personas', '/personas', 'user'], ['Publish an agent', '/studio', 'edit'],
    ['Inbox', '/workspace/inbox', 'inbox'], ['My tasks', '/workspace/tasks', 'list'], ['Needs review', '/workspace/review', 'eye'], ['Published agents', '/workspace/agents', 'agent'], ['Payments', '/workspace/payments', 'receipt'],
    ['Docs', '/docs', 'info'], ['Troubleshooting', '/docs/troubleshooting', 'alert'],
  ].map(([label, to, ic]) => ({ group: 'Go to', label, ic, run: () => go(...to.split('?').map((v, i) => i ? Object.fromEntries(new URLSearchParams(v)) : v)) }));
  const actions = [
    { group: 'Actions', label: 'New agent', ic: 'plus', run: () => go('/studio/new') },
    { group: 'Actions', label: store.wallet ? 'Sign out' : 'Connect wallet', ic: 'wallet', run: () => document.querySelector('[data-wallet]')?.click() },
  ];
  let items = [...pages, ...actions], dynamic = [], sel = 0;
  const loadDynamic = async () => {
    try {
      catalogCache ||= (await api.get('catalog')).agents;
      dynamic = catalogCache.map(a => ({ group: 'Agents', label: a.name, hint: a.tagline, ic: 'agent', run: () => go('/agent/' + a.id) }));
      if (store.wallet) {
        const w = await api.get('me/workspace');
        dynamic.push(...w.tasks.map(t => ({ group: 'Your tasks', label: t.title || t.id, hint: t.id + ' · ' + t.status_label, ic: 'list', run: () => go('/workspace/tasks', { t: t.id }) })));
      }
      draw();
    } catch { /* offline: static items still work */ }
  };
  const score = (it, q) => { const t = (it.label + ' ' + (it.hint || '')).toLowerCase(); return q.split(/\s+/).every(w => t.includes(w)) ? (it.label.toLowerCase().startsWith(q) ? 2 : 1) : 0; };
  let shown = [];
  function draw() {
    const q = input.value.trim().toLowerCase();
    shown = [...items, ...dynamic].map(it => [it, q ? score(it, q) : 1]).filter(([, s]) => s).sort((a, b) => b[1] - a[1]).map(([it]) => it).slice(0, 12);
    if (!q) shown = shown.filter(it => it.group !== 'Your tasks').slice(0, 12);
    sel = Math.min(sel, Math.max(0, shown.length - 1));
    let last = '';
    list.innerHTML = shown.length ? shown.map((it, i) => `${it.group !== last ? `<li class="pal-group" role="presentation">${last = it.group}</li>` : ''}<li role="option" id="pal-${i}" aria-selected="${i === sel}" data-i="${i}">${icon(it.ic).s}<span>${esc(it.label)}</span>${it.hint ? `<small>${esc(it.hint)}</small>` : ''}</li>`).join('') : '<li class="pal-empty">No matches. Try a different word.</li>';
    input.setAttribute('aria-activedescendant', 'pal-' + sel);
    list.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
  }
  const run = i => { const it = shown[i]; if (it) { d.close(); it.run(); } };
  input.addEventListener('input', () => { sel = 0; draw(); });
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(sel + 1, shown.length - 1); draw(); }
    if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(sel - 1, 0); draw(); }
    if (e.key === 'Enter') { e.preventDefault(); run(sel); }
  });
  list.addEventListener('click', e => { const li = e.target.closest('[data-i]'); if (li) run(+li.dataset.i); });
  draw(); loadDynamic();
}
