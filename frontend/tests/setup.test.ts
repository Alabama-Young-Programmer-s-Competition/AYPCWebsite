import { expect, it } from 'vitest'
import { settingsData, setup } from '../src/pages/admin'
import { controlsFor } from '../src/pages/contest'
import type { EventData, Settings, View } from '../src/types'

const config = { opens: 10, closes: 20, start: 30, practice: 15, freeze: 40, languages: ['python'] } as Settings

it('clears all automatic times when switching to manual', () => {
  const form = new FormData()
  form.append('languages', 'python')
  form.append('opens', '2026-01-01T10:00')
  const saved = settingsData(form, config)
  expect(saved.config).toMatchObject({ opens: 0, closes: 0, start: 0, practice: 0, freeze: 0 })
  form.append('scheduled', 'yes')
  expect(() => settingsData(form, config)).toThrow('three schedule times')
})

it('offers direct start only for manual drafts and admin accounts', () => {
  const draft = { role: 'admin', state: 'draft', config } as EventData
  expect(controlsFor(draft).value).not.toContain('Start now')
  const manual = { ...draft, config: {} as Settings }
  expect(controlsFor(manual).value).toContain('Start now')
  expect(controlsFor(manual).value).toContain('Open registration')
  expect(controlsFor({ ...manual, role: 'competitor' }).value).toBe('')
})

it('points directly to an unfinished problem and only shows launch after it counts', () => {
  const view = {
    me: { languages: {} },
    e: {
      state: 'draft', role: 'admin', config: { languages: [], duration: 45 },
      divisions: [{ id: 'd', name: 'Novice' }], teams: [],
      problems: [{ id: 'echo', title: 'Echo', practice: true, published: false, divisions: ['d'] }],
      checklist: { 'Published problems in every division': false }
    }
  } as unknown as View
  const blocked = setup(view).value
  expect(blocked).toContain('main round problem for Novice')
  expect(blocked).toContain('data-go="Edit/echo"')
  expect(blocked).not.toContain('data-id="start"')
  Object.assign(view.e.problems[0], { published: true, practice: false })
  view.e.checklist['Published problems in every division'] = true
  expect(setup(view).value).toContain('data-id="start"')
})
