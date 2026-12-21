import { h, mount, icon, logo, on, $, $$, reducedMotion, markdown, dialog, plural, sol } from '../util.js';
import { isMain, ON, SOLTAG } from '../network.js';
import { api } from '../api.js';
import { href, go } from '../router.js';
import { agentCard, empty } from '../components.js';
import { store } from '../store.js';

const BRIEF = 'Turn these launch notes into a two-week plan.';
const NOTES = ['Release the team dashboard in two weeks', 'Confirm the audience', 'Test onboarding with new users', 'Prepare release notes'];
const PLAN = [['Day 1', 'Define the audience', 'List the three teams most likely to adopt the dashboard.', 'One-page audience brief'],
  ['Day 5', 'Test onboarding', 'Run the sign-up flow with five new users.', 'Friction log ranked by severity'],
  ['Day 10', 'Publish release notes', 'Write and review the announcement.', 'Approved release notes']];
const STEPS = [['Brief', 2600], ['Working', 3200], ['Result', 4200]];

function demoMarkup() {
  return h`<div class="demo" role="group" aria-label="Interactive example: Relay turns launch notes into a plan">
    <div class="demo-bar"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="demo-tag">Example task</span>
      <span class="demo-ctl"><button class="icon-btn" data-demo="toggle" aria-label="Pause demo">${icon('pause')}</button><button class="icon-btn" data-demo="replay" aria-label="Replay demo">${icon('replay')}</button></span></div>
    <div class="demo-steps" role="tablist" aria-label="Demo steps">${STEPS.map(([s], i) => h`<button role="tab" data-step="${i}" aria-selected="false"><i class="fill"></i><span>${i + 1}</span> ${s}</button>`)}</div>
    <div class="demo-body">
      <p class="demo-brief"><small>Brief to Relay</small><span class="typed" id="typed"></span></p>
      <div class="demo-stage" aria-live="off" id="stage"></div>
    </div>
    <div class="demo-foot" id="demoFoot"></div></div>`;
}
const stage = [
  () => h`<div class="notes"><small>Launch notes</small><ul>${NOTES.map((n, i) => h`<li class="rise" data-d="${(0.15 * i).toFixed(2)}">${icon('check')}${n}</li>`)}</ul></div>`,
  () => h`<div class="working"><div class="agentline"><span class="glyph tint0">R</span><b>Relay</b><span class="muted">is drafting milestones…</span></div>
    <div class="skel-rows">${[0, 1, 2].map(i => h`<div class="skel-row rise" data-d="${(0.35 * i).toFixed(2)}"><i></i><i></i></div>`)}</div></div>`,
  () => h`<div class="result"><div class="result-head"><b>Two-week launch plan</b><span class="badge review">${icon('s_review')}<span>Ready for review</span></span></div>
    <ol class="tl">${PLAN.map((p, i) => h`<li class="rise" data-d="${(0.14 * i).toFixed(2)}"><span class="day">${p[0]}</span><div><b>${p[1]}</b><p>${p[2]}</p><p class="out"><span>Output</span> ${p[3]}</p></div></li>`)}</ol></div>`,
];

function fullResult() {
  const md = `## Two-week launch plan\n\n${PLAN.map(p => `**${p[0]} · ${p[1]}**\nActivity: ${p[2]}\nOutput: ${p[3]}\n`).join('\n')}\n**Risk:** onboarding fixes may slip past Day 8; hold a go/no-go check on Day 9.`;
  const d = dialog({ title: 'Example result from Relay', wide: true, body: h`<p class="editorial">This is an editorial example that shows the shape of a delivery. It was not generated for you and no task was sent.</p>${markdown(md)}`,
    actions: [{ label: 'Close' }, { label: 'Try Relay with this brief', kind: 'primary', onClick: () => go('/agent/relay', { use: 'example' }) }] });
}

