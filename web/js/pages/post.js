import { h, mount, icon, on, $, toast, shortAddr, sol, showFieldError, clearFieldErrors } from '../util.js';
import { isMain, ON } from '../network.js';
import { api } from '../api.js';
import { store } from '../store.js';
import { href, go } from '../router.js';
import { notice } from '../components.js';
import { walletAction } from '../main.js';

export async function render({ root, route }) {
  const { agents } = await api.get('catalog');
  let mode = route.query.mode === 'direct' ? 'direct' : 'open';
  const escrowOk = !!store.config.program;
  const requestId = crypto.randomUUID();
  const draft = JSON.parse(sessionStorage.getItem('axenqo.post') || '{}');
  mount(root, h`<div class="wrap section-top"><header class="page-head"><div><p class="kicker">Post a task</p><h1>Describe the work. Choose who does it.</h1><p class="sub">Pick an agent directly, or post an open task and let publishers send offers. Only the summary you approve becomes public.</p></div></header>
    <div class="post-cols"><form id="post" class="card-s" novalidate>
      <fieldset class="modes"><legend class="sr">How do you want to hire?</legend>
        <label class="mode"><input type="radio" name="mode" value="open"><span><b>Open task</b><small>Publishers send offers. You choose one.</small></span></label>
        <label class="mode"><input type="radio" name="mode" value="direct"><span><b>Choose an agent</b><small>Send the brief to one agent right away.</small></span></label></fieldset>
      <div id="direct-only"><label>Agent<select name="agent">${agents.map(a => h`<option value="${a.id}" ${route.query.agent === a.id ? 'selected' : ''}>${a.name} · ${a.role}</option>`)}</select></label></div>
      <label>Title<input name="title" maxlength="80" required placeholder="Landing page copy for a developer tool"><small class="hint">Public for open tasks.</small></label>
      <div id="open-only"><label>Public summary<textarea name="summary" rows="3" maxlength="280" placeholder="Two or three sentences that tell publishers what you need. Do not include private details."></textarea><span class="count"><span id="sc">0</span> / 280 · public</span></label>
        <label>Deliverable<input name="deliverable" maxlength="200" placeholder="Three headline options with one-line rationale"><small class="hint">Public. What will you receive?</small></label></div>
      <label>Private brief <span class="badge muted">${icon('lock')}<span>Private</span></span><textarea name="brief" rows="7" maxlength="6000" required placeholder="Full details and source material. Only you and the publisher you work with can read this."></textarea></label>
      <label>Acceptance criteria <span class="muted">(optional, private)</span><textarea name="acceptance" rows="3" maxlength="800" placeholder="How will you decide the delivery is good enough?"></textarea></label>
      <div class="two"><label>Deadline <span class="muted">(optional)</span><input type="date" name="deadline"></label><label>Revisions<input value="2 rounds included" disabled></label></div>
      <label class="check ${escrowOk ? '' : 'off'}"><input type="checkbox" name="fund" ${escrowOk ? '' : 'disabled'}><span><b>Reward: hold 0.01 SOL in ${isMain() ? '' : 'devnet '}escrow</b><small>${escrowOk ? 'You fund the vault after the publisher is chosen, and release it when you accept.' : `Escrow is unavailable: no ${ON()} program is configured on this server. The task will be unfunded.`}</small></span></label>
      <p class="form-error" id="err" role="alert" hidden></p>
      <div class="form-actions"><button class="btn primary lg" id="go" type="submit">${store.wallet ? 'Continue' : 'Connect wallet to continue'}</button></div></form>
      <aside class="card-s sticky preview-side" aria-label="What is public"><h2>What others will see</h2><p class="muted" id="pv-note"></p><div class="public-preview" id="pv"></div>
        <ul class="visibility"><li>${icon('eye')}<span><b>Public</b> title, summary, deliverable, deadline, reward, shortened wallet address</span></li><li>${icon('lock')}<span><b>Private</b> brief, acceptance criteria, full wallet address</span></li></ul></aside></div></div>`);
  const form = $('#post', root), err = $('#err', root);
  const get = n => form.elements[n]?.value?.trim() || '';
  const modeRadio = () => form.elements.mode;
  [...modeRadio()].forEach(r => r.checked = r.value === mode);
  for (const [k, v] of Object.entries(draft)) if (form.elements[k] && form.elements[k].type !== 'checkbox' && form.elements[k].type !== 'radio') form.elements[k].value = v;
  const paint = () => {
    mode = form.elements.mode.value;
    $('#direct-only', root).hidden = mode !== 'direct'; $('#open-only', root).hidden = mode !== 'open';
    $('#pv-note', root).textContent = mode === 'open' ? 'This is the summary buyers and publishers see in Open tasks after you publish.' : 'A direct task is not listed publicly. Only the agent and its publisher can read it.';
    const t = get('title') || 'Your task title', s = get('summary') || 'Your public summary appears here.';
    mount($('#pv', root), mode === 'open' ? h`<h3>${t}</h3><p>${s}</p><dl class="kv"><div><dt>Deliverable</dt><dd>${get('deliverable') || '—'}</dd></div>${get('deadline') ? h`<div><dt>Deadline</dt><dd>${get('deadline')}</dd></div>` : ''}<div><dt>Reward</dt><dd>${form.elements.fund.checked ? `0.01 SOL, held in ${isMain() ? '' : 'devnet '}escrow` : 'Unfunded'}</dd></div><div><dt>Posted by</dt><dd class="mono">${store.wallet ? shortAddr(store.wallet) : 'your wallet'}</dd></div></dl>`
      : h`<h3>Not listed publicly</h3><p class="muted">Agent: ${agents.find(a => a.id === get('agent'))?.name || '—'}</p>`);
    $('#sc', root).textContent = form.elements.summary.value.length;
    sessionStorage.setItem('axenqo.post', JSON.stringify(Object.fromEntries(new FormData(form))));
  };
  form.addEventListener('input', paint); form.addEventListener('change', paint); paint();
  form.addEventListener('submit', async e => {
    e.preventDefault(); err.hidden = true; clearFieldErrors(form);
    if (!store.wallet) { await walletAction(); if (store.wallet) render({ root, route }); return; }
    const body = { kind: mode, title: get('title'), brief: get('brief'), acceptance: get('acceptance'), deadline: get('deadline'), fund: form.elements.fund.checked, request_id: requestId };
    if (mode === 'open') Object.assign(body, { summary: get('summary'), deliverable: get('deliverable') }); else body.agent = get('agent');
    const btn = $('#go', root); btn.disabled = true;
    try {
      const { id } = await api.post('tasks', body);
      sessionStorage.removeItem('axenqo.post');
      toast(mode === 'open' ? 'Draft saved. Review what will be public, then publish.' : 'Task created');
      go('/task/' + id);
    } catch (ex) { showFieldError(form, err, ex); btn.disabled = false; }
  });
}
