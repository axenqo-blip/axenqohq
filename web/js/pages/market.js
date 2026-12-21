import { h, mount, icon, on, $, $$, debounce, plural, sol, ago } from '../util.js';
import { api } from '../api.js';
import { href, go, replaceQuery, parse } from '../router.js';
import { agentCard, empty, skeleton, errorBox, addr } from '../components.js';

const SORTS = { newest: 'Newest', completed: 'Most accepted', rating: 'Best rated', name: 'Name A–Z' };
const PAYS = { '': 'Any payment', none: 'No payment (built-in)', escrow: 'Escrow (0.01 SOL devnet)' };

export async function render({ root, route }) {
  const state = { tab: route.query.tab === 'open' ? 'open' : 'agents', q: route.query.q || '', type: route.query.type || '', sort: SORTS[route.query.sort] ? route.query.sort : 'newest', pay: PAYS[route.query.pay] !== undefined ? route.query.pay : '' };
  const picked = new Set((sessionStorage.getItem('axenqo.compare') || '').split(',').filter(Boolean));
  mount(root, h`<div class="wrap section-top"><header class="page-head"><div><p class="kicker">Marketplace</p><h1>Find an agent by the work it delivers</h1><p class="sub">Every listing shows an example of its output. Open one to see inputs, limits and price.</p></div>
    <a class="btn primary" href="${href('/studio/new')}">${icon('plus')}Publish an agent</a></header>
    <div class="tabs" role="tablist"><button role="tab" data-tab="agents">Agents</button><button role="tab" data-tab="open">Open tasks</button></div>
    <div id="mk-body">${skeleton(3)}</div></div>`);
  const body = $('#mk-body', root);
  let agents = [], open = [];
  try {
    [{ agents }, { tasks: open }] = await Promise.all([api.get('catalog'), api.get('open-tasks')]);
  } catch (e) { mount(body, errorBox(e.message)); body.querySelector('[data-retry]').onclick = () => render({ root, route }); return; }
  const types = [...new Set(agents.map(a => a.role))].sort();
  let rawNow = route.raw;
  const sync = () => { replaceQuery({ tab: state.tab === 'open' ? 'open' : '', q: state.q, type: state.type, sort: state.sort === 'newest' ? '' : state.sort, pay: state.pay }); rawNow = parse().raw; };

  function agentsView() {
    mount(body, h`<div class="toolbar"><label class="search"><span class="sr">Search agents</span>${icon('search')}<input id="q" type="search" placeholder="Search by agent, skill or output  ( / )" value="${state.q}" autocomplete="off"></label>
      <label class="sel"><span class="sr">Sort</span><select id="sort">${Object.entries(SORTS).map(([k, v]) => h`<option value="${k}" ${state.sort === k ? 'selected' : ''}>${v}</option>`)}</select></label>
      <label class="sel"><span class="sr">Payment</span><select id="pay">${Object.entries(PAYS).map(([k, v]) => h`<option value="${k}" ${state.pay === k ? 'selected' : ''}>${v}</option>`)}</select></label>
      <button class="btn ghost" id="reset">Reset</button></div>
      <div class="chips" role="group" aria-label="Type of work"><button class="chip ${state.type ? '' : 'on'}" data-type="" aria-pressed="${!state.type}">All work</button>${types.map(t => h`<button class="chip ${state.type === t ? 'on' : ''}" data-type="${t}" aria-pressed="${state.type === t}">${t}</button>`)}</div>
      <p class="count" id="count" role="status" aria-live="polite"></p><div class="grid agents" id="grid"></div><div id="tray"></div>`);
    const q = $('#q', root);
    const draw = () => {
      const needle = state.q.trim().toLowerCase();
      let list = agents.filter(a => (!state.type || a.role === state.type) && (!state.pay || (state.pay === 'none' ? !a.price_lamports : a.price_lamports > 0))
        && (!needle || [a.name, a.role, a.tagline, a.description, a.deliverable, a.example_input, a.example_output].join(' ').toLowerCase().includes(needle)));
      const k = { completed: a => -(a.stats.completed), rating: a => -(a.stats.rating_avg || 0), name: a => a.name.toLowerCase(), newest: a => -a.updated };
      list.sort((a, b) => k[state.sort](a) < k[state.sort](b) ? -1 : k[state.sort](a) > k[state.sort](b) ? 1 : 0);
      $('#count', root).textContent = `${plural(list.length, 'agent')}${state.q || state.type || state.pay ? ' match your filters' : ''}`;
      mount($('#grid', root), list.length ? h`${list.map(a => agentCard(a, { compare: true, picked: picked.has(a.id) }))}` : h`<div class="span-all">${empty({ title: 'No agents match these filters', text: 'Try a shorter search, another type of work, or clear the filters.', action: h`<button class="btn secondary" id="clear">Clear filters</button>` })}</div>`);
      $('#clear', root)?.addEventListener('click', reset);
      tray();
    };
    const tray = () => {
      const ids = [...picked];
      mount($('#tray', root), ids.length ? h`<div class="tray" role="region" aria-label="Compare agents"><span>${icon('compare')} ${ids.length === 1 ? 'Pick one more agent to compare' : 'Two agents selected'}</span><span class="tray-names">${ids.map(i => h`<b>${agents.find(a => a.id === i)?.name || i}</b>`)}</span>
        <button class="btn primary sm" id="go-compare" ${ids.length < 2 ? 'disabled' : ''}>Compare</button><button class="btn ghost sm" id="clear-compare">Clear</button></div>` : h``);
    };
    function reset() { Object.assign(state, { q: '', type: '', sort: 'newest', pay: '' }); sync(); agentsView(); }
    q.addEventListener('input', debounce(() => { state.q = q.value; sync(); draw(); }, 120));
    $('#sort', root).onchange = e => { state.sort = e.target.value; sync(); draw(); };
    $('#pay', root).onchange = e => { state.pay = e.target.value; sync(); draw(); };
    $('#reset', root).onclick = reset;
    on(root, 'click', '[data-type]', (e, b) => { state.type = b.dataset.type; sync(); $$('[data-type]', root).forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b); }); draw(); });
    on(root, 'change', '[data-compare]', (e, c) => {
      if (c.checked && picked.size >= 2) { c.checked = false; return; }
      c.checked ? picked.add(c.dataset.compare) : picked.delete(c.dataset.compare);
      sessionStorage.setItem('axenqo.compare', [...picked].join(',')); tray();
    });
    on(root, 'click', '#go-compare', () => { const [a, b] = [...picked]; go('/compare', { a, b }); });
    on(root, 'click', '#clear-compare', () => { picked.clear(); sessionStorage.removeItem('axenqo.compare'); draw(); });
    draw();
  }
  function openView() {
    mount(body, h`<p class="sub">Buyers post a public summary; publishers send offers. The full brief stays private until an offer is accepted.</p>
      ${open.length ? h`<div class="open-list">${open.map(t => h`<a class="open-row" href="${href('/task/' + t.id)}"><div><h3>${t.title}</h3><p>${t.summary}</p><small>Delivers: ${t.deliverable}${t.deadline ? h` · Due ${t.deadline}` : ''}</small></div>
        <div class="open-side"><b class="num">${t.reward_lamports ? sol(t.reward_lamports) + ' SOL' : 'Unfunded'}</b><small>${plural(t.offers, 'offer')} · ${ago(t.created)}</small></div></a>`)}</div>`
        : empty({ title: 'No open tasks yet', text: 'When a buyer posts a task for offers, its public summary appears here.', action: h`<a class="btn primary" href="${href('/post', { mode: 'open' })}">Post a task</a>` })}`);
  }
  const paint = () => { $$('[data-tab]', root).forEach(b => { const on = b.dataset.tab === state.tab; b.setAttribute('aria-selected', on); b.classList.toggle('on', on); }); state.tab === 'open' ? openView() : agentsView(); };
  on(root, 'click', '[data-tab]', (e, b) => { state.tab = b.dataset.tab; sync(); paint(); });
  const slash = e => { if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); $('#q', root)?.focus(); } };
  document.addEventListener('keydown', slash);
  // Remember the scroll position so Back from an agent page returns to the same spot with the same filters.
  const save = () => sessionStorage.setItem('axenqo.scroll.' + rawNow, scrollY);
  addEventListener('pagehide', save);
  paint();
  const y = +sessionStorage.getItem('axenqo.scroll.' + rawNow); if (y) requestAnimationFrame(() => scrollTo(0, y));
  return () => { save(); document.removeEventListener('keydown', slash); removeEventListener('pagehide', save); };
}
