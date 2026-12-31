import { afterEach, expect, it, vi } from 'vitest'
import { BufferQueue, monitor, type Policy } from '../src/services/integrity'
import { disclosure } from '../src/pages/integrity'
import { settingsData } from '../src/pages/admin'
import type { Settings, View } from '../src/types'

function storage() {
  const records = new Map<string, string>()
  vi.stubGlobal('sessionStorage', {
    getItem: (key: string) => records.get(key),
    setItem: (key: string, value: string) => records.set(key, value),
    removeItem: (key: string) => records.delete(key)
  })
  return records
}

function player(c: Partial<Policy>) {
  return { me: { id: 'student' }, e: {
    now: 100, ends: 400000, id: 'event', team: { id: 'red' }, eligible: true, role: 'competitor', state: 'live',
    config: { integrity: c }
  } } as View
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('retains an unsent snapshot through refresh and retries the original ID', async () => {
  const records = storage()
  const queue = new BufferQueue('activity', async () => { throw Error('offline') })
  const item = { key: 'replay01', kind: 'edit' as const, at: 100, source: 'synthetic', language: 'c', problem_id: 'A' }
  queue.add(item)
  await queue.flush()
  expect(records.size).toBe(1)
  const send = vi.fn().mockResolvedValue(null)
  const restored = new BufferQueue('activity', send)
  await Promise.all([restored.flush(), restored.flush()])
  expect(send).toHaveBeenCalledExactlyOnceWith([item])
  expect(records.size).toBe(0)
})

it('batches changes, deduplicates repeated tab and problem events, and stops listeners', async () => {
  vi.useFakeTimers()
  storage()
  const doc = Object.assign(new EventTarget(), { hidden: false, hasFocus: () => true })
  vi.stubGlobal('window', new EventTarget())
  vi.stubGlobal('document', doc)
  const send = vi.fn().mockResolvedValue(null)
  const warn = vi.fn()
  const tracker = monitor(player({ tabs: true, paste: true, warnings: true, paste_chars: 50 }), send, warn)!
  tracker.open('A')
  tracker.open('A')
  tracker.edit('python', 'should not be sent', 80)
  tracker.paste('python', 100)
  expect(warn).toHaveBeenCalledOnce()
  doc.hidden = true
  doc.dispatchEvent(new Event('visibilitychange'))
  doc.dispatchEvent(new Event('visibilitychange'))
  doc.hidden = false
  doc.dispatchEvent(new Event('visibilitychange'))
  expect(send).not.toHaveBeenCalled()
  await vi.advanceTimersByTimeAsync(15000)
  expect(send.mock.calls[0][0].map((x: {kind: string}) => x.kind)).toEqual(['open','paste','leave','return'])
  expect(send.mock.calls[0][0][1].amount).toBe(100)
  tracker.stop()
  doc.hidden = true
  doc.dispatchEvent(new Event('visibilitychange'))
  await vi.advanceTimersByTimeAsync(30000)
  expect(send).toHaveBeenCalledOnce()
})

it('does not monitor disabled, unacknowledged or finished sessions', () => {
  const w = player({})
  expect(monitor(w, vi.fn(), vi.fn())).toBeUndefined()
  w.e.config.integrity.history = true
  w.e.needs_agreement = true
  expect(monitor(w, vi.fn(), vi.fn())).toBeUndefined()
  expect(disclosure(w.e).value).toContain('Code editing history'.toLowerCase())
  w.e.needs_agreement = false
  w.e.state = 'finished'
  expect(monitor(w, vi.fn(), vi.fn())).toBeUndefined()
})

it('serializes integrity settings without enabling unchecked switches', () => {
  const form = new FormData()
  form.append('languages','python')
  form.append('integrity_tabs','yes')
  form.append('integrity_paste_chars','400')
  const config = { integrity: { tabs: false, history: true, paste_chars: 300 } } as Settings
  expect(settingsData(form, config).config.integrity).toEqual({ tabs: true, history: false, paste_chars: 400 })
})
