import type { View } from '../types'

export const switches = {
  tabs: 'Tab departures and returns', focus: 'Window focus changes', fullscreen: 'Fullscreen exits',
  paste: 'Editor paste sizes', warnings: 'Large paste warnings', history: 'Code editing history',
  similarity: 'Post-contest similarity scans', agreement: 'Require participant agreement',
  manual_review: 'Manual submission review'
}
export const thresholds = {
  paste_chars: 'Large paste (characters)', switches: 'Tab departures in 5 min', exits: 'Fullscreen exits in 5 min',
  addition: 'Large addition (characters)', absence_seconds: 'Extended absence (seconds)',
  match_percent: 'Similarity (%)', retention_days: 'Retention after end (days)'
}
export type Policy = Record<keyof typeof switches, boolean> & Record<keyof typeof thresholds, number>
export type Activity = {
  kind: 'open' | 'paste' | 'edit' | 'leave' | 'return' | 'blur' | 'focus' | 'exit'
  problem_id?: string; language?: string; amount?: number; source?: string
}
type Item = Activity & { key: string; at: number }

export function tracking(c: Policy) {
  return c.tabs || c.focus || c.fullscreen || c.paste || c.history || c.similarity || c.manual_review
}

// One bounded, per-tab retry buffer. Only discard acknowledged IDs after a successful request.
export class BufferQueue {
  private items: Item[] = []
  private busy = false
  constructor(private key: string, private send: (events: Item[]) => Promise<unknown>) {
    try {
      const stored = JSON.parse(sessionStorage.getItem(key) || '[]')
      if (Array.isArray(stored)) this.items = stored.slice(-64)
    } catch { /* Storage unavailable. Continue in memory. */ }
  }
  private save() {
    try {
      if (this.items.length) sessionStorage.setItem(this.key, JSON.stringify(this.items))
      else sessionStorage.removeItem(this.key)
    } catch { /* In-memory retry still works. */ }
  }
  add(item: Item) {
    this.items.push(item)
    while (this.items.length > 64 || this.items.reduce((n, x) => n + (x.source?.length || 0), 0) > 180000) this.items.shift()
    this.save()
  }
  async flush() {
    if (this.busy || !this.items.length) return
    this.busy = true
    const batch: Item[] = []
    let bytes = 0
    for (const item of this.items.slice(0, 32)) {
      bytes += new TextEncoder().encode(item.source || '').length
      if (bytes > 150000) break
      batch.push(item)
    }
    try {
      await this.send(batch)
      const sent = new Set(batch.map(x => x.key))
      this.items = this.items.filter(x => !sent.has(x.key))
      this.save()
    } catch { /* Retry on the next interval, without blocking submissions. */ }
    finally { this.busy = false }
  }
}

export function monitor(w: View, send: (events: Item[]) => Promise<unknown>, notify: (text: string) => void) {
  const { e } = w
  const c = e.config.integrity
  if (e.preview || e.role !== 'competitor' || !e.team || !e.eligible || e.needs_agreement || e.state !== 'live' || !c || !tracking(c)) return
  const key = 'aypc:events:' + JSON.stringify([w.me.id, e.id, e.team.id])
  const queue = new BufferQueue(key, send)
  const abort = new AbortController()
  const options = { signal: abort.signal }
  let deadline = e.ends
  const start = performance.now()
  const stamp = () => Math.round(e.now + performance.now() - start)
  let problem: string | undefined
  let hidden = document.hidden, focused = document.hasFocus(), full = !!document.fullscreenElement
  function add(event: Activity) {
    const at = stamp()
    if (at < deadline) queue.add({ problem_id: problem, ...event, key: crypto.randomUUID(), at })
  }
  if (c.tabs) document.addEventListener('visibilitychange', () => {
    if (hidden === document.hidden) return
    hidden = document.hidden
    add({ kind: hidden ? 'leave' : 'return' })
    if (!hidden) notify('Tab change recorded. Please stay on the competition page.')
  }, options)
  function focus(value: boolean) {
    if (value === focused) return
    focused = value
    add({ kind: value ? 'focus' : 'blur' })
  }
  if (c.focus) {
    window.addEventListener('blur', () => focus(false), options)
    window.addEventListener('focus', () => focus(true), options)
  }
  if (c.fullscreen) document.addEventListener('fullscreenchange', () => {
    if (full && !document.fullscreenElement) {
      add({ kind: 'exit' })
      notify('Fullscreen exit recorded. Return to fullscreen when ready.')
    }
    full = !!document.fullscreenElement
  }, options)
  const flush = () => { void queue.flush() }
  window.addEventListener('pagehide', flush, options)
  window.addEventListener('online', flush, options)
  const timer = setInterval(flush, 15000)
  return {
    extend(ends: number) { deadline = ends },
    open(pid?: string) {
      if (pid && pid !== problem) add({ kind: 'open', problem_id: pid })
      problem = pid
    },
    edit(language: string, source: string, amount: number) {
      if (c.history && problem && !source.includes('\0') && new TextEncoder().encode(source).length <= 65536) {
        add({ kind: 'edit', language, source, amount })
      }
    },
    paste(language: string, amount: number) {
      if (c.paste && problem) add({ kind: 'paste', language, amount })
      if (c.warnings && amount >= c.paste_chars) notify('Large paste. Only use code allowed by the contest rules.')
    },
    stop() { clearInterval(timer); abort.abort(); flush() }
  }
}
export type Monitor = ReturnType<typeof monitor>
