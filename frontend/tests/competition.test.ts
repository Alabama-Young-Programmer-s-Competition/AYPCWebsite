import { expect, it } from 'vitest'
import { board, counters, history, messages, problems } from '../src/pages/contest'
import { problemForm } from '../src/pages/admin'
import { detectLanguage } from '../src/services/language'
import type { View } from '../src/types'
import portal from '../pages/portal.html?raw'
import session from '../src/services/session.ts?raw'
import main from '../src/main.ts?raw'
import editor from '../src/components/editor.ts?raw'

const w = {
  me: { languages: {} },
  e: {
    name: 'Fixture', role: 'competitor', config: { languages: ['python'] }, state: 'live',
    history: [{ problem_id:'p', language:'python', verdict:'Accepted' }],
    divisions: [{id:'a',name:'Advanced'}, {id:'b',name:'Novice'}],
    problems: [{id:'p', title:'Long <test> title', published:true, divisions:['a','b']}],
    board: [{id:'one',division_id:'a',name:'One',rank:1},{id:'two',division_id:'b',name:'Two',rank:2}],
    questions: [{id:'q',message:'Original',replies:[{id:'r',parent_id:'q',message:'Follow-up',staff:1}]}],
    notices: []
  }
} as unknown as View

it('starts with the login form hidden and differentiates account creation', () => {
  expect(portal).toContain('hidden id="login"')
  expect(portal).toContain('Restoring your session')
  expect(portal).toContain('Confirm password')
  expect(session).toContain('Create your AYPC account')
  expect(session).toContain("event === 'INITIAL_SESSION'")
})

it('opens the raw source modal before awaiting the submission', () => {
  const inspect = main.slice(main.indexOf("case 'inspect':"))
  expect(inspect.indexOf('dialog.showModal()')).toBeGreaterThan(0)
  expect(inspect.indexOf('dialog.showModal()')).toBeLessThan(inspect.indexOf('await api'))
  expect(inspect).toContain('!dialog.open')
})

it('recognizes language hints and keeps one model through manual changes', () => {
  expect(detectLanguage('#include <stdio.h>')).toBe('c')
  expect(detectLanguage('std::cout << 1;')).toBe('cpp')
  expect(detectLanguage('public class Main {}')).toBe('java')
  expect(detectLanguage('num = int(input())')).toBe('python')
  expect(detectLanguage('','Main.java')).toBe('java')
  expect(detectLanguage('x = 12')).toBeUndefined()
  const change = editor.slice(editor.indexOf('function changeLanguage'),editor.indexOf('function detect'))
  expect(change).toContain('setModelLanguage')
  expect(change).not.toMatch(/dispose|setValue|createModel/)
  expect(editor).toContain('!manual && detected')
})

it('renders both divisions together with compact headers', () => {
  const markup = board(w).value
  expect(markup).toContain('Advanced')
  expect(markup).toContain('Novice')
  expect(markup).not.toContain('Long')
  expect(markup.match(/<th /g)).toHaveLength(8)
  expect(markup.match(/<td[ >]/g)).toHaveLength(16)
  expect(board({e:{...w.e,config:{...w.e.config,hide_board:true}}}).value).not.toContain('One')
})

it('uses escaped, clickable titles and omits the identifier input', () => {
  const markup = history(w).value
  expect(markup).toContain('data-go="Solve/p"')
  expect(markup).toContain('Long &lt;test&gt; title')
  expect(problemForm(w).value).not.toContain('name="code"')
  const rows = problems(w.e).value
  expect(rows.match(/<th /g)).toHaveLength(rows.match(/<td[ >]/g)!.length)
})

it('renders all three counts and excludes infrastructure failures and cancelled jobs', () => {
  expect(counters([]).value.match(/>0<\/b>/g)).toHaveLength(3)
  const stats = ['Accepted','Running','Compiling','Pending','Wrong Answer','Cancelled','Internal Judging Error']
  const markup = counters(stats.map(verdict=>({verdict,n:1}))).value
  expect(markup).toContain('data-count="Accepted">1')
  expect(markup).toContain('data-count="Queued">3')
  expect(markup).toContain('data-count="Incorrect">1')
})

it('links quoted replies to the exact original', () => {
  const markup = messages(w.e).value
  expect(markup).toContain('id="msg-q"')
  expect(markup).toContain('data-action="jump" data-id="q"')
  expect(markup).toContain('Follow-up')
})
