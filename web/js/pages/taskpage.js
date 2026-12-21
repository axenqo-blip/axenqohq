import { h, mount, icon } from '../util.js';
import { href, go } from '../router.js';
import { store } from '../store.js';
import { mountTask } from '../taskview.js';

export async function render({ root, route, setTitle }) {
  const id = route.parts[1];
  mount(root, h`<div class="wrap section-top narrow-page"><nav class="crumbs" aria-label="Breadcrumb"><a href="${store.wallet ? href('/workspace/tasks') : href('/market')}">${store.wallet ? 'Workspace' : 'Marketplace'}</a>${icon('chev_r')}<span>${id}</span></nav><div id="tv" class="task-page"></div></div>`);
  const ctl = mountTask(root.querySelector('#tv'), id, { onChange: t => setTitle(t.title || id) });
  return () => ctl.destroy();
}
