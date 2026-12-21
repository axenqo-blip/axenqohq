// The task detail view, shared by the standalone page and the workspace side panel.
import { isMain, ON, NETNAME, SOLTAG } from './network.js';
import { h, mount, icon, on, $, markdown, dialog, toast, sol, ago, fmtTime, fmtDateTimeFull, shortAddr, plural } from './util.js';
import { api } from './api.js';
import { store } from './store.js';
import { statusBadge, payBadge, idChip, addr, notice, errorBox, skeleton } from './components.js';
import { execute, quote, report, resumePending, waitForConfirmation, explorerAddr, explorerTx } from './devnet.js';
import { walletAction } from './main.js';

const EVENT = { created: 'Task created', published: 'Published', offer: 'Offer received', offer_accepted: 'Offer accepted', awaiting_funding: 'Awaiting funding', run_started: 'Agent started', delivered: 'Delivery submitted',
  revision_requested: 'Revision requested', accepted: 'Delivery accepted', cancelled: 'Cancelled', failed: 'Failed', rated: 'Reviewed', migrated: 'Imported', payment_failed: 'Payment failed',
  payment_fund_submitted: 'Funding submitted', payment_fund_confirmed: 'Funding confirmed', payment_release_submitted: 'Release submitted', payment_release_confirmed: 'Payment released',
  payment_refund_submitted: 'Refund submitted', payment_refund_confirmed: 'Refund confirmed' };
const EVENT_ICON = { accepted: 'check', delivered: 'send', revision_requested: 's_rev', failed: 'alert', cancelled: 's_cancel', payment_failed: 'alert' };
const SOURCE = { ai: ['AI agent', 'sparkle'], manual: ['Publisher', 'user'], preview: ['Preview placeholder', 'eye'] };
const SIG = /^[1-9A-HJ-NP-Za-km-z]{80,90}$/;

const moneyLine = t => {
  const v = t.vault ? h` <a class="mono" target="_blank" rel="noopener" href="${explorerAddr(t.vault)}">${shortAddr(t.vault)} ${icon('external')}</a>` : '';
  if (!t.escrow) return h`${icon('receipt')}<span>No escrow on this task. No funds are involved.</span>`;
  return ({
    none: h`${icon('s_fund')}<span>Not funded yet. <b>0.01 ${SOLTAG()}</b> will be held in a vault that only the program can release.</span>`,
    submitted: h`${icon('clock')}<span>Funding submitted. Waiting for ${ON()} confirmation.</span>`,
    funded: h`${icon('lock')}<span><b>0.01 ${SOLTAG()}</b> is held in vault${v}. It moves only on release or refund.</span>`,
    released: h`${icon('check')}<span><b>0.01 ${SOLTAG()}</b> was released to the publisher. Vault${v}</span>`,
    refunded: h`${icon('refresh')}<span><b>0.01 ${SOLTAG()}</b> was refunded to the buyer. Vault${v}</span>`,
    failed: h`${icon('alert')}<span>The last funding attempt did not complete and no funds moved. You can try again.</span>`,
  })[t.payment_status];
};

