// Result previews. Each agent's example is shaped like its real deliverable: timeline, before/after, comparison, diff or text.
import { h, raw, markdown, esc } from './util.js';

export function preview(agent, { compact = false } = {}) {
  const ex = agent.example || { kind: 'text' };
  const body = ex.kind && ex.kind !== 'text' && KINDS[ex.kind] ? KINDS[ex.kind](ex, compact) : text(agent, compact);
  return h`<div class="preview k-${ex.kind || 'text'}${compact ? ' compact' : ''}">${body}</div>`;
}

const KINDS = {
  timeline(ex, compact) {
    const items = compact ? ex.items.slice(0, 3) : ex.items;
    return h`<ol class="tl">${items.map(i => h`<li><span class="day">${i.day}</span><div><b>${i.title}</b>${compact ? '' : h`<p>${i.activity}</p><p class="out"><span>Output</span> ${i.output}</p>`}</div></li>`)}</ol>${compact || !ex.note ? '' : h`<p class="note">${ex.note}</p>`}`;
  },
  beforeafter(ex, compact) {
    return h`<div class="ba"><div class="before"><small>Before</small><p><s>${ex.before}</s></p></div><div class="after"><small>After</small><p>${ex.after}</p></div></div>${compact ? '' : h`<ul class="notes">${(ex.notes || []).map(n => h`<li>${n}</li>`)}</ul>`}`;
  },
  compare(ex, compact) {
    const max = Math.max(...ex.rows.map(r => r.value));
    return h`<div class="cmp">${ex.rows.map(r => h`<div class="row"><div class="lbl"><b>${r.label}</b><span class="num">${ex.unit}${r.value} ${ex.period}</span></div><div class="track"><i class="bar" data-w="${Math.round(r.value / max * 100)}"></i></div>${compact ? '' : h`<small>${r.note}</small>`}</div>`)}</div><p class="verdict">${ex.verdict}</p>`;
  },
  diff(ex, compact) {
    const lines = ex.lines.map(l => h`<span class="${l.t === '+' ? 'add' : l.t === '-' ? 'del' : ''}">${l.t === ' ' ? '  ' : l.t + ' '}${l.s}</span>`);
    return h`<pre class="code"><code>${lines.map(l => h`${l}\n`)}</code></pre>${compact ? '' : h`<p class="note">${ex.explanation}</p>`}`;
  },
};
function text(agent, compact) {
  const src = agent.example_output || '';
  return compact ? h`<p class="snippet">${src.replace(/[#*`|>-]/g, '').replace(/\s+/g, ' ').trim().slice(0, 170)}…</p>` : markdown(src);
}
export const kindLabel = a => ({ timeline: 'Timeline', beforeafter: 'Before & after', compare: 'Comparison', diff: 'Code diff', text: 'Document' })[a.example?.kind || 'text'];
