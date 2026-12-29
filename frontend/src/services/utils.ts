export function duration(ms: number) {
  const s = Math.max(0, Math.ceil(ms / 1000))
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map(n => String(n).padStart(2, '0')).join(':')
}

export function dateInput(ms: number) {
  return ms ? new Date(ms - new Date(ms).getTimezoneOffset() * 60000).toISOString().slice(0, 16) : ''
}

export const clock = (ms: number) => new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
export const draftKey = (...ids: string[]) => 'aypc:source:' + JSON.stringify(ids)

export function toggle(items: string[], value: string) {
  return items.includes(value) ? items.filter(i => i !== value) : [...items, value]
}

export function parseCases(text: string) {
  const cases: unknown = JSON.parse(text)
  if (!Array.isArray(cases) || cases.some(x => typeof x?.stdin !== 'string' || typeof x?.expected !== 'string'))
    throw Error('Expected an array of stdin and expected strings.')
  return cases
}