export function mountTask(root, taskId, { compact = false, onChange = () => {}, onMissing } = {}) {
  let t, tab = '', version = 0, timer = 0, dead = false, busy = false;

  const load = async quiet => {
    try { t = await api.get('tasks/' + encodeURIComponent(taskId)); }
    catch (e) {
      if (dead) return;
      if (e.status === 404 && onMissing) return onMissing();
      mount(root, h`<div class="pad">${errorBox(e.status === 404 ? 'This task is not available to this wallet. Switch wallets or open it from your Workspace.' : e.message)}</div>`);
      $('[data-retry]', root)?.addEventListener('click', () => load());
      return;
    }
    if (dead) return;
    draw(quiet);
    onChange(t);
    clearTimeout(timer);
    const pending = !t.public_only && t.payments?.some(p => p.status === 'submitted');
    if (!t.public_only && (t.ai_running || pending)) {
      timer = setTimeout(async () => { if (dead) return; if (!document.hidden && pending) await api.post(`tasks/${taskId}/payments/refresh`).catch(() => {}); load(true); }, 4000);
    }
  };
  const act = async (fn, okMessage) => {
    if (busy) return;
    busy = true; root.classList.add('busy');
    try { await fn(); if (okMessage) toast(okMessage); } catch (e) { toast(e.message, 'error'); }
    busy = false; root.classList.remove('busy');
    await load(true);
  };

  function draw(quiet) {
    if (t.public_only) return drawPublic();
    const n = t.next, mine = n.actor === t.role;
    const tabs = [['delivery', 'Delivery', t.versions.length || ''], ['brief', 'Brief', ''], t.kind === 'open' ? ['offers', 'Offers', t.offers.length || ''] : null, ['activity', 'Activity', t.events.length], ['payment', 'Payment', t.payments.length || '']].filter(Boolean);
    if (!tab || !tabs.some(x => x[0] === tab)) tab = t.status === 'awaiting_funding' ? 'payment' : t.status === 'open' || t.status === 'draft' ? (t.kind === 'open' ? 'offers' : 'brief') : 'delivery';
    if (!version || version > t.versions.length) version = t.versions.length;
    const scroll = root.querySelector('.task-scroll')?.scrollTop || 0;
    mount(root, h`<div class="task ${compact ? 'compact' : ''}">
      <header class="task-head"><div class="row">${idChip(t.id)}${statusBadge(t.status)}${payBadge(t.payment_status)}${t.ai_running ? h`<span class="badge info"><span class="spin dark"></span><span>Agent working</span></span>` : ''}</div>
        <h1>${t.title || 'Untitled task'}</h1>
        <dl class="parties"><div><dt>Buyer</dt><dd>${addr(t.buyer)}${t.role === 'buyer' ? h` <small class="you">you</small>` : ''}</dd></div>
          <div><dt>Publisher</dt><dd>${t.publisher ? h`${addr(t.publisher)}${t.role === 'publisher' ? h` <small class="you">you</small>` : ''}` : h`<span class="muted">${t.agent.name ? 'Built-in agent' : 'Not chosen yet'}</span>`}</dd></div>
          <div><dt>Agent</dt><dd>${t.agent.name || '—'}</dd></div><div><dt>Updated</dt><dd title="${fmtDateTimeFull(t.updated)}">${ago(t.updated)}</dd></div>${t.deadline ? h`<div><dt>Deadline</dt><dd>${t.deadline}</dd></div>` : ''}</dl></header>
      <section class="next ${mine ? 'mine' : ''}" aria-label="Next step"><div class="next-who">${mine ? 'Your move' : n.actor === 'system' ? 'In progress' : n.actor ? `Waiting for the ${n.actor}` : 'Up to date'}</div>
        <div class="next-what"><b>${n.label}</b>${t.error && t.status === 'failed' ? h`<p class="err">${t.error}</p>` : ''}</div><div class="next-act">${primary()}${t.actions.includes('cancel') ? h`<button class="btn ghost" data-act="cancel">Cancel task</button>` : ''}</div></section>
      <p class="money">${moneyLine(t)}</p>
      <div class="tabs sm" role="tablist">${tabs.map(([k, l, c]) => h`<button role="tab" data-tab="${k}" aria-selected="${tab === k}" class="${tab === k ? 'on' : ''}">${l}${c !== '' ? h`<span class="cnt">${c}</span>` : ''}</button>`)}</div>
      <div class="task-scroll"><div class="tabpane" role="tabpanel">${pane()}</div></div></div>`);
    const sc = root.querySelector('.task-scroll');
    if (sc && quiet) sc.scrollTop = scroll;
  }

  function primary() {
    const a = t.actions, btns = [];
    const B = (act, label, kind = 'primary') => btns.push(h`<button class="btn ${kind}" data-act="${act}">${label}</button>`);
    if (a.includes('publish')) B('publish', 'Review & publish');
    if (a.includes('fund')) B('fund', 'Fund escrow');
    if (a.includes('run')) B('run', t.status === 'revision_requested' ? 'Run the revision' : t.status === 'failed' ? 'Run it again' : t.status === 'preview' ? 'Run with AI' : 'Start the agent');
    if (a.includes('deliver')) B('deliver-focus', t.status === 'revision_requested' ? 'Submit a new version' : 'Write the delivery', a.includes('run') ? 'secondary' : 'primary');
    if (a.includes('accept')) B('accept', 'Accept delivery');
    if (a.includes('revise')) B('revise', 'Request revision', 'secondary');
    if (a.includes('release')) B('release', 'Release payment');
    if (t.kind === 'open' && t.status === 'open' && t.role === 'buyer' && t.offers.some(o => o.status === 'pending')) B('go-offers', `Review ${plural(t.offers.length, 'offer')}`);
    return h`${btns}`;
  }

  function pane() {
    if (tab === 'brief') return briefPane();
    if (tab === 'activity') return h`<ol class="events">${t.events.slice().reverse().map(e => h`<li class="ev ${e.type}">${icon(EVENT_ICON[e.type] || 's_open')}<div><b>${EVENT[e.type] || e.type}</b> <small>${e.role} · ${ago(e.at)}</small>${e.detail && !SIG.test(e.detail) ? (e.type === 'revision_requested' ? h`<blockquote>${e.detail}</blockquote>` : h`<p>${e.detail}</p>`) : ''}</div></li>`)}</ol>`;
    if (tab === 'offers') return offers();
    if (tab === 'payment') return payment();
    return delivery();
  }
  const briefPane = () => h`<section><h3>Brief ${t.role === 'publisher' ? '' : h`<span class="badge muted">${icon('lock')}<span>Private</span></span>`}</h3><div class="quote">${t.brief}</div>
      ${t.acceptance ? h`<h3>Acceptance criteria</h3><div class="quote">${t.acceptance}</div>` : ''}${t.summary ? h`<h3>Public summary</h3><div class="quote">${t.summary}</div>` : ''}
      <h3>Terms for this task</h3><dl class="kv"><div><dt>Deliverable</dt><dd>${t.deliverable || '—'}</dd></div><div><dt>Revisions</dt><dd>${t.revisions} of ${t.revision_limit} used</dd></div>${t.terms.terms ? h`<div><dt>Agreed terms</dt><dd>${t.terms.terms}</dd></div>` : ''}${t.terms.agent_version ? h`<div><dt>Agent version</dt><dd>${t.terms.agent} v${t.terms.agent_version}</dd></div>` : ''}<div><dt>Created</dt><dd>${fmtDateTimeFull(t.created)}</dd></div></dl>
      <p class="fine">Terms are copied when the task is created. Later edits to the listing do not change them.</p></section>`;

  function delivery() {
    const v = t.versions[version - 1];
    const form = t.actions.includes('deliver') ? h`<form class="deliver" data-form="deliver"><h3>${t.status === 'revision_requested' ? 'Submit a new version' : 'Write the delivery'}</h3><textarea name="content" rows="8" minlength="10" maxlength="20000" required placeholder="Paste or write the finished work. Markdown is supported."></textarea><button class="btn primary">Submit delivery</button></form>` : '';
    const rev = t.events.filter(e => e.type === 'revision_requested').slice(-1)[0];
    return h`${t.status === 'revision_requested' && rev ? notice('warn', 'Revision requested', rev.detail) : ''}
      ${v ? h`${t.versions.length > 1 ? h`<div class="vbar" role="group" aria-label="Versions">${t.versions.map(x => h`<button class="chip ${x.n === version ? 'on' : ''}" data-ver="${x.n}" aria-pressed="${x.n === version}">Version ${x.n}</button>`)}</div>` : ''}
        <div class="vmeta"><span class="badge outline ${v.source === 'preview' ? 'muted' : 'info'}">${icon(SOURCE[v.source][1])}<span>${SOURCE[v.source][0]}</span></span><small>${fmtTime(v.created)}</small><button class="btn ghost sm" data-copy="${v.content}">${icon('copy')}Copy</button></div>
        <article class="deliverable ${v.source === 'preview' ? 'is-preview' : ''}">${markdown(v.content)}</article>`
      : h`<div class="empty small"><p>${t.status === 'awaiting_funding' ? 'The work starts after the escrow is funded.' : t.status === 'open' || t.status === 'draft' ? 'Your delivery appears here once a publisher is chosen.' : t.ai_running ? 'The agent is working on your brief…' : 'Your delivery appears here when it is ready.'}</p></div>`}
      ${form}${t.actions.includes('rate') ? rateForm() : t.rating ? notice('ok', `Reviewed ${t.rating.stars} of 5`, t.rating.comment || 'Thanks for your review.') : ''}`;
  }
  const rateForm = () => h`<form class="rate" data-form="rate"><h3>Rate this delivery</h3><div class="stars" role="radiogroup" aria-label="Rating">${[1, 2, 3, 4, 5].map(i => h`<label><input type="radio" name="stars" value="${i}" required><span title="${i} of 5">${icon('star')}</span></label>`)}</div><textarea name="comment" rows="2" maxlength="500" placeholder="Optional: what stood out?"></textarea><button class="btn secondary">Submit review</button><p class="fine">One review per task. It counts toward the agent's rating because you accepted a real delivery.</p></form>`;

  function offers() {
    if (t.role === 'publisher') return h`<p>Your offer was accepted.</p>`;
    if (t.status === 'draft') return h`<div class="empty small"><p>This task is a draft and nothing is public yet. Publish it to receive offers.</p></div>`;
    if (!t.offers.length) return h`<div class="empty small"><p>Offers appear here. Publishers find your task under Open tasks in the Marketplace.</p></div>`;
    return h`<ul class="offers">${t.offers.map(o => h`<li class="offer ${o.status}"><div class="offer-head">${addr(o.publisher)}${o.agent_name ? h`<span class="chip static">${o.agent_name}</span>` : ''}${o.status !== 'pending' ? h`<span class="badge ${o.status === 'accepted' ? 'ok' : 'muted'}"><span>${o.status}</span></span>` : ''}<small>${ago(o.created)}</small></div><p>${o.message}</p>
      ${o.status === 'pending' && t.status === 'open' ? h`<button class="btn secondary sm" data-offer="${o.id}">Accept this offer</button>` : ''}</li>`)}</ul>`;
  }

  function payment() {
    const pend = t.payments.some(p => p.status === 'submitted');
    const names = { fund: 'Fund vault', release: 'Release to publisher', refund: 'Refund to buyer' };
    return h`<section class="pay">      ${t.escrow ? h`<dl class="kv"><div><dt>Network</dt><dd>${NETNAME()}</dd></div><div><dt>Amount held</dt><dd class="num">0.01 SOL</dd></div><div><dt>Vault</dt><dd>${t.vault ? h`<a class="mono wrap-anywhere" target="_blank" rel="noopener" href="${explorerAddr(t.vault)}">${t.vault} ${icon('external')}</a>` : '—'}</dd></div><div><dt>Program</dt><dd class="mono">${t.program ? shortAddr(t.program) : 'Not configured'}</dd></div></dl>` : ''}
      <div class="pay-actions">${t.actions.includes('fund') ? h`<button class="btn primary" data-act="fund">Fund escrow</button>` : ''}${t.actions.includes('release') ? h`<button class="btn primary" data-act="release">Release payment</button>` : ''}${t.actions.includes('refund') ? h`<button class="btn secondary" data-act="refund">${t.role === 'buyer' ? 'Reclaim funds' : 'Refund the buyer'}</button>` : ''}${pend ? h`<button class="btn ghost" data-act="sync">${icon('refresh')}Check status</button>` : ''}</div>
      ${t.actions.includes('refund') && t.role === 'buyer' ? h`<p class="fine">You can reclaim the vault yourself after 1,512,000 slots (about 7 days), or sooner if the publisher refunds.</p>` : ''}
      <h3>Transactions</h3>${t.payments.length ? h`<ul class="tx">${t.payments.map(p => h`<li><span class="badge outline ${p.status === 'confirmed' ? 'ok' : p.status === 'failed' ? 'bad' : 'warn'}"><span>${({ confirmed: 'Confirmed', failed: 'Failed', submitted: 'Submitted' })[p.status]}</span></span><div><b>${names[p.kind]}</b><small>${p.block_time ? fmtDateTimeFull(p.block_time) : fmtTime(p.created)}${p.slot ? ' · slot ' + p.slot.toLocaleString() : ''}</small>
        <p class="sigline"><a class="mono" target="_blank" rel="noopener" href="${p.explorer}">${p.signature.slice(0, 10)}…${p.signature.slice(-8)} ${icon('external')}</a><button class="icon-btn" data-copy="${p.signature}" aria-label="Copy signature">${icon('copy')}</button></p>${p.status !== 'confirmed' ? h`<p class="fine">${p.detail}</p>` : ''}</div></li>`)}</ul>` : h`<p class="muted">No transactions yet.</p>`}
      ${t.escrow && t.role ? h`<details class="recover"><summary>I already sent a transaction</summary><form data-form="link"><p class="fine">If you approved a transaction in your wallet but this page never recorded it, paste its signature. AXENQO verifies it on ${ON()} and does not send anything.</p>
        <label>Action<select name="kind"><option value="fund">Fund vault</option><option value="release">Release</option><option value="refund">Refund</option></select></label><label>Signature<input name="signature" required autocomplete="off" spellcheck="false" placeholder="Transaction signature"></label><button class="btn secondary sm">Verify and link</button></form></details>` : ''}</section>`;
  }

  function drawPublic() {
    mount(root, h`<div class="task ${compact ? 'compact' : ''}"><header class="task-head"><div class="row">${idChip(t.id)}${statusBadge(t.status)}${t.escrow ? h`<span class="badge outline info">${icon('lock')}<span>Escrow available</span></span>` : ''}</div><h1>${t.title}</h1>
      <p class="sub">Public summary posted by <span class="mono">${t.buyer_short}</span>. The full brief stays private until an offer is accepted.</p></header>
      <section><h3>Summary</h3><div class="quote">${t.summary}</div><dl class="kv"><div><dt>Deliverable</dt><dd>${t.deliverable}</dd></div>${t.deadline ? h`<div><dt>Deadline</dt><dd>${t.deadline}</dd></div>` : ''}<div><dt>Reward</dt><dd class="num">${t.reward_lamports ? sol(t.reward_lamports) + ` SOL (${isMain() ? '' : 'devnet '}escrow)` : 'Unfunded'}</dd></div><div><dt>Offers so far</dt><dd>${t.offers}</dd></div></dl></section>
      <section><h3>${t.my_offer ? 'Your offer' : 'Send an offer'}</h3>${store.wallet ? h`<form data-form="offer"><label>Message to the buyer<textarea name="message" rows="4" minlength="20" maxlength="800" required placeholder="What will you deliver, and how soon?">${t.my_offer?.message || ''}</textarea></label><label>Deliver with one of your agents <span class="muted">(optional)</span><select name="agent_id"><option value="">No agent. I will deliver by hand</option></select></label><button class="btn primary">${t.my_offer ? 'Update offer' : 'Send offer'}</button><p class="fine">Only one offer can be accepted. You see the full brief only if the buyer accepts yours.</p></form>` : h`<p>Connect your wallet to send an offer.</p><button class="btn primary" data-wallet-go>Connect wallet</button>`}</section></div>`);
    if (store.wallet) api.get('studio/agents').then(({ agents }) => {
      const sel = $('[name=agent_id]', root);
      if (sel) agents.filter(x => x.status === 'published').forEach(x => sel.append(Object.assign(document.createElement('option'), { value: x.id, textContent: x.name, selected: x.id === t.my_offer?.agent_id })));
    }).catch(() => {});
  }

  // ---------------------------------------------------------------- interactions
  on(root, 'click', '[data-tab]', (e, b) => { tab = b.dataset.tab; draw(true); });
  on(root, 'click', '[data-ver]', (e, b) => { version = +b.dataset.ver; draw(true); });
  on(root, 'click', '[data-wallet-go]', async () => { await walletAction(); load(); });
  on(root, 'click', '[data-act]', (e, b) => {
    const a = b.dataset.act;
    if (a === 'go-offers') { tab = 'offers'; draw(true); }
    else if (a === 'deliver-focus') { tab = 'delivery'; draw(true); root.querySelector('.deliver textarea')?.focus(); }
    else if (a === 'run') act(async () => { b.disabled = true; b.innerHTML = '<span class="spin"></span> Working…'; await api.post(`tasks/${t.id}/run`); }, 'Delivery ready for review');
    else if (a === 'accept') confirmDialog({ title: 'Accept this delivery?', text: 'Accepting closes the review. If the task is funded, you can then release the payment to the publisher.', ok: 'Accept delivery', run: () => act(() => api.post(`tasks/${t.id}/review`, { decision: 'accept' }), 'Delivery accepted') });
    else if (a === 'revise') reviseDialog();
    else if (a === 'cancel') confirmDialog({ title: 'Cancel this task?', text: 'This cannot be undone. Funds held in escrow must be refunded first.', ok: 'Cancel task', danger: true, run: () => act(() => api.post(`tasks/${t.id}/cancel`), 'Task cancelled') });
    else if (a === 'publish') publishDialog();
    else if (a === 'sync') act(() => api.post(`tasks/${t.id}/payments/refresh`), 'Status refreshed');
    else if (['fund', 'release', 'refund'].includes(a)) paymentDialog(a);
  });
  on(root, 'click', '[data-offer]', (e, b) => confirmDialog({ title: 'Accept this offer?', text: 'Only one offer can be accepted. Other publishers will lose access to this task.', ok: 'Accept offer', run: () => act(() => api.post(`tasks/${t.id}/offers/${b.dataset.offer}/accept`), 'Offer accepted') }));
  root.addEventListener('submit', e => {
    const f = e.target.closest('[data-form]');
    if (!f) return;
    e.preventDefault();
    const fd = Object.fromEntries(new FormData(f)), kind = f.dataset.form;
    if (kind === 'deliver') act(() => api.post(`tasks/${t.id}/deliver`, { content: fd.content }), 'Delivery submitted');
    if (kind === 'rate') act(() => api.post(`tasks/${t.id}/rating`, { stars: +fd.stars, comment: fd.comment }), 'Thanks for your review');
    if (kind === 'offer') act(() => api.post(`tasks/${t.id}/offers`, { message: fd.message, agent_id: fd.agent_id }), 'Offer sent');
    if (kind === 'link') act(async () => { await report(t.id, fd.kind, fd.signature.trim()); await api.post(`tasks/${t.id}/payments/refresh`); }, `Transaction linked. Verifying on ${ON()}…`);
  });

  function confirmDialog({ title, text, ok, danger, run }) {
    dialog({ title, body: h`<p>${text}</p>`, actions: [{ label: 'Not now' }, { label: ok, kind: danger ? 'danger' : 'primary', onClick: run }] });
  }
  function reviseDialog() {
    dialog({ title: 'Request a revision', body: h`<p>Explain what should change. The publisher and agent will see this reason. You have used ${t.revisions} of ${t.revision_limit} revisions.</p><label>What should change?<textarea id="reason" rows="5" maxlength="1500" autofocus placeholder="For example: add an owner to each milestone and shorten the summary."></textarea></label><p class="form-error" id="rerr" hidden></p>`,
      actions: [{ label: 'Cancel' }, { label: 'Send request', kind: 'primary', keepOpen: true, onClick: async (dlg, btn) => {
        const reason = $('#reason', dlg.root).value.trim(), er = $('#rerr', dlg.root);
        if (reason.length < 10) { er.textContent = 'Write at least 10 characters so the revision is actionable.'; er.hidden = false; return; }
        btn.disabled = true;
        try { await api.post(`tasks/${t.id}/review`, { decision: 'revise', reason }); dlg.close(); toast('Revision requested'); await load(true); }
        catch (ex) { er.textContent = ex.message; er.hidden = false; btn.disabled = false; }
      } }] });
  }
  function publishDialog() {
    dialog({ title: 'Publish this task?', wide: true, body: h`<p>This is exactly what anyone can see in the Marketplace:</p>
      <div class="public-preview"><h3>${t.title}</h3><p>${t.summary}</p><dl class="kv"><div><dt>Deliverable</dt><dd>${t.deliverable}</dd></div>${t.deadline ? h`<div><dt>Deadline</dt><dd>${t.deadline}</dd></div>` : ''}<div><dt>Reward</dt><dd>${t.reward_lamports ? `0.01 SOL, held in ${isMain() ? '' : 'devnet '}escrow` : 'Unfunded'}</dd></div><div><dt>Posted by</dt><dd class="mono">${shortAddr(t.buyer)}</dd></div></dl></div>
      <p class="private-line">${icon('lock')}<span><b>Stays private:</b> your brief, your acceptance criteria and your full wallet address.</span></p>`,
      actions: [{ label: 'Keep as draft' }, { label: 'Publish', kind: 'primary', onClick: () => act(() => api.post(`tasks/${t.id}/publish`, { confirm: true }), 'Task published') }] });
  }

  // Funding, release and refund: every number is shown before the wallet opens, and a payment is never retried automatically.
  async function paymentDialog(kind) {
    const labels = { fund: 'Fund the escrow vault', release: 'Release payment to the publisher', refund: t.role === 'buyer' ? 'Reclaim your escrow' : 'Refund the buyer' };
    const d = dialog({ title: labels[kind], wide: true, body: h`<div class="skeleton"></div>` });
    let q = null;
    try { q = await quote(); } catch { q = null; }
    const need = kind === 'refund' && t.role === 'publisher' ? t.publisher : t.buyer;
    const wrongAccount = store.wallet !== need;
    const rows = [['Network', (isMain() ? 'Solana mainnet (real funds)' : 'Solana devnet (no monetary value)')], ['Paying wallet', h`<span class="mono wrap-anywhere">${store.wallet}</span>`],
      ['Recipient', kind === 'fund' ? h`A vault made for task <span class="mono">${t.id}</span>. The publisher is paid only if you release it.` : kind === 'release' ? h`Publisher <span class="mono wrap-anywhere">${t.publisher}</span>` : h`Buyer <span class="mono wrap-anywhere">${t.buyer}</span>`],
      ['Amount', h`<b class="num">0.01 SOL</b>`]];
    if (kind === 'fund') rows.push(['Rent deposit', h`<span class="num">${q ? sol(q.rent_lamports) : '≈ 0.0005'} SOL</span> <small>${!q || q.rent_estimated ? `estimate, ${ON()} was unreachable` : `read from ${ON()} just now`} · stays in the receipt account after settlement</small>`]);
    rows.push(['Network fee', h`<span class="num">≈ ${sol(q?.fee_lamports ?? 5000)} SOL</span> <small>base fee. Your wallet may add a small priority fee (up to about 0.0001 SOL).</small>`]);
    if (kind === 'fund') rows.push(['You will approve', h`<b class="num">≈ ${sol(q?.total_lamports ?? 11536680)} SOL</b>`]);
    mount(d.body, h`${wrongAccount ? notice('bad', 'Switch wallet account', `This action needs the ${need === t.publisher ? 'publisher' : 'buyer'} wallet (${shortAddr(need)}). Switch accounts in your wallet and sign in again.`) : ''}
      <dl class="review-table">${rows.map(([k, v]) => h`<div><dt>${k}</dt><dd>${v}</dd></div>`)}</dl>
      <p class="fine">${kind === 'fund' ? 'Refunds: the publisher can refund at any time. You can reclaim after 1,512,000 slots (about 7 days). The rent deposit is not refunded.' : kind === 'release' ? 'Release cannot be undone. The publisher receives 0.01 SOL.' : t.role === 'buyer' ? 'You can reclaim the vault once 1,512,000 slots (about 7 days) have passed since funding.' : 'The buyer receives 0.01 SOL back. Rent stays in the receipt account.'}</p>
      <div class="stages" id="stages" hidden></div>`);
    d.setActions([{ label: 'Cancel' }, { label: 'Approve in wallet', kind: 'primary', disabled: wrongAccount, keepOpen: true, onClick: async (dlg, btn) => {
      btn.disabled = true;
      const stages = $('#stages', dlg.root);
      stages.hidden = false;
      const order = ['checking', 'awaiting_signature', 'submitted', 'confirming'];
      const names = { checking: `Checking ${ON()}`, awaiting_signature: 'Awaiting signature in your wallet', submitted: 'Submitted', confirming: `Confirming on ${ON()}` };
      let sig = '', current = '';
      const drawStages = (fail, final) => mount(stages, h`<ol>${order.map((s, i) => { const done = order.indexOf(current) > i || final === 'confirmed'; const now = current === s && !fail && !final; return h`<li class="${done ? 'done' : now ? 'now' : ''}">${done ? icon('check') : now ? h`<span class="spin dark"></span>` : icon('s_open')}<span>${names[s]}${s === 'submitted' && sig ? h` <a class="mono" target="_blank" rel="noopener" href="${explorerTx(sig)}">${sig.slice(0, 8)}… ${icon('external')}</a>` : ''}</span></li>`; })}</ol>${fail ? notice('bad', 'Not completed', fail) : ''}${final === 'confirmed' ? notice('ok', `Confirmed on ${ON()}`, `AXENQO verified this transaction on ${NETNAME()}.`) : ''}${final === 'pending' ? notice('warn', 'Still pending', 'Devnet has not confirmed it yet. Do not send it again. Use “Check status” on the Payment tab in a minute.') : ''}`);
      try {
        const signature = await execute(t, kind, s => { current = s.stage; if (s.signature) sig = s.signature; drawStages(); });
        sig = signature; current = 'confirming'; drawStages();
        const p = await waitForConfirmation(t.id, signature);
        if (p?.status === 'failed') drawStages(p.detail);
        else drawStages('', p?.status === 'confirmed' ? 'confirmed' : 'pending');
        if (p?.status === 'confirmed') toast(`Payment confirmed on ${ON()}`);
      } catch (ex) { drawStages(ex.message); }
      await load(true);
      dlg.setActions([{ label: 'Close' }]);
    } }]);
  }

  mount(root, skeleton(3));
  resumePending(taskId).finally(() => load());
  return { destroy() { dead = true; clearTimeout(timer); }, reload: () => load(true) };
}
