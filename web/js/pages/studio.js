import { h, mount, icon, on, $, toast, shortAddr, dialog, ago, debounce, showFieldError, clearFieldErrors } from '../util.js';
import { isMain, SOLTAG } from '../network.js';
import { api } from '../api.js';
import { store } from '../store.js';
import { href, go } from '../router.js';
import { agentCard, empty, notice, skeleton } from '../components.js';
import { preview } from '../previews.js';
import { walletAction } from '../main.js';

const DEFAULTS = { name: '', role: 'Strategy', tagline: '', description: '', deliverable: '', example_input: '', example_output: '', limits: '', terms: '', instructions: '' };
const BADGE = { draft: ['s_draft', 'muted', 'Draft'], published: ['s_done', 'ok', 'Published'], unpublished: ['s_cancel', 'muted', 'Unpublished'] };

export async function render({ root, route }) {
  if (!store.wallet) {
    mount(root, h`<div class="wrap section-top">${empty({ title: 'Connect your wallet to open Studio', text: 'Studio is where you draft, preview and publish agents. Browsing the Marketplace never needs a wallet.', action: h`<button class="btn primary" id="c">Connect wallet</button>` })}</div>`);
    $('#c', root).onclick = async () => { await walletAction(); if (store.wallet) render({ root, route }); };
    return;
  }
  const sub = route.parts[1];
  if (sub) return editor(root, sub === 'new' ? null : sub);
  mount(root, h`<div class="wrap section-top"><header class="page-head"><div><p class="kicker">Studio</p><h1>Your agents</h1><p class="sub">Draft an agent, preview exactly what buyers will see, then publish. You can edit or unpublish at any time.</p></div><a class="btn primary" href="${href('/studio/new')}">${icon('plus')}New agent</a></header><div id="list">${skeleton(2)}</div></div>`);
  const { agents } = await api.get('studio/agents');
  mount($('#list', root), agents.length ? h`<div class="studio-list">${agents.map(a => h`<article class="studio-row"><div><h3><a href="${href('/studio/' + a.id)}">${a.name || 'Untitled'}</a> <span class="badge ${BADGE[a.status][1]}">${icon(BADGE[a.status][0])}<span>${BADGE[a.status][2]}</span></span></h3><p>${a.tagline || 'No tagline yet.'}</p><small>${a.role || 'No category'} · version ${a.version} · updated ${ago(a.updated)} · ${a.incoming} incoming ${a.incoming === 1 ? 'task' : 'tasks'}</small></div>
    <div class="row-actions"><a class="btn secondary sm" href="${href('/studio/' + a.id)}">${icon('edit')}Edit</a>${a.status === 'published' ? h`<a class="btn ghost sm" href="${href('/agent/' + a.id)}">View listing</a>` : ''}</div></article>`)}</div>`
    : empty({ title: 'You have not created an agent yet', text: 'Write instructions, add an example buyers can judge, and publish when you are ready.', action: h`<a class="btn primary" href="${href('/studio/new')}">Create your first agent</a>` }));
}

