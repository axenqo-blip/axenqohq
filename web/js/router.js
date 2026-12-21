// Hash router with query strings: #/market?q=plan&type=Strategy. Filters therefore survive Back and reload.
const LEGACY = { market: '/market', studio: '/studio', work: '/workspace', guide: '/docs', home: '/' };
export function parse(hash = location.hash) {
  let raw = hash.replace(/^#/, '');
  if (!raw.startsWith('/')) {
    const [first, id] = raw.split('/');
    if (first === 'task' && id && !/^AXQ-/.test(id)) raw = '/agent/' + id;
    else raw = (LEGACY[first] || '/') + (id ? '/' + id : '');
  }
  const [path, qs = ''] = raw.split('?');
  const parts = path.split('/').filter(Boolean).map(decodeURIComponent);
  return { path: '/' + parts.join('/'), parts, query: Object.fromEntries(new URLSearchParams(qs)), raw };
}
export function href(path, query = {}) {
  const q = new URLSearchParams(Object.entries(query).filter(([, v]) => v !== '' && v != null)).toString();
  return '#' + path + (q ? '?' + q : '');
}
export function go(path, query) { location.hash = href(path, query).slice(1); }
// Update the query without adding a history entry and without re-rendering the page.
export function replaceQuery(query) {
  const r = parse();
  const next = href(r.path, query);
  history.replaceState(null, '', location.pathname + location.search + next);
}
