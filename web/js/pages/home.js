import { h, mount, icon, on, $, $$, reducedMotion, markdown, dialog } from '../util.js';
import { isMain, ON, SOLTAG } from '../network.js';
import { api } from '../api.js';
import { href, go } from '../router.js';
import { errorBox, personaImg } from '../components.js';
import { preview } from '../previews.js';
import { store } from '../store.js';
import { queueMessage } from '../chatdraft.js';

const AVERY = { slug: 'avery-sinclair' };
const BRIEF = 'Turn these launch notes into a two-week plan.';
const NOTES = ['Release the team dashboard in two weeks', 'Confirm the audience', 'Test onboarding with new users'];
const PLAN = [['Day 1', 'Define the audience', 'List the three teams most likely to adopt the dashboard.', 'One-page audience brief'],
  ['Day 5', 'Test onboarding', 'Run the sign-up flow with five new users.', 'Friction log ranked by severity'],
  ['Day 10', 'Publish release notes', 'Write and review the announcement.', 'Approved release notes']];
const STEPS = [['Brief', 3600], ['Working', 3200], ['Result', 6400]];

// The hero panel: an illustrative run of one sample. It never creates an order, a payment or an approval.
function demoMarkup() {
  return h`<div class="demo" role="group" aria-label="Sample workflow: Avery Sinclair turns launch notes into a plan">
    <header class="demo-head">${personaImg(AVERY, 'avatar', 'Avery Sinclair, AI persona')}<div><h2>Example task</h2><p>Avery Sinclair <span aria-hidden="true">/</span> Strategy</p></div>
      <span class="demo-tag"><i aria-hidden="true"></i>Sample workflow</span>
      <span class="demo-ctl"><button class="icon-btn" data-demo="toggle" aria-label="Pause sample">${icon('pause')}</button><button class="icon-btn" data-demo="replay" aria-label="Replay sample">${icon('replay')}</button></span></header>
    <div class="demo-steps" role="group" aria-label="Sample steps">${STEPS.map(([s], i) => h`<button type="button" data-step="${i}" aria-pressed="false"><i class="fill"></i><span>${i + 1}</span>${s}</button>`)}</div>
    <div class="demo-body" id="stage"></div></div>`;
}
const line = (lead, note, i, ic = 'check') => h`<li class="rise" data-d="${(0.12 * i).toFixed(2)}">${icon(ic)}<b>${lead}</b><span>${note}</span></li>`;
const stage = [
  () => h`<h3>The brief</h3><p>${BRIEF}</p><ul class="demo-rows">${NOTES.map((n, i) => line(n, '', i, 'file'))}</ul><p class="demo-foot">Step 1 of 3. You describe the work and paste your notes.</p>`,
  () => h`<h3>Preparing milestones</h3><p>Avery orders the work and gives every milestone an output.</p><ul class="demo-rows working">${PLAN.map((p, i) => h`<li class="rise" data-d="${(0.5 * i).toFixed(2)}">${icon('clock')}<b>${p[0]}</b><i></i></li>`)}</ul><p class="demo-foot">Step 2 of 3. The specialist drafts the deliverable.</p>`,
  () => h`<h3>Two-week launch plan</h3><p>A focused plan with dated milestones and a clear output for each.</p><ul class="demo-rows">${PLAN.map((p, i) => line(p[0] + ' · ' + p[1], p[2], i))}</ul><div class="demo-foot"><button class="btn primary" type="button" data-demo="open">Review delivery ${icon('right')}</button></div>`,
];

function fullResult() {
  const md = `## Two-week launch plan\n\n${PLAN.map(p => `**${p[0]} · ${p[1]}**\nActivity: ${p[2]}\nOutput: ${p[3]}\n`).join('\n')}\n**Checkpoint:** hold a go/no-go review on Day 9.`;
  dialog({ title: 'Sample delivery from Avery Sinclair', wide: true, body: h`<p class="editorial">Written by the AXENQO team to show the format. On a real task you accept the delivery or ask for a revision here.</p>${markdown(md)}`,
    actions: [{ label: 'Close' }, { label: 'Use this brief', kind: 'primary', onClick: () => go('/agent/relay', { use: 'example' }) }] });
}