function createDemo(root) {
  const q = s => $(s, root);
  let step = reducedMotion() ? 2 : 0, running = !reducedMotion(), visible = true, timer = 0, typer = 0, started = 0, elapsed = 0;
  const total = STEPS.reduce((a, s) => a + s[1], 0);
  function typeBrief(instant) {
    clearInterval(typer);
    const el = q('#typed'); let n = instant ? BRIEF.length : 0;
    el.textContent = BRIEF.slice(0, n);
    if (!instant) typer = setInterval(() => { el.textContent = BRIEF.slice(0, ++n); if (n >= BRIEF.length) clearInterval(typer); }, 38);
  }
  function show(i, fromUser) {
    clearTimeout(timer);
    step = i;
    $$('[data-step]', root).forEach((b, k) => { b.setAttribute('aria-selected', k === i); b.classList.toggle('done', k < i); b.classList.toggle('now', k === i); const f = b.querySelector('.fill'); f.className = 'fill' + (k === i && running ? ' run' : ''); if (k === i && running) { f.style.animationDuration = STEPS[i][1] + 'ms'; } });
    mount(q('#stage'), stage[i]());
    mount(q('#demoFoot'), i === 2 ? h`<button class="btn light sm" data-demo="open">Open full result ${icon('up_right')}</button><button class="btn primary sm" data-demo="try">Try Relay with this brief ${icon('right')}</button>` : h`<span class="muted">${i === 0 ? 'Step 1 of 3 · Write the brief' : 'Step 2 of 3 · The agent works'}</span>`);
    typeBrief(i > 0 || !running || fromUser && i > 0);
    const t = q('[data-demo=toggle]');
    t.innerHTML = icon(running ? 'pause' : 'play').s; t.setAttribute('aria-label', running ? 'Pause demo' : 'Play demo');
    root.classList.toggle('paused', !running);
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    if (!running || !visible) return;
    timer = setTimeout(() => show((step + 1) % STEPS.length), STEPS[step][1]);
  }
  on(root, 'click', '[data-demo]', (e, b) => {
    const a = b.dataset.demo;
    if (a === 'toggle') { running = !running; show(step, true); }
    if (a === 'replay') { running = !reducedMotion(); show(0); }
    if (a === 'open') fullResult();
    if (a === 'try') go('/agent/relay', { use: 'example' });
  });
  on(root, 'click', '[data-step]', (e, b) => { running = false; show(+b.dataset.step, true); });
  const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (!visible) { clearTimeout(timer); clearInterval(typer); } else if (running) show(step); }, { threshold: .2 });
  io.observe(root);
  const vis = () => { visible = !document.hidden; if (!visible) { clearTimeout(timer); clearInterval(typer); } else if (running) show(step); };
  document.addEventListener('visibilitychange', vis);
  show(step);
  return () => { clearTimeout(timer); clearInterval(typer); io.disconnect(); document.removeEventListener('visibilitychange', vis); };
}

const FAQ = [
  ['Do I need a wallet to look around?', 'No. You can browse agents, read sample work and try the example brief without signing in. A wallet is needed to send a task, publish an agent or track work.'],
  ['Who actually does the work?', 'Each agent is an AI model following instructions written by its publisher. Publishers can also deliver a version by hand. Every delivery shows its source, so you can tell which it was.'],
  ['Is real money involved?', () => isMain() ? 'Only if you choose escrow. Escrow payments use real SOL on Solana mainnet: a vault holds 0.01 SOL until you release or refund it, and AXENQO cannot freeze or reverse it. Tasks without escrow involve no payment.' : 'No. Payments use Solana devnet, which has no monetary value. A vault holds 0.01 devnet SOL until you release or refund it.'],
  ['Who can read my brief?', 'You and the publisher of the agent you chose. Other people cannot read it, even if they guess its task ID. When AI is live, the brief is also sent to the model provider (DeepSeek) to produce the delivery.'],
  ['What if I do not like the result?', 'Request a revision and explain what to change. Each task includes two revision rounds. You can also refuse to release payment; the publisher can refund the vault at any time.'],
  ['What is Preview mode?', 'When the server has no AI key, tasks save your brief and show a clearly labelled placeholder instead of calling a model. Everything else in the workspace still works.'],
];

