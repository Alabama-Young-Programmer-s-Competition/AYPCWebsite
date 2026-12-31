import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { el, html, option, badge, panel, empty } from '../components/ui'
import type { View } from '../types'

export function solve({ page, e, me }: View) {
  const p = e.problems.find(x => x.id === page.split('/')[1])
  if (!p) return empty('Problem unavailable')
  const statement = panel('Problem statement', html`<article class="pad statement">
    ${p.bonus_of && html`<h3>Bonus · ${e.problems.find(x=>x.id===p.bonus_of)?.title}</h3><p>${p.eligibility} ${p.prize}</p>`}
    <small class="problem-meta">${p.prize_only ? 'Prize only' : p.points + ' points'} · ${p.seconds || e.config.seconds} s · ${p.memory || e.config.memory} MB</small>
    <p>${Object.entries(p.language_seconds || {}).map(([l,s])=>html`${me.languages[l]?.name} · ${s}s `)}${p.allowed_languages?.length ? 'Allowed: '+p.allowed_languages.join(', ') : ''}</p>
    <div id="markdown"></div>
    ${p.assets?.includes('png') && html`<div id="diagram">Loading diagram…</div>`}
    ${p.assets?.includes('pdf') && html`<button data-action="pdf" data-id="${p.id}">Download statement PDF</button>`}
    ${Object.entries({ Input: p.input_format, Output: p.output_format, Constraints: p.constraints }).map(([key, value]) =>
    value && html`<h3>${key}</h3><p>${value}</p>`)}
    ${p.examples.map((sample, i) => html`<h3>Example ${i + 1}</h3>Input<pre>${sample.stdin}</pre>Output<pre>${sample.expected}</pre>`)}
    </article>`, badge(p.difficulty))
  const languages = e.config.languages.filter(l => !p.allowed_languages?.length || p.allowed_languages.includes(l))
  const solution = languages.length ? panel('Solution', html`
    <div id="editor" class="editor"></div><div class="pad stack">
    <label>Upload solution<input id="upload" type="file"></label>
    <small>Standard input / output · 64 KiB limit <span id="java" hidden> · Use class Main${me.reviewed_java && ' · An administrator must review Java source before judging.'}</span></small>
    ${me.mock && html`<p>Mock judge · Include MOCK_ACCEPT for a passing fixture.</p>`}
    <button data-action="submit" class="primary" ${!p.practice && e.state !== 'live' && 'disabled'}>Submit solution</button></div>`,
    html`<select id="language" aria-label="Programming language">${languages.map(l => option(l, me.languages[l].name))}</select>`, 'editor-panel')
    : empty('No judging language is available for this event.')
  return html`<div class="split ${e.role !== 'competitor' ? 'read-only' : ''}">${statement}${e.role === 'competitor' && !e.preview && solution}</div>`
}

export function renderMarkdown(text: string, target = el('#markdown')) {
  const source = marked.parse(text, { async: false })
  target.innerHTML = DOMPurify.sanitize(source, {
    ALLOWED_TAGS: ['p', 'strong', 'em', 'code', 'pre', 'ul', 'ol', 'li', 'br', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'table', 'thead', 'tbody', 'tr', 'td', 'th'],
    ALLOWED_ATTR: []
  })
}
