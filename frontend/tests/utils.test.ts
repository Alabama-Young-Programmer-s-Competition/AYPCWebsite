import { html, option } from '../src/components/ui'
import { describe, it, expect } from 'vitest'
import { duration, dateInput, draftKey, parseCases, toggle } from '../src/services/utils'

describe('competition tools', () => {
  it('clamps expired timers and rounds up', () => {
    expect(duration(-1)).toBe('00:00:00')
    expect(duration(3600001)).toBe('01:00:01')
  })
  it('preserves local schedule minutes', () => {
    const ms = new Date(2026, 3, 30, 10, 15).valueOf()
    expect(Date.parse(dateInput(ms))).toBe(ms)
  })
  it('separates accounts and teams', () => {
    expect(draftKey('a', 'bc')).not.toEqual(draftKey('ab', 'c'))
    expect(draftKey('x', 'a')).not.toEqual(draftKey('x', 'b'))
  })
  it('validates private case imports', () => {
    expect(parseCases('[{"stdin":"","expected":"0"}]')).toHaveLength(1)
    expect(() => parseCases('[{"stdin":"data"}]')).toThrow()
  })
  it('removes disabled languages', () => {
    expect(toggle(['cpp', 'java'], 'cpp')).toEqual(['java'])
  })
})


describe('HTML rendering', () => {
  it('escapes markup and attributes while preserving nested templates', () => {
    const result = html`<select>${option('"test','a < b & c')}</select>`.value
    expect(result).toContain('value="&quot;test"')
    expect(result).toContain('a &lt; b &amp; c')
    expect(result).toContain('<option')
  })
  it('keeps false attributes absent and renders numeric zero', () => {
    expect(html`<button ${false}>⭐${0}</button>`.value).toBe('<button >⭐0</button>')
  })
})