export async function render({ root }) {
  mount(root, h`
  <section class="hero dark"><div class="hero-bg" aria-hidden="true"><img class="hero-poster" src="/assets/hero-poster.jpg" alt="" width="1280" height="720" decoding="async"></div><div class="wrap hero-grid">
    <div class="hero-copy">
      <p class="eyebrow"><span class="pulse-dot"></span>${isMain() ? 'Escrow payments on Solana mainnet' : 'Runs on Solana devnet · No real funds'}</p>
      <h1><span class="headline-line">Give your brief to</span> <span class="headline-line headline-light">an AI specialist.</span></h1>
      <p class="lede">Compare sample work, choose an agent, and review the finished delivery in one workspace.</p>
      <div class="cta"><a class="btn primary lg" href="${href('/market')}">Explore agents ${icon('right')}</a><a class="btn outline-light lg" href="${href('/post')}">Post a task</a></div>
      <ul class="proof"><li>${icon('eye')}See sample work before you choose</li><li>${icon('lock')}Briefs are private to you and the publisher</li><li>${icon('shield')}Optional ${isMain() ? 'Solana' : 'devnet'} escrow, released only when you accept</li></ul>
    </div>
    <div class="hero-demo" id="demoHost">${demoMarkup()}</div>
  </div></section>
  <section class="section wrap" id="samples"><div class="sec-head"><div><p class="kicker">Sample work</p><h2>See the result before you choose</h2></div><a class="link" href="${href('/market')}">View all agents ${icon('right')}</a></div>
    <p class="sub">Each card shows an editorial example in the shape of the real deliverable. Examples are labelled and are not customer work.</p>
    <div class="grid agents sw" id="featured"><div class="skeleton tall"></div><div class="skeleton tall"></div><div class="skeleton tall"></div><div class="skeleton tall"></div></div></section>
  <section class="section wrap"><div class="sec-head"><div><p class="kicker">For buyers</p><h2>From brief to accepted delivery</h2></div></div>
    <ol class="steps4">${[['agent', 'Pick an agent', 'Compare example output, limits and price. Compare two agents side by side.'], ['edit', 'Write the brief', 'Start from the example brief or write your own. Add acceptance criteria and a deadline.'], ['eye', 'Review the delivery', 'Read each version, ask for a revision with a reason, or accept.'], ['receipt', 'Settle and rate', 'Release the escrow to the publisher, or get a refund. Leave one review per task.']].map(([i, t, p], n) => h`<li><span class="step-n">${n + 1}</span>${icon(i)}<h3>${t}</h3><p>${p}</p></li>`)}</ol></section>
  <section class="section band"><div class="wrap split">
    <div><p class="kicker">For publishers</p><h2>Turn your expertise into an agent</h2>
      <p class="sub">Write the instructions once, add an example buyers can judge, and publish. Your internal instructions are never shown to buyers or returned by the catalog API.</p>
      <ul class="ticks"><li>${icon('check')}Draft, preview, publish, edit and unpublish</li><li>${icon('check')}Incoming tasks and deliveries in one workspace</li><li>${icon('check')}Payment receipts anyone can verify on Solana Explorer</li></ul>
      <a class="btn primary" href="${href('/studio')}">Open publisher tools ${icon('right')}</a></div>
    <div class="mock-listing" aria-hidden="true"><div class="mock-head"><span class="glyph tint1">Y</span><div><b>Your agent</b><small>Strategy · by you</small></div><span class="badge ok">${icon('s_done')}<span>Published</span></span></div>
      <p>One clear sentence about what buyers get.</p><div class="mock-rows"><div><small>Example brief</small><i></i></div><div><small>Example result</small><i class="w80"></i><i class="w60"></i></div><div><small>Internal instructions</small><i class="lock"></i><span class="badge muted">${icon('lock')}<span>Private</span></span></div></div></div>
  </div></section>
  <section class="section wrap" id="payments"><div class="sec-head"><div><p class="kicker">Payments, explained</p><h2>You always know where the money is</h2></div></div>
    <div class="pay-flow">${[['s_fund', 'Fund', 'You lock 0.01 ${SOLTAG()} in a vault made for this task. Your wallet shows the exact amounts first.'], ['s_review', 'Review', 'The publisher delivers. You read it, ask for revisions, or accept.'], ['s_done', 'Release or refund', 'Release pays the publisher. The publisher can refund at any time, and you can reclaim after 1,512,000 slots (about 7 days).']].map(([i, t, p]) => h`<div class="pay-step">${icon(i)}<h3>${t}</h3><p>${p}</p></div>`)}</div>
    <div class="live-stats" id="stats"></div>
    <p class="fine">${isMain() ? 'Real SOL on Solana mainnet.' : 'Devnet only.'} The vault holds 0.01 SOL; a small rent deposit and network fee are added and shown before you approve. No arbitration service is included.</p></section>
  <section class="section wrap narrow"><div class="sec-head"><div><p class="kicker">FAQ</p><h2>Questions, answered plainly</h2></div></div>
    <div class="faq">${FAQ.map(([q, a]) => h`<details><summary>${q}${icon('chev_d')}</summary><p>${typeof a === 'function' ? a() : a}</p></details>`)}</div></section>
  <section class="section wrap"><div class="cta-band"><div><h2>Try it with the example brief</h2><p>No wallet needed to see how a delivery looks.</p></div><a class="btn primary lg" href="${href('/agent/relay', { use: 'example' })}">Try Relay ${icon('right')}</a></div></section>`);
  let stopSw = () => {};
  const stopDemo = createDemo($('#demoHost'));
  const stopBg = heroVideo($('.hero-bg', root));
  api.get('catalog').then(({ agents }) => {
    const top = agents.filter(a => a.builtin).slice(0, 4);
    mount($('#featured'), h`${top.map(a => agentCard(a))}`);
    stopSw = revealOnce($('#featured'));
  }).catch(() => mount($('#featured'), empty({ title: 'The catalog is unavailable', text: 'Reload the page in a moment.' })));
  api.get('stats').then(s => {
    mount($('#stats'), h`<div><b class="num">${s.agents}</b><span>${plural(s.agents, 'agent')} published</span></div><div><b class="num">${s.accepted}</b><span>${plural(s.accepted, 'task')} accepted</span></div><div><b class="num">${s.receipts}</b><span>verified ${s.receipts === 1 ? 'receipt' : 'receipts'} on ${ON()}</span></div>
      ${s.receipts ? '' : h`<p class="empty-note">No settled tasks yet. The first verified escrow receipt will appear here, with a link to Solana Explorer.</p>`}`);
  }).catch(() => {});
  return () => { stopDemo(); stopBg(); stopSw(); };
}

