import { expect, it } from 'vitest'
import { languageOptions } from '../src/pages/admin'
import type { Profile } from '../src/types'

const organizer: Profile = {
  id: 'admin', email: 'admin@example.test', admin: 1, disabled: 0, demo: false, mock: false,
  worker_mode: true, worker_languages: ['python', 'cpp'],
  languages: {
    python: { name: 'Python 3', extension: '.py', editor: 'python' },
    c: { name: 'C', extension: '.c', editor: 'c' },
    cpp: { name: 'C++', extension: '.cpp', editor: 'cpp' },
    java: { name: 'Java', extension: '.java', editor: 'java' }
  }
}

it('shows new capabilities while preserving checked offline languages', () => {
  const options = languageOptions(organizer, ['c']).value
  expect(options).toContain('value="c" checked')
  expect(options).toContain('value="cpp"')
  expect(options).not.toContain('value="java"')
})

it('keeps the hosted provider language list independent from worker heartbeats', () => {
  expect(languageOptions({ ...organizer, worker_mode: false }, []).value).toContain('value="java"')
})
