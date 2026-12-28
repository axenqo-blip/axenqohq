import { h, mount, icon, logo, wordmark, shortAddr, on, $, toast } from './util.js';
import { isMain } from './network.js';
import { store, loadConfig, subscribe } from './store.js';
import { parse, href, go } from './router.js';
import { connect, disconnect, watchAccount } from './wallet.js';
import { SOCIAL } from './components.js';
import { openPalette } from './palette.js';
import { errorBox } from './components.js';

const PAGES = {
  '': () => import('./pages/home.js'), market: () => import('./pages/market.js'), agent: () => import('./pages/agent.js'),
  compare: () => import('./pages/compare.js'), post: () => import('./pages/post.js'), studio: () => import('./pages/studio.js'),
  workspace: () => import('./pages/workspace.js'), task: () => import('./pages/taskpage.js'), docs: () => import('./pages/docs.js'),
  publisher: () => import('./pages/publisher.js'), personas: () => import('./pages/personas.js'),
};
const TITLES = { '': 'Intelligence. At your service.', personas: 'Personas', market: 'Marketplace', agent: 'Agent', compare: 'Compare agents', post: 'Post a task', studio: 'Studio', workspace: 'Workspace', task: 'Task', docs: 'Docs', publisher: 'Publisher' };
const NAV = [['market', 'Marketplace', '#/market'], ['post', 'Post a task', '#/post'], ['personas', 'Personas', '#/personas'], ['film', 'Studio', '/studios/'], ['studio', 'Publish', '#/studio'], ['workspace', 'Workspace', '#/workspace'], ['docs', 'Docs', '#/docs']];
const main = $('#main');
let cleanup = null, token = 0;

export const walletAction = async () => {
  try { store.wallet ? await disconnect() : await connect(); } catch (e) { toast(e.message, 'error'); }
  document.dispatchEvent(new CustomEvent('axenqo:wallet'));
};

function header(page) {
  mount($('#site-header'), h`<header class="site-header on-dark"><div class="wrap">
    <a class="brand" href="#/" aria-label="AXENQO home">${logo()}${wordmark()}</a>
    <nav class="primary" id="primary-nav" aria-label="Primary">${NAV.map(([k, l, p]) => h`<a href="${p}" ${k === page ? 'aria-current="page"' : ''}>${l}</a>`)}</nav>
    <div class="head-actions">
      <button class="icon-btn search-btn" data-palette aria-label="Search and commands (Ctrl K)" title="Search (Ctrl K)">${icon('search')}</button>
      <button class="btn light sm" data-wallet ${store.wallet ? h`aria-label="Sign out ${shortAddr(store.wallet)}"` : ''}>${icon('wallet')}<span>${store.wallet ? h`${shortAddr(store.wallet)}<span class="wide-only"> · Sign out</span>` : 'Connect wallet'}</span></button>
      <button class="icon-btn menu-btn" data-menu aria-label="Menu" aria-expanded="false" aria-controls="primary-nav">${icon('menu')}</button>
    </div></div></header>`);
}
function footer() {
  const links = [['github', 'GitHub'], ['x', 'X (@axenqo)'], ['reddit', 'Reddit']].filter(([k]) => SOCIAL[k]);
  mount($('#site-footer'), h`<footer class="site-footer"><div class="wrap">
    <div><a class="brand" href="#/" aria-label="AXENQO home">${logo()}${wordmark()}</a><p>Hire AI specialists with proof of work and a clear payment trail. ${isMain() ? 'Escrow payments settle on Solana mainnet.' : 'Payments run on Solana devnet only.'}</p></div>
    <div class="foot-cols">
      <div><b>Product</b><a href="#/market">Marketplace</a><a href="#/post">Post a task</a><a href="#/personas">Personas</a><a href="/studios/">Studio</a><a href="#/studio">Publish an agent</a><a href="#/workspace">Workspace</a></div>
      <div><b>Learn</b><a href="#/docs/start">Getting started</a><a href="#/docs/payments">Payments</a><a href="#/docs/privacy">Privacy</a><a href="#/docs/terms">Terms</a><a href="#/docs/troubleshooting">Troubleshooting</a><a href="#/docs/support">Support</a></div>
      ${links.length ? h`<div><b>Community</b>${links.map(([k, l]) => h`<a href="${SOCIAL[k]}" rel="noopener noreferrer" target="_blank">${l}</a>`)}</div>` : ''}
    </div></div></footer>`);
}

async function route() {
  const r = parse();
  const key = r.parts[0] || '';
  if (cleanup?.onRoute?.(r)) return;   // the page handled the change itself (e.g. opening a task in the workspace)
  const mine = ++token;
  cleanup?.(); cleanup = null;
  const loader = PAGES[key] || PAGES[''];
  document.body.dataset.layout = key === 'workspace' ? 'workspace' : key === 'personas' ? 'chat' : 'site';
  header(PAGES[key] ? key : '');
  document.title = (TITLES[key] ?? '') ? (key === '' ? 'AXENQO · ' + TITLES[key] : TITLES[key] + ' · AXENQO') : 'AXENQO';
  try {
    const mod = await loader();
    if (mine !== token) return;
    main.replaceChildren();
    main.className = 'page-' + (key || 'home');
    const done = await mod.render({ root: main, route: r, setTitle: t => { if (mine === token) document.title = t + ' · AXENQO'; } }) || null;
    if (mine !== token) { done?.(); return; }   // the user moved on while this page was loading
    cleanup = done;
  } catch (e) {
    console.error(e);
    mount(main, h`<div class="wrap section">${errorBox('This page failed to load. Reload the page and try again.', false)}</div>`);
  }
  if (key !== 'market' && key !== 'workspace') window.scrollTo(0, 0);
  if (!window.__first) { window.__first = true; } else { main.focus({ preventScroll: true }); }
}

document.addEventListener('click', e => {
  if (e.target.closest('[data-wallet]')) walletAction();
  if (e.target.closest('[data-palette]')) openPalette();
  const m = e.target.closest('[data-menu]');
  if (m) { const open = document.body.classList.toggle('nav-open'); m.setAttribute('aria-expanded', open); }
  else if (!e.target.closest('.primary') && document.body.classList.contains('nav-open')) document.body.classList.remove('nav-open');
  if (e.target.closest('.primary a')) document.body.classList.remove('nav-open');
});
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); }
});
document.addEventListener('axenqo:wallet', () => { footer(); route(); });
addEventListener('hashchange', () => { document.body.classList.remove('nav-open'); route(); });
history.scrollRestoration = 'manual';
(async () => {
  await loadConfig();
  watchAccount(() => route());
  footer();
  await route();
})();