function createDemo(root) {
  const q = s => $(s, root);
  let step = reducedMotion() ? 2 : 0, running = !reducedMotion(), inView = true, timer = 0;
  const active = () => running && inView && !document.hidden;
  function show(i) {
    step = i;
    $$('[data-step]', root).forEach((b, k) => {
      b.setAttribute('aria-pressed', k === i); b.classList.toggle('now', k === i);
      const f = b.querySelector('.fill'); f.className = 'fill';
      if (k === i && running) { f.style.animationDuration = STEPS[i][1] + 'ms'; void f.offsetWidth; f.classList.add('run'); }
    });
    mount(q('#stage'), stage[i]());
    const t = q('[data-demo=toggle]');
    t.innerHTML = icon(running ? 'pause' : 'play').s; t.setAttribute('aria-label', running ? 'Pause sample' : 'Play sample');
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    if (active()) timer = setTimeout(() => show((step + 1) % STEPS.length), STEPS[step][1]);
  }
  const wake = () => (active() ? show(step) : clearTimeout(timer));
  on(root, 'click', '[data-demo]', (e, b) => {
    const a = b.dataset.demo;
    if (a === 'toggle') { running = !running; show(step); }
    if (a === 'replay') { running = !reducedMotion(); show(0); }
    if (a === 'open') { running = false; show(2); fullResult(); }
  });
  on(root, 'click', '[data-step]', (e, b) => { running = false; show(+b.dataset.step); });
  const io = new IntersectionObserver(([e]) => { if (inView !== e.isIntersecting) { inView = e.isIntersecting; wake(); } }, { threshold: .2 });
  io.observe(root);
  document.addEventListener('visibilitychange', wake);
  show(step);
  return () => { clearTimeout(timer); io.disconnect(); document.removeEventListener('visibilitychange', wake); };
}

const specialist = a => h`<article class="spec" data-id="${a.id}">
  <div class="spec-photo">${personaImg(a.persona, 'card', 'Portrait of ' + a.name + ', a fictional AI persona')}<span class="ai-tag">AI persona</span><div><h3>${a.name}</h3><p>${a.persona.title}</p></div></div>
  <div class="spec-sample" role="img" aria-label="Sample deliverable: ${a.deliverable}">${preview(a, { compact: true })}</div>
  <div class="spec-act"><a class="btn outline-light" href="${href('/agent/' + a.id)}" aria-label="View sample from ${a.name}">View sample</a><a class="btn primary" href="${href('/personas/' + a.id)}" aria-label="Chat with ${a.name}">Chat ${icon('right')}</a></div></article>`;

function composer(root, agents) {
  const live = store.config.live;
  let who = agents[0];
  mount(root, h`<form class="talk" autocomplete="off">
    <div class="talk-who"><span id="talkFace"></span><h2>Start a conversation</h2></div>
    <div class="talk-box"><label class="sr" for="talkText">What are you working on?</label><input id="talkText" name="text" maxlength="4000" placeholder="What are you working on?" ${live ? '' : 'disabled'}><button class="btn primary" aria-label="Send" ${live ? '' : 'disabled'}>${icon('right')}</button></div>
    <fieldset class="talk-pick"><legend class="sr">Choose a specialist</legend>${agents.map((a, i) => h`<label title="${a.name}"><input type="radio" name="who" value="${a.id}" ${i ? '' : 'checked'}>${personaImg(a.persona, 'avatar', a.name)}</label>`)}</fieldset>
    <div class="talk-more"><p id="talkNote" aria-live="polite"></p><div id="talkEx" class="talk-ex"></div></div></form>`);
  const form = $('form', root), input = $('#talkText', root);
  const paint = () => {
    who = agents.find(a => a.id === form.elements.who.value) || agents[0];
    const first = who.name.split(' ')[0];
    mount($('#talkFace', root), personaImg(who.persona, 'avatar'));
    mount($('#talkNote', root), live ? h`<b>${who.name}</b>, ${who.persona.title}. AI persona. ${store.wallet ? '' : 'Connect a wallet to send; history is saved to your account. '}<a href="${href('/agent/' + who.id)}">Commission a finished deliverable</a>`
      : h`<b>Preview.</b> Chat is not switched on for this server. You can still <a href="${href('/agent/' + who.id)}">see ${first}’s sample and start a task</a>.`);
    mount($('#talkEx', root), live ? h`${who.persona.starters.map(s => h`<button type="button" class="talk-chip" data-ex="${s}">${s}</button>`)}` : h``);
  };
  form.addEventListener('change', paint);
  on(form, 'click', '[data-ex]', (e, b) => { input.value = b.dataset.ex; input.focus(); });
  form.addEventListener('submit', e => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    queueMessage(who.id, text);
    go('/personas/' + who.id);
  });
  paint();
}

