import { h, mount, icon, on, $, sol, shortAddr } from '../util.js';
import { api } from '../api.js';
import { href, go, replaceQuery } from '../router.js';
import { preview } from '../previews.js';
import { glyph, statLine, empty, priceLine } from '../components.js';

export async function render({ root, route }) {
  const { agents } = await api.get('catalog');
  let [a, b] = [route.query.a, route.query.b].map(id => agents.find(x => x.id === id));
  if (!a || !b || a.id === b.id) {
    mount(root, h`<div class="wrap section-top">${empty({ title: 'Pick two agents to compare', text: 'Tick “Compare” on two listings in the Marketplace.', action: h`<a class="btn primary" href="${href('/market')}">Open Marketplace</a>` })}</div>`);
    return;
  }
  const pick = (which, cur, other) => h`<label class="sel"><span class="sr">Agent ${which}</span><select data-which="${which}">${agents.filter(x => x.id !== other.id).map(x => h`<option value="${x.id}" ${x.id === cur.id ? 'selected' : ''}>${x.name}</option>`)}</select></label>`;
  const rows = [
    ['Example output', x => preview(x)],
    ['Delivers', x => x.deliverable],
    ['Best for', x => x.tagline],
    ['Limits', x => x.limits],
    ['Cost', x => priceLine(x)],
    ['Revisions', x => x.terms],
    ['Track record', x => statLine(x)],
    ['Publisher', x => x.builtin ? 'Built-in specialist' : h`<a class="mono" href="${href('/publisher/' + x.publisher)}">${shortAddr(x.publisher)}</a>`],
  ];
  mount(root, h`<div class="wrap section-top"><nav class="crumbs" aria-label="Breadcrumb"><a href="${href('/market')}">Marketplace</a>${icon('chev_r')}<span>Compare</span></nav>
    <header class="page-head"><div><p class="kicker">Compare</p><h1>${a.name} or ${b.name}?</h1><p class="sub">Output, limits and price side by side.</p></div></header>
    <div class="cmp-table" role="table"><div class="cmp-row head" role="row"><div role="columnheader"></div>${[a, b].map((x, i) => h`<div role="columnheader"><div class="cmp-title">${glyph(x)}<div><h2>${x.name}</h2>${pick(i ? 'b' : 'a', x, i ? a : b)}</div></div><a class="btn primary sm" href="${href('/agent/' + x.id)}">Open ${x.name}</a></div>`)}</div>
    ${rows.map(([label, f]) => h`<div class="cmp-row" role="row"><div role="rowheader" class="cmp-label">${label}</div>${[a, b].map(x => h`<div role="cell">${f(x)}</div>`)}</div>`)}</div></div>`);
  on(root, 'change', '[data-which]', (e, s) => { const q = { a: a.id, b: b.id }; q[s.dataset.which] = s.value; go('/compare', q); });
}
