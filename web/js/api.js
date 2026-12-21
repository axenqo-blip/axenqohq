// Thin fetch wrapper. Errors carry the server's plain-language message.
export class ApiError extends Error { constructor(message, status, code, field) { super(message); this.status = status; this.code = code; this.field = field; } }

async function call(method, path, body) {
  let res;
  try {
    res = await fetch('/api/' + path, { method, headers: body === undefined ? {} : { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError('AXENQO could not be reached. Check that the server is still running, then try again.', 0, 'network');
  }
  let data = {};
  try { data = await res.json(); } catch { /* non-JSON error page */ }
  if (!res.ok) throw new ApiError(data.error || 'Request failed. Try again.', res.status, data.code, data.field);
  return data;
}
export const api = {
  get: p => call('GET', p),
  post: (p, b = {}) => call('POST', p, b),
  put: (p, b = {}) => call('PUT', p, b),
  del: p => call('DELETE', p),
};