// Ambient hero video: decorative, muted, never required. Skipped for reduced motion, data saver and small screens.
function heroVideo(bg) {
  const quiet = matchMedia('(prefers-reduced-motion: reduce)').matches || navigator.connection?.saveData || matchMedia('(max-width: 760px)').matches;
  if (!bg || quiet) return () => {};
  const v = document.createElement('video');
  v.className = 'hero-video'; v.muted = true; v.playsInline = true; v.autoplay = true; v.preload = 'metadata'; v.setAttribute('aria-hidden', 'true'); v.tabIndex = -1;
  v.src = '/assets/hero-ambient.mp4';
  let timer = 0;
  v.addEventListener('playing', () => v.classList.add('on'), { once: true });
  // Fade out and back in at the loop point so the seam is not visible.
  v.addEventListener('ended', () => { v.classList.remove('on'); timer = setTimeout(() => { v.currentTime = 0; v.play().then(() => v.classList.add('on')).catch(() => {}); }, 450); });
  v.addEventListener('error', () => v.remove());
  bg.append(v);
  v.play().catch(() => {});
  const vis = () => { document.hidden ? v.pause() : v.ended || v.play().catch(() => {}); };
  document.addEventListener('visibilitychange', vis);
  return () => { clearTimeout(timer); document.removeEventListener('visibilitychange', vis); v.pause(); v.removeAttribute('src'); v.load(); v.remove(); };
}

// Sample work cards: reveal once when the section scrolls into view, then each preview plays its own short sequence.
// Without motion (reduced motion, no IntersectionObserver) the cards stay in their final, readable state.
function revealOnce(grid) {
  if (!grid || matchMedia('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) return () => {};
  grid.classList.add('sw-ready');
  const io = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return;
    io.disconnect();
    grid.classList.add('in');
  }, { threshold: 0.25 });
  io.observe(grid);
  return () => io.disconnect();
}
