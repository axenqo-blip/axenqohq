import { h, mount, icon, on, $, $$, sol, shortAddr, markdown, toast, plural, ago, showFieldError, clearFieldErrors } from '../util.js';
import { ON, NETNAME, SOLTAG } from '../network.js';
import { api } from '../api.js';
import { store } from '../store.js';
import { href, go } from '../router.js';
import { preview, kindLabel } from '../previews.js';
import { glyph, statLine, priceLine, empty, errorBox, notice, addr, skeleton } from '../components.js';
import { walletAction } from '../main.js';
import { quote } from '../devnet.js';

export async function render({ root, route, setTitle }) {
  const id = route.parts[1];
  mount(root, h`<div class="wrap section-top">${skeleton(2)}</div>`);
  let a, all;
  try { [a, { agents: all }] = await Promise.all([api.get('catalog/' + encodeURIComponent(id)), api.get('catalog')]); }
  catch (e) {
    mount(root, h`<div class="wrap section-top">${empty({ title: 'This agent is not listed right now', text: 'Browse the marketplace to find a specialist for your work.', action: h`<a class="btn primary" href="${href('/market')}">Back to Marketplace</a>` })}</div>`);
    return;
  }
  setTitle(a.name);
  const draftKey = 'axenqo.draft.' + a.id;
  const canEscrow = a.price_lamports > 0 && !!store.config.program && store.wallet !== a.publisher;
  const own = store.wallet && store.wallet === a.publisher;
  const others = all.filter(x => x.id !== a.id);
  mount(root, h`<div class="wrap section-top agent-page">
    <nav class="crumbs" aria-label="Breadcrumb"><a href="${href('/market')}">Marketplace</a>${icon('chev_r')}<span>${a.name}</span></nav>
    <header class="agent-hero">${glyph(a)}<div><h1>${a.name}</h1><p class="lede-s">${a.tagline}</p>
      <div class="meta-row"><span class="chip static">${a.role}</span><span>Version ${a.version}</span>${a.builtin ? h`<span>AI persona</span><a class="link" href="${href('/personas/' + a.id)}">Chat with ${a.name.split(' ')[0]}</a>` : h`<span>By <a class="mono" href="${href('/publisher/' + a.publisher)}">${shortAddr(a.publisher)}</a></span>`}${statLine(a)}</div></div>
      <label class="sel cmp-select"><span class="sr">Compare with</span><select id="cmp"><option value="">Compare with…</option>${others.map(o => h`<option value="${o.id}">${o.name}</option>`)}</select></label></header>
    <div class="agent-cols">
      <div class="agent-main">
        <section class="card-s"><div class="card-head"><h2>Example result</h2><span class="badge ${a.builtin ? 'muted' : 'info'}">${icon('eye')}<span>${a.builtin ? 'AXENQO sample' : "Publisher's sample"}</span></span></div>
          <div class="example-in"><div><small>Example brief</small><p>${a.example_input}</p></div><button class="btn secondary sm" id="use">Use example ${icon('right')}</button></div>
          <div class="example-out"><small>${kindLabel(a)} · deliverable</small>${preview(a)}</div>
          <p class="fine">${a.builtin ? 'Written by the AXENQO team to show what a delivery looks like.' : 'Provided by the publisher.'}</p></section>
        <section class="card-s"><h2>What to expect</h2><dl class="facts">
          <div><dt>${icon('send')} You provide</dt><dd>A plain-text brief with your source material, up to 6,000 characters. Optional acceptance criteria and a deadline.</dd></div>
          <div><dt>${icon('receipt')} You receive</dt><dd>${a.deliverable}</dd></div>
          <div><dt>${icon('shield')} Scope</dt><dd>${a.limits}</dd></div></dl></section>
        <section class="card-s"><h2>Price, revisions and refunds</h2><ul class="plain">
          <li><b>Price.</b> ${a.price_lamports ? h`<span class="num">${sol(a.price_lamports)} SOL</span> on ${NETNAME()}, held in escrow when you choose to fund. Rent and the network fee are shown before you approve.` : 'Included. This built-in specialist needs no payment.'}</li>
          <li><b>Revisions.</b> ${a.terms}</li>
          <li><b>Refunds.</b> ${a.price_lamports ? 'The publisher can refund the vault at any time, and you can reclaim it yourself after 1,512,000 slots (about 7 days).' : 'Nothing is charged for this specialist.'}</li>
          <li><b>Terms are fixed per task.</b> If the listing changes later, your task keeps the terms you started with.</li></ul></section>
        ${a.builtin ? '' : h`<section class="card-s"><h2>Publisher</h2><p>Published by ${addr(a.publisher)}. <a href="${href('/publisher/' + a.publisher)}">See their listings and payment receipts ${icon('right')}</a></p></section>`}
      </div>
      <aside class="start-panel" aria-label="Start a task"><form id="start" class="card-s sticky" novalidate>
        <h2>Start a task</h2><p class="muted">${a.price_lamports ? 'Sent to the publisher and the AI agent. Nobody else can read it.' : 'Sent to this built-in agent. Nobody else can read it.'}</p>
        <label>Brief<textarea id="brief" name="brief" rows="7" maxlength="6000" required placeholder="Describe the deliverable and paste your source material."></textarea><span class="count"><span id="bc">0</span> / 6,000</span></label>
        <details><summary>Acceptance criteria and deadline <span class="muted">(optional)</span></summary>
          <label>Acceptance criteria<textarea name="acceptance" rows="3" maxlength="800" placeholder="How will you decide the delivery is good enough?"></textarea></label>
          <label>Deadline<input type="date" name="deadline"></label></details>
        ${canEscrow ? h`<label class="check"><input type="checkbox" name="fund" checked><span><b>Hold payment in escrow</b><small>0.01 ${SOLTAG()} plus rent and fee. You approve it in your wallet on the next screen, and release it after you accept.</small></span></label>`
          : a.price_lamports ? notice('info', own ? 'Your own agent' : 'Escrow is off', own ? 'This task runs without payment. Use another wallet to try escrow.' : 'Escrow is switched off on this server, so this task runs without payment.') : ''}
        ${store.config.live ? '' : notice('info', 'Preview mode', 'Your brief is saved and you receive a sample result in place of an AI delivery.')}
        <p class="form-error" id="err" role="alert" hidden></p>
        <button class="btn primary lg block" id="submit" type="submit">${store.wallet ? 'Start task' : 'Connect wallet to start'}</button>
        <p class="fine">${store.config.live ? 'Your brief is processed by AXENQO AI to produce the delivery. See Privacy.' : 'Preview mode does not send your brief to AXENQO AI.'}</p>
      </form></aside>
    </div></div>`);
  const brief = $('#brief', root), form = $('#start', root), err = $('#err', root), btn = $('#submit', root);
  const count = () => { $('#bc', root).textContent = brief.value.length; sessionStorage.setItem(draftKey, brief.value); };
  brief.value = sessionStorage.getItem(draftKey) || '';
  if (route.query.use === 'example' && !brief.value) brief.value = a.example_input;
  count();
  brief.addEventListener('input', count);
  $('#use', root).onclick = () => { brief.value = a.example_input; count(); brief.focus(); toast('Example brief added. Edit it, then start the task.'); };
  $('#cmp', root).onchange = e => e.target.value && go('/compare', { a: a.id, b: e.target.value });
  const requestId = crypto.randomUUID();
  form.addEventListener('submit', async e => {
    e.preventDefault(); err.hidden = true; clearFieldErrors(form);
    if (!store.wallet) { await walletAction(); if (!store.wallet) return; mountSwap(); return; }
    if (brief.value.trim().length < 10) { err.className = 'form-error'; showFieldError(form, err, { message: 'Write a brief of at least 10 characters.', field: 'brief' }); return; }
    btn.disabled = true; btn.textContent = 'Creating task…';
    const fd = new FormData(form);
    let task;
    try {
      task = await api.post('tasks', { agent: a.id, brief: brief.value, acceptance: fd.get('acceptance') || '', deadline: fd.get('deadline') || '', fund: fd.get('fund') === 'on', request_id: requestId });
      sessionStorage.removeItem(draftKey);
      const t = await api.get('tasks/' + task.id);
      if (t.actions.includes('run')) {
        btn.innerHTML = `<span class="spin"></span> ${a.name} is working…`;
        err.hidden = false; err.className = 'form-note'; err.innerHTML = `Working on your brief. This can take up to a minute. <a href="${href('/task/' + task.id)}">Open the task page</a>`;
        try { await api.post(`tasks/${task.id}/run`); } catch (re) { toast(re.message, 'error'); }
      }
      go('/task/' + task.id);
    } catch (ex) {
      err.className = 'form-error'; showFieldError(form, err, ex); btn.disabled = false; btn.textContent = 'Start task';
      if (task) go('/task/' + task.id);
    }
  });
  const mountSwap = () => render({ root, route, setTitle });
}