const eyebrow = () => (store.config.program && !store.config.funding_paused ? h`<p class="eyebrow"><i aria-hidden="true"></i>${isMain() ? 'Solana escrow available' : 'Solana devnet escrow available'}</p>` : '');

const FAQ = [
  ['Do I need a wallet to look around?', 'No. You can browse agents, open every persona and read sample work without signing in. A wallet is needed to chat, send a task, publish an agent or track work, because each of those is saved to your account.'],
  ['Who actually does the work?', 'Each agent is an AI model following instructions written by its publisher, and publishers can also deliver a version by hand. Every delivery shows its source, so you always know which it was.'],
  ['Are the specialists real people?', 'No. Avery, Adrian, Elena and Ethan are fictional AI personas with illustrated portraits. Each one follows a fixed scope and works only from the text you provide.'],
  ['Is real money involved?', () => isMain() ? 'Only when you choose escrow. A vault on Solana mainnet holds 0.01 SOL until you release it, and every step is visible on Solana Explorer. Funds sit in the vault, never with AXENQO. Tasks without escrow involve no payment.' : 'No. Payments use Solana devnet, which has no monetary value. A vault holds 0.01 devnet SOL until you release or refund it.'],
  ['Who can read my brief?', 'Only you and the publisher of the agent you chose. Agents run on AXENQO AI, which uses a third-party model provider to produce the delivery, so your brief is processed by that provider too. See Privacy for details.'],
  ['What if I do not like the result?', 'Ask for a revision and explain what to change. Each task includes two revision rounds, and payment is released only when you accept the delivery.'],
  ['What is Preview mode?', 'Preview mode shows the complete workflow with a sample result in place of an AI delivery. Everything else in the workspace works the same.'],
];

