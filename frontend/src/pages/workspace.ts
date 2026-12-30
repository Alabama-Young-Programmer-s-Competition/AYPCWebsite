import type { View } from '../types'
import { html, el, put, icon, badge, empty } from '../components/ui'
import { overview, history, problems, teams, messages, board } from './contest'
import { people, setup, problemForm } from './admin'
import { solve, renderMarkdown } from './solve'
import { icons } from '../components/icons'

const navigation: Record<string, string> = {
  Overview: 'gauge', Problems: 'braces', Submissions: 'clipboard-list', Leaderboard: 'trophy', Messages: 'messages-square',
  Team: 'users', Rules: 'book-open', Setup: 'settings', People: 'users'
}

export function shell({ page, e, me }: View) {
  const section = page.split('/')[0]
  const selected = ['Solve', 'Edit'].includes(section) ? 'Problems' : section
  const staff = e.role !== 'competitor'
  el('#section').textContent = section
  el('#role').textContent = e.role
  el('#nav-label').textContent = staff ? 'Management' : 'Workspace'
  el('#portal').style.setProperty('--accent', e.config.accent)
  const latest = Math.max(e.notices[0]?.sent || 0, e.questions[0]?.updated || 0)
  const key = 'seen:' + me.id + ':' + e.id
  if (page === 'Messages') localStorage.setItem(key, String(latest))
  const unread = latest > Number(localStorage.getItem(key) || 0)
  el('#unread').hidden = !unread
  const nav = el('#workspace-nav')
  if (nav.dataset.role !== e.role) {
    const visible = Object.keys(navigation).filter(name => {
      if (name === 'Team') return !staff
      if (['Setup', 'People'].includes(name)) return e.role === 'admin'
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
  el('.dot', nav).hidden = !unread
  const heading = section === 'Overview' ? e.name : section === 'Solve' ? 'Problem workspace' : section === 'Edit' ? 'Problem editor' : section
  put('#heading', html`${e.config.logo && html`<img alt="" width="46" referrerpolicy="no-referrer" src="${e.config.logo}">`}<h1>${heading}</h1>${badge(e.state)}`)
}

export function content(w: View) {
  const { e, page } = w
  const admin = e.role === 'admin'
  switch (page.split('/')[0]) {
    case 'Problems': return problems(e)
    case 'Solve': return solve(w)
    case 'Edit': return admin && e.state === 'draft' ? problemForm(w) : empty('Editing is locked')
    case 'Leaderboard': return board(w)
    case 'Submissions': return history(w)
    case 'Messages': return messages(e)
    case 'Team': return teams(e)
    case 'Rules': return html`<article class="panel pad whitespace-pre-wrap">${e.config.rules || 'No rules posted.'}</article>`
    case 'People': return admin ? people(e) : empty('Administrator only')
    case 'Setup': return admin ? setup(w) : empty('Administrator only')
    default: return overview(w)
  }
}

export function render(w: View) {
  shell(w)
  put('#page', content(w))
  if (w.page.startsWith('Solve/') && document.getElementById('markdown')) {
    const p = w.e.problems.find(x => x.id === w.page.split('/')[1])
    if (p) renderMarkdown(p.description)
  }
  icons()
}