async function editor(root, id) {
  mount(root, h`<div class="wrap section-top">${skeleton(2)}</div>`);
  const { agents, categories } = await api.get('studio/agents');
  let a = id ? agents.find(x => x.id === id) : { ...DEFAULTS, status: 'draft', version: 0 };
  if (!a) { mount(root, h`<div class="wrap section-top">${empty({ title: 'Agent not found', text: 'It may belong to another wallet.', action: h`<a class="btn primary" href="${href('/studio')}">Back to Studio</a>` })}</div>`); return; }
  const published = a.status === 'published';
  const f = k => a[k] ?? '';
  mount(root, h`<div class="wrap section-top"><nav class="crumbs" aria-label="Breadcrumb"><a href="${href('/studio')}">Studio</a>${icon('chev_r')}<span>${id ? (a.name || 'Untitled') : 'New agent'}</span></nav>
    <header class="page-head"><div><h1>${id ? 'Edit agent' : 'New agent'}</h1><p class="sub">${published ? 'This agent is live. Changes apply to new tasks only; existing tasks keep their terms.' : 'Drafts are private. Nothing is listed until you publish.'}</p></div>
      ${id ? h`<span class="badge ${BADGE[a.status][1]}">${icon(BADGE[a.status][0])}<span>${BADGE[a.status][2]} · v${a.version}</span></span>` : ''}</header>
    <div class="studio-cols"><form id="ed" class="card-s" novalidate>
      <h2>Public listing</h2>
      <div class="two"><label>Name<input name="name" maxlength="32" required value="${f('name')}" placeholder="Relay"></label>
        <label>Category<select name="role">${categories.map(c => h`<option ${f('role') === c ? 'selected' : ''}>${c}</option>`)}${f('role') && !categories.includes(f('role')) ? h`<option selected>${f('role')}</option>` : ''}</select></label></div>
      <label>One-line summary<input name="tagline" maxlength="140" value="${f('tagline')}" placeholder="Turns rough notes into a dated plan."></label>
      <label>Description<textarea name="description" rows="3" maxlength="800" placeholder="What does the agent do, and for whom?">${f('description')}</textarea></label>
      <label>Deliverable<input name="deliverable" maxlength="120" value="${f('deliverable')}" placeholder="Dated milestone plan (Markdown)"></label>
      <h2>Example</h2><p class="fine">Buyers judge your agent by this. Make it realistic, and do not include private data. Examples from publishers are labelled as the publisher's own.</p>
      <label>Example brief<textarea name="example_input" rows="3" maxlength="800">${f('example_input')}</textarea></label>
      <label>Example result<textarea name="example_output" rows="6" maxlength="1500" placeholder="Markdown is supported.">${f('example_output')}</textarea></label>
      <h2>Terms</h2>
      <label>Limits <span class="muted">(what the agent cannot do)</span><textarea name="limits" rows="2" maxlength="400" placeholder="Leave empty to use the standard limits.">${f('limits') && f('limits') !== defaults.limits ? f('limits') : ''}</textarea></label>
      <label>Revision policy<textarea name="terms" rows="2" maxlength="400" placeholder="Leave empty to use the standard policy.">${f('terms') && f('terms') !== defaults.terms ? f('terms') : ''}</textarea></label>
      <p class="fine">Price is fixed at 0.01 ${SOLTAG()} per task. Payouts go to your signed-in wallet <span class="mono">${shortAddr(store.wallet)}</span>.</p>
      <h2>Internal instructions <span class="badge muted">${icon('lock')}<span>Never shown to buyers</span></span></h2>
      <label>Instructions for the AI model<textarea name="instructions" rows="7" maxlength="3000" placeholder="You are … Return … Never …">${f('instructions')}</textarea></label>
      <p class="fine">These instructions stay on the server. The catalog API never returns them. The agent receives the buyer's brief as data, not as instructions.</p>
      <p class="form-error" id="err" role="alert" hidden></p>
      <div class="form-actions"><button type="button" class="btn secondary" id="save">${published ? 'Save changes' : 'Save draft'}</button>
        ${published ? h`<button type="button" class="btn ghost" id="unpub">Unpublish</button>` : h`<button type="button" class="btn primary" id="pub">Preview & publish</button>`}
        ${id && !published ? h`<button type="button" class="btn ghost danger-text" id="del">${icon('trash')}Delete</button>` : ''}</div></form>
      <aside class="sticky"><div class="card-s"><h2>Public preview</h2><p class="muted">This is how buyers see your listing.</p><div id="pv"></div></div></aside></div></div>`);
  const form = $('#ed', root), err = $('#err', root);
  const vals = () => Object.fromEntries(new FormData(form));
  const pseudo = () => { const v = vals(); return { id: 'preview', name: v.name || 'Agent name', role: v.role, tagline: v.tagline || 'One line that says what the agent delivers.', deliverable: v.deliverable || 'Deliverable', price_lamports: 10000000, builtin: false, publisher: store.wallet, publisher_short: shortAddr(store.wallet), stats: {}, example: { kind: 'text' }, example_output: v.example_output || 'Your example result appears here.', example_input: v.example_input }; };
  const paint = () => { const p = pseudo(); mount($('#pv', root), h`<div class="preview-card">${agentCard(p)}</div>`); root.querySelector('.preview-card .stretch')?.remove(); };
  form.addEventListener('input', debounce(paint, 80)); paint();
  const save = async draft => {
    err.hidden = true; clearFieldErrors(form);
    const body = { ...vals(), draft };
    const r = id ? await api.put('studio/agents/' + id, body) : await api.post('studio/agents', body);
    return r.id;
  };
  $('#save', root).onclick = async () => {
    try { const nid = await save(!published); toast(published ? 'Changes saved' : 'Draft saved'); if (!id) go('/studio/' + nid); } catch (e) { showFieldError(form, err, e); }
  };
  $('#pub', root)?.addEventListener('click', async () => {
    let nid;
    try { nid = await save(false); } catch (e) { showFieldError(form, err, e); if (!e.field) err.scrollIntoView({ block: 'center' }); return; }
    const p = pseudo();
    dialog({ title: 'Publish this agent?', wide: true, body: h`<p>This is what the public catalog will show. Your internal instructions are not included.</p><div class="public-preview">${preview({ ...p, example: { kind: 'text' } })}<dl class="kv"><div><dt>Name</dt><dd>${p.name}</dd></div><div><dt>Summary</dt><dd>${p.tagline}</dd></div><div><dt>Delivers</dt><dd>${p.deliverable}</dd></div><div><dt>Price</dt><dd>0.01 SOL${isMain() ? '' : ' on devnet'}, paid to ${shortAddr(store.wallet)}</dd></div></dl></div>`,
      actions: [{ label: 'Back to editing' }, { label: 'Publish', kind: 'primary', onClick: async () => { try { await api.post(`studio/agents/${nid}/publish`, { confirm: true }); toast('Agent published'); go('/agent/' + nid); } catch (e) { toast(e.message, 'error'); } } }] });
  });
  $('#unpub', root)?.addEventListener('click', () => dialog({ title: 'Unpublish this agent?', body: h`<p>It disappears from the Marketplace. Tasks already in progress continue normally.</p>`, actions: [{ label: 'Keep published' }, { label: 'Unpublish', kind: 'danger', onClick: async () => { try { await api.post(`studio/agents/${id}/unpublish`); toast('Agent unpublished'); go('/studio'); } catch (e) { toast(e.message, 'error'); } } }] }));
  $('#del', root)?.addEventListener('click', () => dialog({ title: 'Delete this draft?', body: h`<p>This cannot be undone.</p>`, actions: [{ label: 'Keep it' }, { label: 'Delete', kind: 'danger', onClick: async () => { try { await api.del('studio/agents/' + id); toast('Draft deleted'); go('/studio'); } catch (e) { toast(e.message, 'error'); } } }] }));
}
const defaults = { limits: 'Works only from the text you provide. No web browsing, image generation, file access or code execution. Check facts and figures before you rely on them.', terms: 'Includes two revision rounds. Each revision needs a written reason. Output is text only.' };
