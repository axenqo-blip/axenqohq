// Persona Workspace: roster, saved conversations, chat and opt-in notes. All state that matters lives on the server, scoped to the
// signed-in wallet. Replies are escaped Markdown; one Send is one request, and only the user can start another.
import { h, mount, icon, on, $, dialog, toast, markdown, ago, copy } from '../util.js';
import { api } from '../api.js';
import { store, loadConfig } from '../store.js';
import { href, go } from '../router.js';
import { personaImg, errorBox, skeleton } from '../components.js';
import { readDraft, saveDraft, takeQueued } from '../chatdraft.js';
import { walletAction } from '../main.js';

const LIMIT = 4000, NOTE_LIMIT = 300, BRIEF_LIMIT = 6000;

export async function render({ root, route, setTitle }) {
  mount(root, h`<div class="pw"><div class="pw-wait">${skeleton(3)}</div></div>`);
  let agents;
  try { agents = (await api.get('catalog')).agents.filter(a => a.persona); }
  catch (e) { mount(root, h`<div class="wrap section-top">${errorBox(e.message)}</div>`); $('[data-retry]', root).onclick = () => render({ root, route, setTitle }); return; }
  const who = agents.find(a => a.id === route.parts[1]) || agents[0];
  const first = who.name.split(' ')[0], p = who.persona, live = store.config.live, signedIn = !!store.wallet;
  setTitle(who.name);

  let alive = true, conv = null, list = [], memory = null, usage = null, sending = null, op = 0, timer = 0, lastKey = null, loadError = '';
  const base = id => 'chat/conversations/' + id;

  mount(root, h`<div class="pw">
    <aside class="pw-side" aria-label="Personas and conversations">
      <h2 class="pw-label">Personas</h2>
      <nav class="pw-roster" aria-label="Choose a persona">${agents.map(a => h`<a href="${href('/personas/' + a.id)}" ${a.id === who.id ? 'aria-current="page"' : ''}>${personaImg(a.persona, 'avatar')}<span><b>${a.name}</b><small>${a.persona.title}</small></span></a>`)}</nav>
      <div class="pw-history" id="history"></div>
    </aside>
    <section class="pw-chat" aria-label="Conversation with ${who.name}">
      <header class="pw-head">${personaImg(p, 'avatar')}<div><h1>${who.name}</h1><p>${p.title} · AI persona</p></div>
        <span class="pw-tools"><button class="icon-btn" data-act="open-history" aria-label="Conversations">${icon('history')}</button><button class="icon-btn" data-act="open-info" aria-label="Profile and memory">${icon('user')}</button>
        <button class="btn secondary sm" data-act="commission">Commission ${first}</button></span></header>
      <div class="pw-log" id="log" role="log" aria-live="polite" aria-label="Messages" tabindex="0"></div>
      <form class="pw-form" id="form" autocomplete="off"><p class="form-error" id="err" role="alert" hidden></p>
        <div class="pw-box"><label class="sr" for="msg">Message to ${who.name}</label><textarea id="msg" rows="1" maxlength="${LIMIT}" placeholder="${live ? 'Message ' + first : 'Chat is not switched on for this server'}" ${live ? '' : 'disabled'}></textarea><button class="btn primary" id="send" aria-label="Send" ${live ? '' : 'disabled'}>${icon('right')}</button></div>
        <p class="pw-fine" id="fine"></p></form>
    </section>
    <aside class="pw-info" aria-label="About ${who.name}"><div class="pw-portrait">${personaImg(p, 'portrait', 'Portrait of ' + who.name + ', a fictional AI persona')}</div>
      <p class="pw-intro">${p.intro}</p><ul class="pw-does">${p.does.map(d => h`<li>${icon('check')}${d}</li>`)}</ul>
      <p class="pw-fine">Works from text you provide. No browsing, code execution, messages, payments or signatures.</p>
      <div class="pw-links"><a class="btn secondary sm" href="${href('/agent/' + who.id)}">View sample</a><button class="btn primary sm" data-act="commission">Commission ${first}</button></div>
      <div id="memory"></div></aside>
    <div class="pw-shade" data-act="close-drawer"></div></div>`);
  const shell = $('.pw', root), log = $('#log', root), msg = $('#msg', root), err = $('#err', root), form = $('#form', root);

  // ---------------------------------------------------------------- drawing
  const fail = m => { err.textContent = m || ''; err.hidden = !m; };
  const mine = () => list.filter(c => c.agent === who.id);
  function drawHistory() {
    const rows = mine();
    mount($('#history', root), h`<div class="pw-hhead"><h2 class="pw-label">Conversations</h2><button class="icon-btn pw-close" data-act="close-drawer" aria-label="Close">${icon('x')}</button></div>
      <button class="btn outline-light sm block" data-act="new" ${signedIn ? '' : 'disabled'}>${icon('plus')}New conversation</button>
      ${!signedIn ? h`<p class="pw-none">Connect your wallet to save conversations to your account.</p>` : rows.length ? h`<ul>${rows.map(c => h`<li><a href="${href('/personas/' + who.id + '/' + c.id)}" ${conv?.id === c.id ? 'aria-current="true"' : ''}><b>${c.title || 'New conversation'}</b><small>${c.busy ? 'Reply on its way' : ago(c.updated)}</small></a><button class="icon-btn" data-del="${c.id}" aria-label="Delete conversation: ${c.title}">${icon('trash')}</button></li>`)}</ul>` : h`<p class="pw-none">No conversations with ${first} yet.</p>`}`);
  }
  function bubble(m, last) {
    if (m.role === 'assistant') return h`<div class="msg from-ai">${personaImg(p, 'avatar')}<div><span class="sr">${who.name}:</span>${markdown(m.content)}${m.truncated ? h`<p class="pw-fine">This reply reached the length limit. Ask ${first} to continue.</p>` : ''}<div class="msg-act"><button data-copymsg="${m.id}">${icon('copy')}Copy</button></div></div></div>`;
    const state = m.status === 'failed' ? h`<div class="msg-state bad">${icon('alert')}<span>${m.error || 'No reply.'}</span>${last && live ? h`<button class="btn secondary sm" data-act="retry">Try again</button>` : ''}</div>`
      : m.status === 'cancelled' ? h`<div class="msg-state">${icon('stop')}<span>Stopped. It may still count towards today’s limit.</span>${last && live ? h`<button class="btn secondary sm" data-act="retry">Ask again</button>` : ''}</div>` : '';
    return h`<div class="msg from-me"><div><span class="sr">You:</span><p>${m.content}</p>${state}${memory?.enabled && m.id ? h`<div class="msg-act"><button data-remember="${m.id}">${icon('bookmark')}Save a note</button></div>` : ''}</div></div>`;
  }
  function drawLog() {
    const rows = conv?.messages || [], busy = !!sending || conv?.busy;
    if (loadError) { mount(log, errorBox(loadError)); return; }
    if (!rows.length && !busy) {
      mount(log, h`<div class="pw-empty">${personaImg(p, 'avatar')}<h2>What are you working on?</h2><p>${p.intro}</p>
        ${live ? h`<div class="pw-starters">${p.starters.map(s => h`<button type="button" data-ex="${s}">${s}${icon('right')}</button>`)}</div>` : h`<div class="notice info">${icon('info')}<div><b>Chat is not switched on for this server</b><p>You can still read ${first}’s sample and commission a deliverable. Server owners: see <a class="link" href="${href('/docs/ai-setup')}">AI setup</a>.</p></div></div>`}
        ${live && !signedIn ? h`<button class="btn primary" data-wallet>${icon('wallet')}Connect wallet to chat</button>` : ''}</div>`);
      return;
    }
    const extra = sending?.text && !rows.some(m => m.status === 'pending') ? h`<div class="msg from-me"><div><p>${sending.text}</p></div></div>` : '';
    mount(log, h`${rows.map((m, i) => bubble(m, i === rows.length - 1 && !busy))}${extra}${busy ? h`<div class="msg from-ai">${personaImg(p, 'avatar')}<div class="thinking"><span class="dots3" aria-hidden="true"><i></i><i></i><i></i></span><span>${first} is writing</span>${conv?.id ? h`<button class="btn secondary sm" data-act="stop">${icon('stop')}Stop</button>` : ''}</div></div>` : ''}`);
    log.scrollTop = log.scrollHeight;
  }
  function drawFoot() {
    const busy = !!sending || conv?.busy;
    if (live) $('#send', root).disabled = busy;
    $('#fine', root).textContent = !live ? 'Nothing is sent from this page while chat is off.' : usage ? `${Math.max(0, usage.limit - usage.used)} of ${usage.limit} replies left today. AI can be wrong, so check facts. Do not share keys or passwords.` : 'AI can be wrong, so check facts. Do not share keys or passwords.';
  }
  function drawMemory() {
    mount($('#memory', root), h`<section class="pw-mem"><h2>Memory</h2>${!signedIn ? h`<p class="pw-fine">Off. Connect a wallet to manage notes ${first} can use.</p>` : !memory ? h`<p class="pw-fine">Memory could not be loaded.</p>` : h`
      <label class="switch"><input type="checkbox" id="memOn" ${memory.enabled ? 'checked' : ''}><span>Let ${first} use my notes</span></label>
      <p class="pw-fine">${memory.enabled ? `Only notes you save here are kept. They are sent with each message to ${first}, and to no other persona.` : memory.notes.length ? 'Off. Your notes are kept but not used.' : 'Off. Nothing is remembered between conversations.'}</p>
      ${memory.notes.length ? h`<ul class="pw-notes">${memory.notes.map(n => h`<li><span>${n.content}</span><button class="icon-btn" data-editnote="${n.id}" aria-label="Edit note">${icon('edit')}</button><button class="icon-btn" data-delnote="${n.id}" aria-label="Delete note">${icon('trash')}</button></li>`)}</ul>` : ''}
      ${memory.enabled ? h`<button class="btn secondary sm" data-act="add-note">${icon('plus')}Add a note</button>` : ''}`}</section>`);
  }
  const draw = () => { if (!alive) return; drawHistory(); drawLog(); drawFoot(); };

  // ---------------------------------------------------------------- data
  const apply = v => { conv = v; usage = v.usage; };
  async function refreshList() { try { const o = await api.get('chat'); if (alive) { list = o.conversations; usage = o.usage; } } catch { /* the open conversation still works */ } }
  function poll() {      // a reply started elsewhere (another tab, or before a reload)
    clearTimeout(timer);
    if (alive && conv?.busy && !sending) timer = setTimeout(async () => { const id = conv?.id; try { const v = await api.get(base(id)); if (alive && conv?.id === id && !sending) { apply(v); draw(); } } catch { /* keep the last state */ } poll(); }, 2500);
  }
  async function expired(e) { if (e.code !== 'auth') return false; await loadConfig(); toast('Your session ended. Connect your wallet to continue.', 'error'); document.dispatchEvent(new CustomEvent('axenqo:wallet')); return true; }

  /** Runs one model request. The conversation is re-read after an error, so the screen always shows what the server saved. */
  async function run(text, call, key) {
    const mineOp = ++op;
    clearTimeout(timer); fail(''); sending = { text, key }; draw();
    let error = null;
    try { const v = await call(); if (alive && op === mineOp) apply(v); }
    catch (e) { error = e; if (conv?.id && e.code !== 'auth') await api.get(base(conv.id)).then(v => { if (alive && op === mineOp) apply(v); }).catch(() => {}); }
    if (!alive || op !== mineOp) return null;
    sending = null;
    await refreshList();
    if (!alive || op !== mineOp) return null;
    draw(); poll();
    if (error && await expired(error)) return error;
    return error;
  }
  async function send() {
    const text = msg.value.trim();
    if (!text || sending || conv?.busy || !live) return;
    if (!store.wallet) { saveDraft(who.id, text); await walletAction(); return; }
    // Same text after a lost connection keeps its key, so the server can recognise it and not ask the model twice.
    if (lastKey?.text !== text) lastKey = { text, id: crypto.randomUUID() };
    const key = lastKey.id;
    msg.value = ''; grow();
    const error = await run(text, async () => {
      if (!conv) {
        const { id } = await api.post('chat/conversations', { agent: who.id });
        if (!alive) throw new Error('left');
        conv = { id, agent: who.id, title: '', busy: false, messages: [] };
        history.replaceState(null, '', href('/personas/' + who.id + '/' + id));
        drawLog();
      }
      return api.post(base(conv.id) + '/messages', { content: text, request_id: key });
    }, key);
    if (!alive) return;
    const saved = conv?.messages.some(m => m.role === 'user' && m.content === text);
    if (error && !saved) { if (!msg.value) msg.value = text; saveDraft(who.id, msg.value); grow(); fail(error.message); }
    else { lastKey = null; saveDraft(who.id, msg.value); }
    if (matchMedia('(min-width: 900px)').matches) msg.focus();
  }

  // ---------------------------------------------------------------- dialogs
  const area = (value, max, label) => h`<label>${label}<textarea id="dlgText" rows="${max > 1000 ? 10 : 3}" maxlength="${max}" autofocus>${value}</textarea></label><p class="form-error" id="dlgErr" role="alert" hidden></p>`;
  function commission() {
    const said = (conv?.messages || []).filter(m => m.role === 'user' && m.status !== 'cancelled').map(m => m.content).join('\n\n') || msg.value.trim();
    const key = 'axenqo.draft.' + who.id, had = sessionStorage.getItem(key) || '';
    dialog({ title: `Commission ${who.name}`, wide: true, body: h`<p>This prepares a task brief from what you wrote. Edit it here, then review the task form. Nothing is sent or paid until you start the task there.</p>${had && had !== said ? h`<p class="pw-fine">It replaces the unsent brief you already have for ${first}.</p>` : ''}${area(said.slice(0, BRIEF_LIMIT), BRIEF_LIMIT, 'Draft brief')}`,
      actions: [{ label: 'Cancel' }, { label: 'Continue to task form', kind: 'primary', onClick: d => { sessionStorage.setItem(key, $('#dlgText', d.root).value); go('/agent/' + who.id); } }] });
  }
  function noteDialog(value, id) {
    dialog({ title: id ? 'Edit note' : 'Save a note', body: h`<p>${first} will see this in every conversation with you until you delete it or turn memory off.</p>${area(value.slice(0, NOTE_LIMIT), NOTE_LIMIT, 'Note')}`,
      actions: [{ label: 'Cancel' }, { label: 'Save note', kind: 'primary', keepOpen: true, onClick: async (d, b) => {
        b.disabled = true;
        try { const content = $('#dlgText', d.root).value, path = `chat/memory/${who.id}/notes`; memory = await (id ? api.put(path + '/' + id, { content }) : api.post(path, { content })); d.close(); drawMemory(); toast('Note saved'); }
        catch (e) { const x = $('#dlgErr', d.root); x.textContent = e.message; x.hidden = false; b.disabled = false; }
      } }] });
  }
  function removeConversation(id) {
    const c = list.find(x => x.id === id);
    dialog({ title: 'Delete this conversation?', body: h`<p>“${c?.title || 'New conversation'}” and its messages will be removed from your account. This cannot be undone.</p>`,
      actions: [{ label: 'Keep it' }, { label: 'Delete', kind: 'danger', onClick: async () => {
        try { await api.del(base(id)); } catch (e) { toast(e.message, 'error'); return; }
        toast('Conversation deleted');
        if (conv?.id === id) { op++; sending = null; conv = null; history.replaceState(null, '', href('/personas/' + who.id)); }
        await refreshList(); draw();
      } }] });
  }

  // ---------------------------------------------------------------- events
  let opener = null;
  const drawer = (name, from) => {
    shell.classList.remove('show-history', 'show-info');
    if (name) { opener = from; shell.classList.add('show-' + name); const box = $(name === 'info' ? '.pw-info' : '#history', root); box.tabIndex = -1; box.focus(); }
    else { opener?.focus(); opener = null; }
  };
  const ACT = {
    retry: () => { if (!sending && conv) run('', () => api.post(base(conv.id) + '/retry')); },
    stop: async () => { const id = conv?.id; if (!id) return; const s = sending; op++; sending = null; clearTimeout(timer); try { const v = await api.post(base(id) + '/cancel', s?.key ? { request_id: s.key, content: s.text } : {}); if (alive && conv?.id === id) apply(v); } catch (e) { fail(e.message); } await refreshList();
      if (conv?.id === id && !conv.busy && list.find(c => c.id === id)?.busy) await api.get(base(id)).then(apply).catch(() => {});   // a retry that started after the stop: show it, with Stop available
      draw(); poll(); },
    new: () => (location.hash === href('/personas/' + who.id) ? (drawer(), msg.focus()) : go('/personas/' + who.id)),
    commission, 'add-note': () => noteDialog(''), 'open-history': b => drawer('history', b), 'open-info': b => drawer('info', b), 'close-drawer': () => drawer(),
  };
  on(shell, 'click', '[data-act]', (e, b) => ACT[b.dataset.act](b));
  on(shell, 'click', '[data-ex]', (e, b) => { msg.value = b.dataset.ex; grow(); saveDraft(who.id, msg.value); msg.focus(); });
  on(shell, 'click', '[data-del]', (e, b) => removeConversation(b.dataset.del));
  on(shell, 'click', '[data-copymsg]', (e, b) => copy(conv.messages.find(m => m.id === +b.dataset.copymsg).content, 'Reply copied'));
  on(shell, 'click', '[data-remember]', (e, b) => noteDialog(conv.messages.find(m => m.id === +b.dataset.remember).content));
  on(shell, 'click', '[data-editnote]', (e, b) => noteDialog(memory.notes.find(n => n.id === +b.dataset.editnote).content, +b.dataset.editnote));
  on(shell, 'click', '[data-delnote]', async (e, b) => { try { memory = await api.del(`chat/memory/${who.id}/notes/${b.dataset.delnote}`); drawMemory(); toast('Note deleted'); } catch (x) { toast(x.message, 'error'); } });
  on(shell, 'click', '[data-retry]', () => document.dispatchEvent(new CustomEvent('axenqo:wallet')));   // re-runs the route
  on(shell, 'change', '#memOn', async (e, c) => { try { memory = await api.put('chat/memory/' + who.id, { enabled: c.checked }); } catch (x) { toast(x.message, 'error'); } drawMemory(); drawLog(); $('#memOn', root)?.focus(); });
  const esc = e => { if (e.key === 'Escape' && (shell.classList.contains('show-history') || shell.classList.contains('show-info'))) drawer(); };
  document.addEventListener('keydown', esc);
  const grow = () => { msg.style.height = 'auto'; msg.style.height = Math.min(msg.scrollHeight, 180) + 'px'; };
  msg.addEventListener('input', () => { saveDraft(who.id, msg.value); fail(''); grow(); });
  msg.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
  form.addEventListener('submit', e => { e.preventDefault(); send(); });

  // ---------------------------------------------------------------- first load
  msg.value = readDraft(who.id); grow();
  drawHistory(); drawFoot(); drawMemory();
  const cleanup = () => { alive = false; clearTimeout(timer); document.removeEventListener('keydown', esc); };
  if (!signedIn) { drawLog(); takeQueued(who.id); return cleanup; }
  if (route.parts[2]) mount(log, skeleton(3)); else drawLog();
  const [, m, c] = await Promise.all([refreshList(), api.get('chat/memory/' + who.id).catch(() => null), route.parts[2] ? api.get(base(encodeURIComponent(route.parts[2]))).catch(e => e) : null]);
  if (!alive) return cleanup;
  memory = m;
  if (c instanceof Error) { if (c.status === 404) loadError = 'This conversation is not available. It may have been deleted, or it belongs to another account.'; else loadError = c.message; }
  else if (c && c.agent !== who.id) { go('/personas/' + c.agent + '/' + c.id); return cleanup; }
  else if (c) apply(c);
  draw(); drawMemory(); poll();
  if (takeQueued(who.id) && msg.value.trim() && !conv) send();
  return cleanup;
}
