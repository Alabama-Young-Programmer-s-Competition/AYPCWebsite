import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { el, html, option, badge, panel, empty } from '../components/ui'
import type { View } from '../types'

export function solve({ page, e, me }: View) {
  const p = e.problems.find(x => x.id === page.split('/')[1])
  if (!p) return empty('Problem unavailable')
  const statement = panel('Problem statement', html`<article class="pad statement">
    <small class="problem-meta">${p.points} points · ${p.seconds || e.config.seconds} s · ${p.memory || e.config.memory} MB</small>
    <div id="markdown"></div>
    ${Object.entries({ Input: p.input_format, Output: p.output_format, Constraints: p.constraints }).map(([key, value]) =>
    value && html`<h3>${key}</h3><p>${value}</p>`)}
    ${p.examples.map((sample, i) => html`<h3>Example ${i + 1}</h3>Input<pre>${sample.stdin}</pre>Output<pre>${sample.expected}</pre>`)}
    </article>`, badge(p.difficulty))
  const languages = e.config.languages
  const solution = languages.length ? panel('Solution', html`
    <div id="editor" class="editor"></div><div class="pad stack">
    <label>Upload solution<input id="upload" type="file"></label>
    <small>Standard input / output · 64 KiB limit <span id="java" hidden> · Use class Main${me.reviewed_java && ' · An administrator must review Java source before judging.'}</span></small>
    ${me.mock && html`<p>Mock judge · Include MOCK_ACCEPT for a passing fixture.</p>`}
    <button data-action="submit" class="primary" ${!p.practice && e.state !== 'live' && 'disabled'}>Submit solution</button></div>`,
    html`<select id="language" aria-label="Programming language">${languages.map(l => option(l, me.languages[l].name))}</select>`, 'editor-panel')
    : empty('No judging language is available for this event.')
  return html`<div class="split ${e.role !== 'competitor' ? 'read-only' : ''}">${statement}${e.role === 'competitor' && solution}</div>`
}

export function renderMarkdown(text: string) {
  const source = marked.parse(text, { async: false })
  el('#markdown').innerHTML = DOMPurify.sanitize(source, {
    ALLOWED_TAGS: ['p', 'strong', 'em', 'code', 'pre', 'ul', 'ol', 'li', 'br', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'table', 'thead', 'tbody', 'tr', 'td', 'th'],
    ALLOWED_ATTR: []
  })
}
