import { disclosure, integrityPanel } from './integrity'
import type { View } from '../types'
import { html, el, put, icon, badge, empty } from '../components/ui'
import { overview, history, problems, teams, messages, board } from './contest'
import { people, setup, problemForm } from './admin'
import { solve, renderMarkdown } from './solve'
import { icons } from '../components/icons'

const navigation: Record<string, string> = {
  Overview: 'gauge', Problems: 'braces', Submissions: 'clipboard-list', Leaderboard: 'trophy', Messages: 'messages-square',
  Team: 'users', Rules: 'book-open', Setup: 'settings', People: 'users', Integrity: 'clipboard-list'
}

export function shell({ page, e, me, problem }: View) {
  const [section, problemId] = page.split('/')
  const selected = ['Solve', 'Edit'].includes(section) ? 'Problems' : section
  const staff = e.role !== 'competitor'
  el('#role').textContent = e.role
  el('#nav-label').textContent = staff ? 'Management' : 'Workspace'
  el('#portal').style.setProperty('--accent', e.config.accent)
  const latest = Math.max(e.notices[0]?.sent || 0, e.questions[0]?.updated || 0)
  const key = 'seen:' + me.id + ':' + e.id
  if (page === 'Messages') localStorage.setItem(key, String(latest))
  const unread = latest > Number(localStorage.getItem(key) || 0)
  el('#unread').hidden = !unread
  el('.top .mobile').setAttribute('aria-label', unread ? 'Workspace navigation, unread messages' : 'Workspace navigation')
  const nav = el('#workspace-nav')
  if (nav.dataset.role !== e.role) {
    const visible = Object.keys(navigation).filter(name => {
      if (name === 'Team') return !staff
      if (['Setup', 'People', 'Integrity'].includes(name)) return e.role === 'admin'
      return true
    })
    put(nav, html`${visible.map(name => html`<button data-go="${name}">
      ${icon(navigation[name])}${name}${name === 'Messages' && html`<i class="dot" hidden></i>`}</button>`)}`)
    nav.dataset.role = e.role
  }
  for (const button of nav.querySelectorAll('button')) {
    if (button.dataset.go === selected) button.setAttribute('aria-current', 'page')
    else button.removeAttribute('aria-current')
  }
  const messagesButton = el('[data-go=Messages]', nav)
  el('.dot', messagesButton).hidden = !unread
  const newest = e.questions[0]
  const reply = newest?.replies?.at(-1)
  const target = latest === newest?.updated ? (reply?.sent === latest ? reply.id : newest.id) : e.notices[0]?.id
  messagesButton.dataset.jump = unread && target ? target : ''
  if (unread) messagesButton.setAttribute('aria-label', 'Messages, unread updates')
  else messagesButton.removeAttribute('aria-label')
  const overviewPage = section === 'Overview'
  const solvedProblem = section === 'Solve' ? e.problems.find(p => p.id === problemId) : undefined
  const headings: Record<string, string> = {
    Overview: e.name,
    Solve: solvedProblem ? solvedProblem.title : 'Problem workspace',
    Edit: problem ? problem.title : 'New problem',
    Leaderboard: ['published', 'archived'].includes(e.state) ? 'Final results' : 'Standings',
    Submissions: 'Submission history'
  }
  put('#heading', html`${overviewPage && e.config.logo && html`<img alt="" width="36" referrerpolicy="no-referrer" src="${e.config.logo}">`}
    <h1>${headings[section] || section}</h1>${overviewPage && badge(e.state)}`)
}

export function content(w: View) {
  const { e, page } = w
  const admin = e.role === 'admin'
  switch (page.split('/')[0]) {
    case 'Problems': return problems(e, false)
    case 'Solve': return solve(w)
    case 'Edit': return admin && e.state === 'draft' ? problemForm(w) : empty('Editing is locked')
    case 'Leaderboard': return board(w)
    case 'Submissions': return history(w)
    case 'Messages': return messages(e)
    case 'Team': return teams(e)
    case 'Rules': return html`<article class="rules whitespace-pre-wrap">${e.config.rules || 'No rules posted.'}</article>`
    case 'Integrity': return admin ? integrityPanel(e) : empty('Administrator only')
    case 'People': return admin ? people(e) : empty('Administrator only')
    case 'Setup': return admin ? setup(w) : empty('Administrator only')
    default: return overview(w)
  }
}

export function render(w: View) {
  shell(w)
  put('#page', html`${disclosure(w.e)}${!w.e.needs_agreement && content(w)}`)
  el('[data-action=create]').hidden = !w.me.admin || !!w.e.preview
  if (w.e.preview) {
    el('#page').querySelectorAll('form, [data-action=inspect], [data-action=next], [data-action=previous]').forEach(node=>node.remove())
  }
  if (w.page.startsWith('Solve/') && document.getElementById('markdown')) {
    const p = w.e.problems.find(x => x.id === w.page.split('/')[1])
    if (p) renderMarkdown(p.description)
  }
  icons()
}
