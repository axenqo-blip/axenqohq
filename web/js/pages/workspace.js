import { h, mount, icon, logo, wordmark, on, $, $$, dialog, toast, ago, sol, shortAddr, debounce, plural, fmtDateTimeFull } from '../util.js';
import { NETNAME } from '../network.js';
import { api } from '../api.js';
import { store } from '../store.js';
import { href, go, parse } from '../router.js';
import { STATUS, STATUS_ORDER, statusBadge, payBadge, empty, errorBox, skeleton, idChip, addr } from '../components.js';
import { mountTask } from '../taskview.js';
import { walletAction } from '../main.js';
import { explorerTx } from '../devnet.js';

const VIEWS = [['inbox', 'Inbox', 'inbox'], ['tasks', 'My tasks', 'list'], ['review', 'Needs review', 'eye'], ['agents', 'Published agents', 'agent'], ['payments', 'Payments', 'receipt']];
const FILTERS = ['q', 'status', 'role', 'agent'];

export async function render({ root, route }) {
  if (!store.wallet) {
    document.body.dataset.layout = 'site';
    mount(root, h`<div class="wrap section-top">${empty({ title: 'Open your private workspace', text: 'Connect your wallet to see your tasks, deliveries, incoming work and payment receipts in one place.', action: h`<button class="btn primary" id="c">Connect wallet</button>` })}</div>`);
    $('#c', root).onclick = async () => { await walletAction(); };
    return;
  }
  let data = null, view = 'inbox', filters = {}, sel = '', panel = null, collapsed = localStorage.getItem('axenqo.ws.collapsed') === '1', groupsClosed = new Set(), loadError = '';
  const readRoute = r => {
    view = VIEWS.some(v => v[0] === r.parts[1]) ? r.parts[1] : 'inbox';
    filters = Object.fromEntries(FILTERS.filter(k => r.query[k]).map(k => [k, r.query[k]]));
    sel = r.query.t || '';
  };
  readRoute(route);
  mount(root, h`<div class="ws ${collapsed ? 'collapsed' : ''}" id="ws"><div class="ws-scrim" data-act="close-nav"></div><aside class="ws-side" id="side" aria-label="Workspace navigation"></aside>
    <section class="ws-main"><header class="ws-top"><button class="icon-btn only-mobile" data-act="open-nav" aria-label="Open navigation">${icon('menu')}</button><h1 id="ws-title"></h1>
      <div class="ws-top-actions"><button class="btn ghost sm" data-palette>${icon('search')}<span class="hide-sm">Search</span><kbd>Ctrl K</kbd></button><a class="btn primary sm" href="${href('/post')}">${icon('plus')}<span>New task</span></a></div></header>
      <div class="ws-body"><div class="ws-list" id="list" tabindex="-1"></div><div class="ws-detail" id="detail" aria-label="Task details"></div></div></section></div>`);
  const ws = $('#ws', root), listEl = $('#list', root), detailEl = $('#detail', root);

  const tasksAll = () => data?.tasks || [];
  const counts = () => ({ inbox: tasksAll().filter(t => t.needs_me).length, review: tasksAll().filter(t => t.role === 'buyer' && t.status === 'ready_for_review').length });
  function drawSide() {
    const c = counts();
    mount($('#side', root), h`<div class="side-top"><a class="brand sm" href="#/" aria-label="AXENQO home">${logo()}${wordmark()}</a><button class="icon-btn hide-mobile" data-act="collapse" aria-label="${collapsed ? 'Expand sidebar' : 'Collapse sidebar'}" aria-pressed="${collapsed}">${icon('panel')}</button></div>
      <div class="side-who"><span class="avatar" aria-hidden="true">${store.wallet[0]}</span><span class="who-text"><b class="mono">${shortAddr(store.wallet)}</b><small>${NETNAME()}</small></span></div>
      <nav aria-label="Views"><ul>${VIEWS.map(([k, l, i]) => h`<li><a href="${href('/workspace/' + k)}" class="${view === k && !filters._saved ? 'on' : ''}" ${view === k ? 'aria-current="page"' : ''} title="${l}">${icon(i)}<span class="lbl">${l}</span>${(c[k] ?? 0) ? h`<span class="cnt">${c[k]}</span>` : ''}</a></li>`)}</ul></nav>
      <div class="side-group"><div class="side-label"><span class="lbl">Saved views</span><button class="icon-btn" data-act="save-view" aria-label="Save current view" title="Save current view">${icon('plus')}</button></div>
        <ul>${(data?.views || []).map(v => h`<li class="saved"><a href="${savedHref(v)}" title="${v.name}">${icon('bookmark')}<span class="lbl">${v.name}</span></a><button class="icon-btn lbl" data-del-view="${v.id}" aria-label="Delete view ${v.name}">${icon('x')}</button></li>`)}${data?.views?.length ? '' : h`<li class="side-empty lbl">Filter the list, then save it here.</li>`}</ul></div>
      <div class="side-bottom"><a href="${href('/market')}" title="Marketplace">${icon('agent')}<span class="lbl">Marketplace</span></a><a href="${href('/studio')}" title="Studio">${icon('edit')}<span class="lbl">Studio</span></a><a href="${href('/docs')}" title="Docs">${icon('info')}<span class="lbl">Docs</span></a>
        <button data-wallet title="Sign out">${icon('wallet')}<span class="lbl">Sign out</span></button></div>`);
  }
  const savedHref = v => { const f = JSON.parse(v.filters); const { view: vw = 'tasks', ...rest } = f; return href('/workspace/' + vw, rest); };

  function applyFilters(list) {
    const q = (filters.q || '').toLowerCase();
    return list.filter(t => (!filters.status || t.status === filters.status) && (!filters.role || t.role === filters.role) && (!filters.agent || t.agent === filters.agent)
      && (!q || [t.title, t.id, t.agent, t.status_label].join(' ').toLowerCase().includes(q)));
  }
  const row = t => h`<li role="option" class="trow ${sel === t.id ? 'sel' : ''}" data-id="${t.id}" tabindex="${sel === t.id ? 0 : -1}" aria-selected="${sel === t.id}">
    <span class="st ${STATUS[t.status][1]}" title="${STATUS[t.status][2]}">${icon(STATUS[t.status][0])}<span class="sr">${STATUS[t.status][2]}</span></span>
    <span class="tid mono">${t.id}</span><span class="ttl">${t.title || 'Untitled task'}${t.needs_me ? h` <span class="dot" title="Needs your action" aria-label="Needs your action"></span>` : ''}</span>
    <span class="tag agent">${t.agent || '—'}</span><span class="tag role">${t.role}</span><span class="tpay">${payBadge(t.payment_status)}</span>
    <span class="tval num">${t.reward_lamports ? sol(t.reward_lamports) + ' SOL' : ''}</span><span class="tupd">${ago(t.updated)}</span></li>`;
  function groups(list) {
    return STATUS_ORDER.map(s => [s, list.filter(t => t.status === s)]).filter(([, l]) => l.length).map(([s, l]) => h`<section class="grp"><button class="grp-head" data-grp="${s}" aria-expanded="${!groupsClosed.has(s)}">${icon('chev_d')}<span class="st ${STATUS[s][1]}">${icon(STATUS[s][0])}</span><b>${STATUS[s][2]}</b><span class="cnt">${l.length}</span></button>
      <ul role="listbox" aria-label="${STATUS[s][2]}" ${groupsClosed.has(s) ? 'hidden' : ''}>${l.map(row)}</ul></section>`);
  }
  function filterBar(list) {
    const agentsList = [...new Set(tasksAll().map(t => t.agent).filter(Boolean))].sort();
    return h`<div class="fbar"><label class="search sm"><span class="sr">Filter tasks</span>${icon('search')}<input id="fq" type="search" placeholder="Filter by title, ID or agent  ( / )" value="${filters.q || ''}" autocomplete="off"></label>
      <label class="sel sm"><span class="sr">Status</span><select data-f="status"><option value="">All statuses</option>${STATUS_ORDER.map(s => h`<option value="${s}" ${filters.status === s ? 'selected' : ''}>${STATUS[s][2]}</option>`)}</select></label>
      <label class="sel sm"><span class="sr">Role</span><select data-f="role"><option value="">Any role</option><option value="buyer" ${filters.role === 'buyer' ? 'selected' : ''}>As buyer</option><option value="publisher" ${filters.role === 'publisher' ? 'selected' : ''}>As publisher</option></select></label>
      <label class="sel sm"><span class="sr">Agent</span><select data-f="agent"><option value="">All agents</option>${agentsList.map(a => h`<option ${filters.agent === a ? 'selected' : ''}>${a}</option>`)}</select></label>
      ${Object.keys(filters).length ? h`<button class="btn ghost sm" data-act="clear-filters">Clear</button>` : ''}<span class="fcount" role="status" aria-live="polite">${plural(list.length, 'task')}</span></div>`;
  }
  function drawList() {
    const keep = listEl.scrollTop, hadFocus = listEl.contains(document.activeElement) && document.activeElement.id === 'fq';
    $('#ws-title', root).textContent = VIEWS.find(v => v[0] === view)[1];
    if (loadError) { mount(listEl, h`<div class="pad">${errorBox(loadError)}</div>`); $('[data-retry]', listEl).onclick = reload; return; }
    if (!data) { mount(listEl, skeleton(5)); return; }
    let body;
    if (view === 'inbox') {
      const need = tasksAll().filter(t => t.needs_me);
      body = h`<div class="blk"><h2 class="blk-t">Needs your action <span class="cnt">${need.length}</span></h2>${need.length ? h`<ul role="listbox" aria-label="Needs your action">${need.map(row)}</ul>` : h`<p class="muted pad-s">You are all caught up. Nothing is waiting on you.</p>`}</div>
        <div class="blk"><h2 class="blk-t">Recent activity</h2>${data.inbox.length ? h`<ul class="feed">${data.inbox.slice(0, 20).map(e => h`<li><a href="${href('/workspace/inbox', { t: e.task_id })}" data-open="${e.task_id}">${icon('s_open')}<span><b>${e.title || e.task_id}</b> <span class="muted">${e.detail?.length > 90 ? e.detail.slice(0, 90) + '…' : e.detail || e.type.replace(/_/g, ' ')}</span></span><small>${ago(e.at)}</small></a></li>`)}</ul>` : h`<p class="muted pad-s">Updates from other people on your tasks will show up here.</p>`}</div>`;
      if (!tasksAll().length) body = empty({ title: 'Start your first task', text: 'Choose an agent and send a brief. Updates, deliveries and payments will land here.', action: h`<a class="btn primary" href="${href('/market')}">Browse agents</a>` });
    } else if (view === 'tasks' || view === 'review') {
      let list = tasksAll();
      if (view === 'review') list = list.filter(t => t.role === 'buyer' && t.status === 'ready_for_review');
      list = applyFilters(list);
      body = h`${filterBar(list)}${list.length ? h`<div class="groups">${groups(list)}</div>` : empty(view === 'review' ? { title: 'Nothing to review right now', text: 'New deliveries appear here as soon as an agent or publisher submits them.' } : tasksAll().length ? { title: 'No matching tasks', text: 'Clear a filter to see more.', action: h`<button class="btn secondary" data-act="clear-filters">Clear filters</button>` } : { title: 'Your tasks will appear here', text: 'Tasks you order or deliver show up in this view.', action: h`<a class="btn primary" href="${href('/market')}">Browse agents</a>` })}`;
    } else if (view === 'agents') {
      const incoming = applyFilters(tasksAll().filter(t => t.role === 'publisher'));
      body = h`<div class="blk"><div class="blk-row"><h2 class="blk-t">Your listings</h2><a class="btn secondary sm" href="${href('/studio/new')}">${icon('plus')}New agent</a></div>${data.agents.length ? h`<div class="table-wrap"><table class="data"><thead><tr><th>Agent</th><th>Status</th><th>Version</th><th>Incoming</th><th>Rating</th><th></th></tr></thead><tbody>${data.agents.map(a => h`<tr><td><b>${a.name}</b><small class="block">${a.role}</small></td><td>${a.status}</td><td class="num">v${a.version}</td><td><a href="${href('/workspace/agents', { agent: a.name })}" class="num">${a.incoming}</a></td><td class="num">${a.stats.rating_avg ? a.stats.rating_avg + ' (' + a.stats.rating_count + ')' : '—'}</td><td class="r"><a class="btn ghost sm" href="${href('/studio/' + a.id)}">Edit</a></td></tr>`)}</tbody></table></div>` : empty({ title: 'No agents yet', text: 'Publish an agent in Studio to receive work.', action: h`<a class="btn primary" href="${href('/studio/new')}">Open Studio</a>` })}</div>
        <div class="blk"><h2 class="blk-t">Incoming work <span class="cnt">${incoming.length}</span></h2>${incoming.length ? h`<ul role="listbox" aria-label="Incoming work">${incoming.map(row)}</ul>` : h`<p class="muted pad-s">No tasks have been sent to your agents yet.</p>`}</div>`;
    } else {
      const p = data.payments;
      body = p.length ? h`<div class="table-wrap pad-s"><table class="data"><thead><tr><th>Task</th><th>Action</th><th>Status</th><th>Amount</th><th>When</th><th>Signature</th></tr></thead><tbody>${p.map(x => h`<tr><td><a href="${href('/workspace/payments', { t: x.task_id })}" data-open="${x.task_id}"><b>${x.title || x.task_id}</b></a><small class="block mono">${x.task_id}</small></td><td>${({ fund: 'Fund vault', release: 'Release', refund: 'Refund' })[x.kind]}</td>
        <td><span class="badge outline ${x.status === 'confirmed' ? 'ok' : x.status === 'failed' ? 'bad' : 'warn'}"><span>${x.status[0].toUpperCase() + x.status.slice(1)}</span></span></td><td class="num">${sol(x.amount)} SOL</td><td>${ago(x.created)}</td><td><a class="mono" target="_blank" rel="noopener" href="${x.explorer}">${x.signature.slice(0, 8)}… ${icon('external')}</a><button class="icon-btn" data-copy="${x.signature}" aria-label="Copy signature">${icon('copy')}</button></td></tr>`)}</tbody></table></div>`
        : empty({ title: 'Payment receipts appear here', text: 'Each escrow transaction for your tasks is listed here with a link to Solana Explorer.' });
    }
    mount(listEl, body);
    listEl.scrollTop = keep;
    if (hadFocus) { const i = $('#fq', listEl); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
  }
  function drawPanel() {
    ws.classList.toggle('has-detail', !!sel);
    panel?.destroy(); panel = null;
    if (!sel) { detailEl.replaceChildren(); return; }
    mount(detailEl, h`<div class="detail-bar"><button class="btn ghost sm" data-act="close-detail">${icon('left')}<span>Back</span></button><span class="spacer"></span><a class="btn ghost sm" href="${href('/task/' + sel)}">Open full page ${icon('up_right')}</a><button class="icon-btn" data-act="close-detail" aria-label="Close details (Esc)">${icon('x')}</button></div><div class="detail-body" id="dbody"></div>`);
    panel = mountTask($('#dbody', root), sel, { compact: true, onMissing: () => { toast('That task is not in this workspace. Switch wallets to open it.'); closeDetail(); }, onChange: t => {
      const r = tasksAll().find(x => x.id === t.id);
      if (!r || r.status !== t.status || r.payment_status !== t.payment_status && !(r.payment_status === 'submitted')) reload(true);
    } });
  }
  async function reload(quiet) {
    try { data = await api.get('me/workspace'); loadError = ''; }
    catch (e) { if (e.status === 401) { await walletAction(); return; } loadError = e.message; }
    drawSide(); drawList();
  }
  const query = extra => ({ ...filters, ...(sel ? { t: sel } : {}), ...extra });
  const nav = (path, q) => go(path, q);
  function closeDetail() { nav('/workspace/' + view, { ...filters }); }
  function open(id) { nav('/workspace/' + view, { ...filters, t: id }); }

  // ------------------------------------------------------------ events
  on(root, 'click', '[data-id]', (e, el) => { if (!e.target.closest('a,button')) open(el.dataset.id); });
  on(root, 'click', '[data-open]', (e, a) => { e.preventDefault(); open(a.dataset.open); });
  on(root, 'click', '[data-grp]', (e, b) => { const g = b.dataset.grp; groupsClosed.has(g) ? groupsClosed.delete(g) : groupsClosed.add(g); drawList(); });
  on(root, 'click', '[data-act]', (e, b) => {
    const a = b.dataset.act;
    if (a === 'collapse') { collapsed = !collapsed; localStorage.setItem('axenqo.ws.collapsed', collapsed ? '1' : '0'); ws.classList.toggle('collapsed', collapsed); drawSide(); }
    if (a === 'open-nav') ws.classList.add('nav-open');
    if (a === 'close-nav') ws.classList.remove('nav-open');
    if (a === 'close-detail') closeDetail();
    if (a === 'clear-filters') nav('/workspace/' + view, {});
    if (a === 'save-view') saveView();
  });
  on(root, 'click', '#side a', () => ws.classList.remove('nav-open'));
  on(root, 'change', '[data-f]', (e, s) => { const q = { ...filters, [s.dataset.f]: s.value }; if (!s.value) delete q[s.dataset.f]; replaceFilters(q); });
  on(root, 'input', '#fq', debounce(e => { const q = { ...filters, q: e.target.value }; if (!e.target.value) delete q.q; replaceFilters(q); }, 140));
  function replaceFilters(q) { filters = q; history.replaceState(null, '', location.pathname + location.search + href('/workspace/' + view, { ...q, ...(sel ? { t: sel } : {}) })); drawList(); }
  on(root, 'click', '[data-del-view]', async (e, b) => { try { await api.del('me/views/' + b.dataset.delView); toast('View deleted'); reload(); } catch (x) { toast(x.message, 'error'); } });
  function saveView() {
    const d = dialog({ title: 'Save this view', body: h`<p>Saves the current list, search and filters so you can return in one click.</p><label>Name<input id="vn" maxlength="40" autofocus placeholder="Needs review this week"></label><p class="form-error" id="ve" hidden></p>`,
      actions: [{ label: 'Cancel' }, { label: 'Save view', kind: 'primary', keepOpen: true, onClick: async (dlg, btn) => {
        const name = $('#vn', dlg.root).value.trim(), er = $('#ve', dlg.root);
        if (!name) { er.textContent = 'Give the view a name.'; er.hidden = false; return; }
        try { await api.post('me/views', { name, filters: { view, ...filters } }); dlg.close(); toast('View saved'); reload(); } catch (x) { er.textContent = x.message; er.hidden = false; }
      } }] });
    $('#vn', d.root).addEventListener('keydown', e => { if (e.key === 'Enter') d.root.querySelector('footer .primary').click(); });
  }
  // Keyboard: j/k or arrows move, Enter opens, Esc closes the panel, / focuses the filter, [ toggles the sidebar.
  const key = e => {
    if (document.body.classList.contains('modal-open') || e.ctrlKey || e.metaKey || e.altKey) return;
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    if (e.key === 'Escape' && sel && !typing) { closeDetail(); return; }
    if (typing) return;
    const rows = $$('.trow', listEl);
    const i = rows.findIndex(r => r.dataset.id === sel || r === document.activeElement);
    if (['j', 'ArrowDown', 'k', 'ArrowUp'].includes(e.key) && rows.length) {
      e.preventDefault();
      const n = Math.max(0, Math.min(rows.length - 1, i + (['j', 'ArrowDown'].includes(e.key) ? 1 : -1)));
      rows.forEach(r => { r.tabIndex = -1; r.classList.remove('focus'); }); rows[n].tabIndex = 0; rows[n].focus(); rows[n].classList.add('focus'); rows[n].scrollIntoView({ block: 'nearest' });
    }
    if (e.key === 'Enter' && document.activeElement.classList.contains('trow')) { e.preventDefault(); open(document.activeElement.dataset.id); }
    if (e.key === '/') { const q = $('#fq', listEl); if (q) { e.preventDefault(); q.focus(); } }
    if (e.key === '[') $('[data-act=collapse]', root)?.click();
  };
  document.addEventListener('keydown', key);

  const cleanup = () => { document.removeEventListener('keydown', key); panel?.destroy(); };
  // Handle in-page navigation (open a task, change view) without rebuilding the page, so list scroll and filters survive.
  cleanup.onRoute = r => {
    if (r.parts[0] !== 'workspace' || !store.wallet) return false;
    const prevView = view, prevSel = sel;
    readRoute(r);
    ws.classList.remove('nav-open');
    drawSide();
    if (view !== prevView) listEl.scrollTop = 0;
    drawList();
    if (sel !== prevSel) drawPanel();
    return true;
  };
  drawSide(); drawList(); drawPanel();
  await reload();
  if (sel) { const x = $(`.trow[data-id="${sel}"]`, listEl); x?.scrollIntoView({ block: 'nearest' }); }
  return cleanup;
}