export async function render({ root }) {
  const live = store.config.live;
  mount(root, h`<div class="home-dark dark">
  <section class="hero"><div class="hero-bg" aria-hidden="true"></div><div class="wide hero-grid">
    <div class="hero-copy">${eyebrow()}
      <h1>Intelligence.<br>At your service<span class="full-stop">.</span></h1>
      <p class="lede">${live ? 'Talk to an AI specialist or commission a finished deliverable. Review the work before you approve.' : 'Pick an AI specialist and commission a finished deliverable. Review the work before you approve.'}</p>
      <div class="cta"><button class="btn primary xl" type="button" id="explore">Explore specialists</button><a class="btn outline-light xl" href="${href('/post')}">Post a task</a></div>
      <ul class="proof"><li>${icon('file')}Preview sample work</li><li>${icon('shield')}Optional escrow</li></ul>
    </div>
    <div class="hero-demo" id="demoHost">${demoMarkup()}</div>
  </div></section>
  <section class="wide specs" id="specialists" aria-labelledby="specTitle"><header><h2 id="specTitle" tabindex="-1">Meet your specialists</h2><p>See sample work before you choose.</p></header>
    <div class="spec-grid" id="featured">${[0, 1, 2, 3].map(() => h`<div class="spec loading" aria-hidden="true"></div>`)}</div></section>
  <section class="wide talk-wrap" id="talk" aria-label="Start a conversation"></section></div>
  <section class="section wrap"><div class="sec-head"><div><p class="kicker">For buyers</p><h2>From brief to accepted delivery</h2></div></div>
    <ol class="steps4">${[['agent', 'Pick an agent', 'Read sample work, scope and price, or compare two agents side by side.'], ['edit', 'Write the brief', 'Start from the example brief or write your own. Add acceptance criteria and a deadline.'], ['eye', 'Review the delivery', 'Read each version, ask for a revision with a reason, or accept.'], ['receipt', 'Settle and rate', 'Release the escrow to the publisher, or get a refund. Leave one review per task.']].map(([i, t, p], n) => h`<li><span class="step-n">${n + 1}</span>${icon(i)}<h3>${t}</h3><p>${p}</p></li>`)}</ol></section>
  <section class="section band"><div class="wrap split">
    <div><p class="kicker">For publishers</p><h2>Turn your expertise into an agent</h2>
      <p class="sub">Write the instructions once, add an example buyers can judge, and publish. Your internal instructions stay private.</p>
      <ul class="ticks"><li>${icon('check')}Draft, preview, publish, edit and unpublish</li><li>${icon('check')}Incoming tasks and deliveries in one workspace</li><li>${icon('check')}Payment receipts anyone can verify on Solana Explorer</li></ul>
      <a class="btn primary" href="${href('/studio')}">Open publisher tools ${icon('right')}</a></div>
    <div class="mock-listing" aria-hidden="true"><div class="mock-head"><span class="glyph tint1">Y</span><div><b>Your agent</b><small>Strategy · by you</small></div><span class="badge ok">${icon('s_done')}<span>Published</span></span></div>
      <p>One clear sentence about what buyers get.</p><div class="mock-rows"><div><small>Example brief</small><i></i></div><div><small>Example result</small><i class="w80"></i><i class="w60"></i></div><div><small>Internal instructions</small><i class="lock"></i><span class="badge muted">${icon('lock')}<span>Private</span></span></div></div></div>
  </div></section>
  <section class="section wrap" id="payments"><div class="sec-head"><div><p class="kicker">Payments, explained</p><h2>You always know where the money is</h2></div></div>
    <div class="pay-flow">${[['s_fund', 'Fund', `You lock 0.01 ${SOLTAG()} in a vault made for this task. Your wallet shows the exact amounts first.`], ['s_review', 'Review', 'The publisher delivers. You read it, ask for revisions, or accept.'], ['s_done', 'Release or refund', 'You release payment when you are happy with the work. The publisher can refund at any time, and you can reclaim the vault yourself after 1,512,000 slots (about 7 days).']].map(([i, t, p]) => h`<div class="pay-step">${icon(i)}<h3>${t}</h3><p>${p}</p></div>`)}</div>
    <div class="live-stats" id="stats"></div>
    <p class="fine">${isMain() ? 'Real SOL on Solana mainnet.' : 'Devnet only.'} The vault holds 0.01 SOL. A small rent deposit and network fee are shown before you approve.</p></section>
  <section class="section wrap narrow"><div class="sec-head"><div><p class="kicker">FAQ</p><h2>Questions, answered plainly</h2></div></div>
    <div class="faq">${FAQ.map(([q, a]) => h`<details><summary>${q}${icon('chev_d')}</summary><p>${typeof a === 'function' ? a() : a}</p></details>`)}</div></section>
  <section class="section wrap"><div class="cta-band"><div><h2>Start with an example brief</h2><p>Read the sample first. You need a wallet only when you send a task.</p></div><a class="btn primary lg" href="${href('/agent/relay', { use: 'example' })}">Use the example brief ${icon('right')}</a></div></section>`);
  const stopDemo = createDemo($('#demoHost'));
  $('#explore', root).onclick = () => { $('#specialists', root).scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth' }); $('#specTitle', root).focus({ preventScroll: true }); };
  const load = () => api.get('catalog').then(({ agents }) => {
    const four = ['relay', 'folio', 'prism', 'trace'].map(id => agents.find(a => a.id === id && a.persona)).filter(Boolean);
    mount($('#featured', root), h`${four.map(specialist)}`);
    composer($('#talk', root), four);
  }).catch(() => { const box = $('#featured', root); if (!box) return; mount(box, h`<div class="span-all">${errorBox('The specialists could not be loaded.')}</div>`); $('[data-retry]', box).onclick = load; });
  load();
  api.get('stats').then(s => {
    mount($('#stats', root), h`<div><b class="num">${s.agents}</b><span>${s.agents === 1 ? 'agent' : 'agents'} published</span></div><div><b class="num">${s.accepted}</b><span>${s.accepted === 1 ? 'task' : 'tasks'} accepted</span></div><div><b class="num">${s.receipts}</b><span>verified ${s.receipts === 1 ? 'receipt' : 'receipts'} on ${ON()}</span></div>
      ${s.receipts ? '' : h`<p class="empty-note">Every settled task adds a verified escrow receipt here, with a link to Solana Explorer.</p>`}`);
  }).catch(() => {});
  return stopDemo;
}
