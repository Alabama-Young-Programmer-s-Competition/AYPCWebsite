// Only literal template markup is trusted. All dynamic text and quoted attribute values are escaped.
class Markup {
  constructor(readonly value: string) { }
}

function escape(value: unknown): string {
  if (value instanceof Markup) return value.value
  if (Array.isArray(value)) return value.map(escape).join('')
  if (value === false || value == null) return ''
  return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", "&#39;")
}

export function html(strings: TemplateStringsArray, ...values: unknown[]) {
  return new Markup(strings.reduce((out, s, i) => out + (i ? escape(values[i - 1]) : '') + s, ''))
}

export function el<T extends HTMLElement = HTMLElement>(selector: string, parent: ParentNode = document) {
  const node = parent.querySelector<T>(selector)
  if (!node) throw Error('Missing element ' + selector)
  return node
}

export function put(selector: string | HTMLElement, markup: Markup) {
  const node = typeof selector === 'string' ? el(selector) : selector
  node.innerHTML = markup.value
}

export const icon = (name: string) => html`<i data-lucide="${name}" aria-hidden="true"></i>`
export const empty = (text: string) => html`<p class="empty">${text}</p>`
export const option = (id: string, name: string, selected = false) => html`<option value="${id}" ${selected && 'selected'}>${name}</option>`
export const check = (name: string, label: string, checked = false, value = 'yes') => html`
<label><input type="checkbox" name="${name}" value="${value}" ${checked && 'checked'}>${label}</label>`

export function badge(text: string) {
  const tone = ['Solved', 'Accepted', 'Easy', 'live', 'published', 'Approved'].includes(text) ? 'good' :
    ['Running', 'Queued', 'Medium', 'Pending', 'Frozen'].includes(text) ? 'warn' :
      /Error|Wrong|Exceeded|Hard/.test(text) ? 'bad' : ''
  return html`<span class="badge ${tone}">${text}</span>`
}

export function panel(title: string, body: unknown, action?: Markup, variant = '') {
  if (!title && !action) return html`<div class="panel ${variant}">${body}</div>`
  return html`<section class="panel ${variant}"><header class="${!title ? 'toolbar' : ''}">
    ${title && html`<h2>${title}</h2>`}${action}</header>${body}</section>`
}

export function table(head: string[], rows: Markup[], message = 'No records yet', numeric: string[] = []) {
  if (!rows.length) return empty(message)
  return html`<div class="table-scroll" tabindex="0"><table><thead><tr>${head.map(h => html`<th scope="col" class="${numeric.includes(h) ? 'number' : ''}">${h}</th>`)}</tr></thead>
  <tbody>${rows}</tbody></table></div>`
}

export function skeleton(label: string, rows = 4) {
  return html`<div class="skeleton" role="status">${label}…${Array.from({length:rows}, () => html`<div></div>`)}</div>`
}
