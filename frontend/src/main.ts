import { monitor, type Monitor } from './services/integrity'
import { bindIntegrity } from './pages/integrity'
import type { EventData, Profile, View, Submission, Problem } from './types'
import type { mount } from './components/editor'
import { html, el, put, empty, option } from './components/ui'
import { icons } from './components/icons'
import { api, demo } from './services/api'
import { signIn, signOut } from './services/session'
import { duration, parseCases } from './services/utils'
import { languageOptions, problemData, settingsData, testRow } from './pages/admin'
import { actions } from './pages/contest'
import { render, shell } from './pages/workspace'

const picker = el<HTMLSelectElement>('#competitions')
const dialog = el<HTMLDialogElement>('#detail')
const sidebar = el('#workspace-sidebar')
const menu = el('.top .mobile')
const shade = el('.shade')
const title = "Alabama Young Programmer's Competition"
let token = '', root = '', serial = 0, clockStart = 0, toastTimer = 0
let me: Profile
let view: View | undefined
let activity: Monitor
let editor: ReturnType<typeof mount> | undefined
let busy = false, dirty = false, polling = false
let providerStatus = ''
let lastCheck = 0

function notify(value: unknown) {
  clearTimeout(toastTimer)
  el('.toast span').textContent = String(value)
  el('.toast').hidden = false
  toastTimer = window.setTimeout(() => { el('.toast').hidden = true }, 5500)
}

function tick() {
  const e = view?.e
  el('.timer').hidden = !e || e.state === 'draft' || (!e.started && !e.config.start)
  if (!e) return
  const live = e.state === 'live'
  const deadline = live ? e.ends : e.ends ? 0 : e.config.start
  el('#timer-caption').textContent = live ? 'Time left' : e.ends ? 'Ended' : 'Starts in'
  el('#time').textContent = duration(deadline - e.now - (performance.now() - clockStart))
}

async function check(force = false) {
  if (!view || !document.getElementById('connection')) return
  const eventId = view.e.id
  if (force || Date.now() - lastCheck > 60000) {
    lastCheck = Date.now()
    try {
      const versions = await api<Record<string, { name: string }>>(token, '/judging/status')
      if (view?.e.id !== eventId) return
      if (me.worker_mode) {
        me.worker_languages = Object.keys(versions)
        const options = document.getElementById('language-options')
        if (options && view.e.state === 'draft') {
          const selected = Array.from(options.querySelectorAll<HTMLInputElement>('input:checked'), input => input.value)
          put(options, languageOptions(me, selected))
        }
        const names = (keys: string[]) => keys.map(k => me.languages[k]?.name || k).join(', ')
        const missing = view.e.config.languages.filter(k => !versions[k])
        providerStatus = 'Online · ' + names(me.worker_languages)
        if (missing.length) providerStatus += ' · Offline · ' + names(missing)
      } else {
        providerStatus = view.e.config.languages.map(k => versions[k]?.name || k + ' unavailable').join(' · ')
      }
    } catch (error) {
      if (view?.e.id !== eventId) return
      providerStatus = error instanceof Error ? error.message : 'Provider unavailable'
    }
  }
  const field = document.getElementById('connection')
  if (field) field.textContent = providerStatus
}

function draw() {
  if (!view) return
  editor?.dispose()
  editor = undefined
  dirty = false
  render(view)
  const pid = view.page.startsWith('Solve/') ? view.page.split('/')[1] : undefined
  activity?.open(view.e.problems.some(p => p.id === pid) ? pid : undefined)
  const integrity = document.getElementById('integrity')
  if (integrity) {
    const url = root + '/integrity'
    bindIntegrity(integrity, view.e, (path, method, body) => api(token, url + path, method, body))
  }
  tick()
  void check()
  const host = document.getElementById('editor')
  if (host) void import('./components/editor').then(module => {
    if (host.isConnected && view) editor = module.mount(view, notify, activity)
  }).catch(notify)
}

async function refresh(force = false) {
  if (!root || !me) return
  const id = ++serial
  let e: EventData
  try {
    e = await api<EventData>(token, root)
  } catch (error) {
    if (id === serial) throw error
    return
  }
  if (id !== serial) return
  const old = view
  const reset = !old || e.id !== old.e.id || e.role !== old.e.role || e.team?.id !== old.e.team?.id
  clockStart = performance.now()
  el('#error').textContent = ''
  if (reset) {
    view = { e, me, page: 'Overview', division: e.team?.division_id || e.divisions[0].id, history: [], offset: 0 }
  } else {
    view = { ...old, e }
    if (!e.divisions.some(d => d.id === view?.division)) view.division = e.divisions[0].id
  }
  picker.selectedOptions[0].textContent = e.name
  const focused = document.activeElement
  const editing = /^(Solve|Edit|Setup)/.test(view.page) || dirty || !!focused?.closest('form') ||
    (!!focused?.closest('#page') && focused.matches(':focus-visible'))
  const changed = reset || old?.e.state !== e.state || old?.e.needs_agreement !== e.needs_agreement || old?.e.eligible !== e.eligible
  if (changed) {
    editor?.dispose()
    editor = undefined
    activity?.stop()
    const url = root + '/integrity/events'
    activity = monitor(view, events => api(token, url, 'POST', { events }), notify)
  }
  activity?.extend(e.ends)
  if (changed || force || !editing) draw()
  else { shell(view); icons(); tick() }
}

async function choose(id: string) {
  root = '/competitions/' + id
  picker.value = id
  editor?.dispose()
  editor = undefined
  activity?.stop()
  activity = undefined
  view = undefined
  dialog.close()
  providerStatus = ''
  lastCheck = 0
  const nav = el('#workspace-nav')
  nav.replaceChildren()
  delete nav.dataset.role
  for (const selector of ['#role', '#error']) el(selector).textContent = ''
  put('#heading', html`<h1>Competition workspace</h1>`)
  el('#unread').hidden = true
  menu.setAttribute('aria-label', 'Workspace navigation')
  tick()
  put('#page', empty('Loading competition…'))
  await refresh(true)
}

function canLeave() {
  if (busy) return false
  return !dirty || !(view?.page === 'Setup' || view?.page.startsWith('Edit/')) ||
    confirm('Discard unsaved changes?')
}

async function go(page: string) {
  if (!view || !canLeave()) return
  const w = view
  const pid = page.split('/')[1]
  const problem = page.startsWith('Edit/') && pid !== 'new' ? await api<Problem>(token, root + '/problems/' + pid + '/tests') : undefined
  if (!view || w.e.id !== view.e.id) return
  view = { ...view, page, problem, offset: 0, history: [] }
  if (sidebar.classList.contains('open')) setMenu(false)
  draw()
  el('#workspace-content').focus({ preventScroll: true })
  window.scrollTo(0, 0)
}

async function openSession() {
  const [account, events] = await Promise.all([
    api<Profile>(token, '/me'), api<Pick<EventData, 'id' | 'name'>[]>(token, '/competitions')
  ])
  me = account
  el<HTMLFormElement>('#credentials').reset()
  el('#login').hidden = true
  el('#portal').hidden = false
  el<HTMLAnchorElement>('.skip-link').hash = 'workspace-content'
  el('#email').textContent = me.email
  el('[data-action=create]').hidden = !me.admin
  el('.demo').hidden = !me.demo
  el('.demo').textContent = 'Local demo' + (me.mock ? ' · Mock judge · No code is executed' : '')
  put(picker, html`${events.map(e => option(e.id, e.name))}`)
  if (events.length) await choose(events[0].id)
  else put('#page', empty(me.admin ? 'Create your first competition from the sidebar.' : 'No competitions yet. Reload when registration opens.'))
}

type SetupSnapshot = Pick<EventData, 'name' | 'config' | 'problems' | 'divisions' | 'checklist'>
  & Partial<Pick<EventData, 'board' | 'history' | 'pending'>>

function applySetup(page: HTMLElement, path: string, snapshot: SetupSnapshot) {
  if (!view) return
  const e = { ...view.e, ...snapshot }
  view = { ...view, e, division: e.divisions.some(d => d.id === view?.division) ? view.division : e.divisions[0].id }
  picker.selectedOptions[0].textContent = e.name
  // Keep edits in other independent settings and division forms.
  const unsaved = Array.from(page.querySelectorAll<HTMLFormElement>('form[data-dirty]')).filter(form => {
    const formPath = form.dataset.form === 'settings' ? '' : '/divisions' + (form.dataset.id ? '/' + form.dataset.id : '')
    return formPath !== path
  })
  const expanded = Array.from(page.querySelectorAll('details'), d => d.open)
  draw()
  page.querySelectorAll('details').forEach((d, i) => { d.open = !!expanded[i] })
  const saved = document.getElementById('save-state')
  if (saved) saved.textContent = 'Saved'
  for (const form of unsaved) {
    const match = Array.from(page.querySelectorAll('form')).find(node =>
      node.dataset.form === form.dataset.form && node.dataset.id === form.dataset.id)
    if (match) {
      match.replaceWith(form)
      dirty = true
      el('#setup-status').hidden = false
      if (form.dataset.form === 'settings') el('#save-state').textContent = 'Unsaved changes'
    }
  }
}

async function run(path: string, body?: unknown, method = 'POST', destination?: string) {
  if (busy) return
  busy = true
  ++serial
  const page = el('#page')
  page.inert = true
  page.setAttribute('aria-busy', 'true')
  picker.disabled = true
  const status = document.getElementById('save-state')
  if (status && !path) status.textContent = 'Saving…'
  else notify(path === '/submissions' ? 'Submitting…' : 'Saving…')
  const origin = root
  try {
    const result = await api<SetupSnapshot | { setup?: SetupSnapshot } | null>(token, root + path, method, body)
    if (origin !== root) return
    dialog.close()
    if (view && destination) view = { ...view, page: destination, problem: undefined, offset: 0 }
    const snapshot = result && 'checklist' in result ? result : result?.setup
    if (view && snapshot) {
      applySetup(page, path, snapshot)
    } else {
      await refresh(true)
    }
    page.inert = false
    if (snapshot && !path) page.querySelector<HTMLButtonElement>('.save-row button')?.focus({ preventScroll: true })
    if (destination && origin === root) {
      el('#workspace-content').focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
    notify(path === '/submissions' ? 'Submission queued' : 'Saved')
  } catch (error) {
    if (status && !path) status.textContent = 'Save failed. Check the message and retry.'
    throw error
  } finally {
    page.inert = false
    page.removeAttribute('aria-busy')
    picker.disabled = false
    busy = false
  }
}

async function submitForm(form: HTMLFormElement, copy: boolean) {
  if (!view) return
  const data = new FormData(form)
  const fields = Object.fromEntries(data)
  const id = form.dataset.id
  switch (form.dataset.form) {
    case 'settings': return run('', settingsData(data, view.e.config), 'PUT')
    case 'division': return run('/divisions' + (id ? '/' + id : ''), { ...fields, restricted: data.has('restricted') }, id ? 'PUT' : 'POST')
    case 'problem': {
      const problem = problemData(data)
      if (copy) {
        const code = prompt('New identifier for the duplicate')
        if (!code) return
        Object.assign(problem, { code })
      }
      const pid = !copy && view.problem?.id
      return run('/problems' + (pid ? '/' + pid : ''), problem, pid ? 'PUT' : 'POST', 'Problems')
    }
    case 'team': return run('/teams', fields)
    case 'join': return run('/teams/join', fields)
    case 'notice': if (confirm('Send to everyone?')) return run('/announcements', fields); break
    case 'question': return run('/clarifications', { ...fields, problem_id: fields.problem_id || null })
    case 'answer':
      if (data.has('shared') && !confirm('Publish to eligible teams?')) return
      return run('/clarifications/' + id, { answer: fields.answer, shared: data.has('shared'), resolved: data.has('resolved') }, 'PUT')
  }
}

function setMenu(open: boolean) {
  sidebar.classList.toggle('open', open)
  shade.hidden = !open
  menu.setAttribute('aria-expanded', String(open))
}

async function click(action: string, id: string) {
  switch (action) {
    case 'menu': {
      const open = !sidebar.classList.contains('open')
      setMenu(open)
      if (open) picker.focus()
      else menu.focus()
      return
    }
    case 'exit':
      editor?.dispose()
      editor = undefined
      activity?.stop()
      return signOut()
    case 'agree': return run('/integrity/agreement', undefined, 'POST', 'Overview')
    case 'fullscreen':
      if (!document.fullscreenEnabled) return notify('This browser does not support fullscreen.')
      return document.documentElement.requestFullscreen()
    case 'dismiss': el('.toast').hidden = true; return
    case 'close': dialog.close(); return
    case 'check': return check(true)
    case 'create': {
      if (!canLeave()) return
      const name = prompt('Competition name', title)
      if (!name) return
      const added = await api<{ id: string }>(token, '/competitions', 'POST', { name })
      picker.add(new Option(name, added.id), 0)
      await choose(added.id)
      return go('Setup')
    }
  }
  if (!view) return
  const { e } = view
  switch (action) {
    case 'transition': {
      if (dirty && view.page === 'Setup') return notify('Save your changes before launching.')
      if (id === 'start') {
        const eligible = e.teams.filter(t => t.approved && t.size >= e.config.minimum).length
        if (confirm('Start ' + e.name + ' now for ' + e.config.duration + ' minutes? Registration will close and setup will lock. ' +
          (eligible ? eligible + ' eligible teams.' : 'No eligible teams yet. Teams cannot join after launch.'))) {
          return run('/actions', { action: id }, 'POST', 'Overview')
        }
        return
      }
      const minutes = id === 'extend' ? Number(prompt('Additional minutes', '15')) : undefined
      if (id === 'extend' && !minutes) return
      if (confirm(actions[id] + (minutes ? ' by ' + minutes + ' minutes' : '') + ' for this competition?')) return run('/actions', { action: id, minutes })
      break
    }
    case 'submit':
      if (!editor) return notify('Editor loading')
      return run('/submissions', editor.submission(), 'POST', 'Submissions')
    case 'remove-division': if (confirm('Delete division?')) return run('/divisions/' + id, undefined, 'DELETE'); break
    case 'approve':
      if (confirm('Change team approval?')) return run('/teams/' + id + '?approved=' + !e.teams.find(t => t.id === id)?.approved, undefined, 'PUT')
      break
    case 'judge': case 'disabled':
      if (confirm('Update account access?')) return run('/users/' + action, { user_id: id, enabled: !e.users.find(u => u.id === id)?.[action] }, 'PUT')
      break
    case 'up': case 'down': {
      const ids = e.problems.map(p => p.id)
      ids.splice(Number(id) + (action === 'up' ? -1 : 1), 0, ...ids.splice(Number(id), 1))
      return run('/order', ids)
    }
    case 'delete':
      if (confirm('Delete problem and tests?')) return run('/problems/' + id, undefined, 'DELETE', 'Problems')
      break
    case 'validate': return run('/problems/' + id + '/tests/validate', undefined, 'POST', 'Submissions')
    case 'add-case': el('#' + id).insertAdjacentHTML('beforeend', testRow().value); break
    case 'previous': case 'next': {
      const offset = view.offset + (action === 'next' ? 30 : -30)
      const list = await api<Submission[]>(token, root + '/submissions?offset=' + offset)
      if (view?.e.id === e.id) { view.offset = offset; view.history = list; draw() }
      break
    }
    case 'inspect': {
      const detail = await api<{ source: string; verdict: string; java_review?: boolean; results?: unknown[] }>(token, root + '/submissions/' + id)
      if (view?.e.id !== e.id) return
      put(dialog, html`<header><h2 id="detail-title">${detail.verdict}</h2><button data-action="close" aria-label="Close">×</button></header>
        <pre>${detail.source}</pre>${detail.results?.map(r => html`<pre>${JSON.stringify(r, null, 2)}</pre>`)}
        ${detail.java_review && html`<p>Approve only trusted, fully reviewed Java 17 console programs. Reject unsafe or unclear code. Approval sends this submission to the organizer’s Mac.</p>
          <div class="actions"><button class="primary" data-action="approve-java" data-id="${id}">Approve for judging</button>
          <button class="danger" data-action="reject-java" data-id="${id}">Reject</button></div>`}
        ${!detail.java_review && e.role !== 'competitor' && !['Pending', 'Rejected'].includes(detail.verdict) && html`<div class="actions"><button data-action="rejudge" data-id="${id}">Rejudge</button>
          <button data-action="report" data-id="${id}">Report test case</button></div>`}`)
      dialog.showModal()
      break
    }
    case 'approve-java': case 'reject-java': {
      const approve = action === 'approve-java'
      if (confirm(approve ? 'I reviewed this source and trust it to run on the organizer’s Mac.' : 'Reject this submission without running it?')) {
        return run('/submissions/' + id + '/java-review', { decision: approve ? 'approve' : 'reject' })
      }
      break
    }
    case 'rejudge': if (confirm('Replace the verdict and recalculate scores?')) return run('/submissions/' + id + '/rejudge'); break
    case 'report': {
      const message = prompt('Describe the case issue')
      if (message) return run('/clarifications', { message: 'Staff report ' + id + ' · ' + message })
      break
    }
    case 'export': {
      const a = document.createElement('a')
      a.href = URL.createObjectURL(await api<Blob>(token, root + '/leaderboard/export'))
      a.download = 'AYPC-results.csv'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 1000)
    }
  }
}

async function change(target: HTMLInputElement | HTMLSelectElement) {
  if (target === picker) {
    if (canLeave()) return choose(target.value)
    if (view) picker.value = view.e.id
    return
  }
  if (target.name === 'scheduled' && target instanceof HTMLInputElement) {
    el('#schedule').hidden = !target.checked
    el('#manual-help').hidden = target.checked
  }
  if (!view) return
  if (target.id === 'division') { view.division = target.value; draw() }
  if (target.id === 'import' && target instanceof HTMLInputElement) {
    const file = target.files?.[0]
    if (file && confirm('Replace private tests?')) put('#tests', html`${parseCases(await file.text()).map(testRow)}`)
  }
  const uid = target.dataset.member
  if (uid) {
    const team = view.e.users.find(u => u.id === uid)?.team_id
    if (!confirm('Update roster?')) { target.value = team || ''; return }
    await run('/teams/' + (target.value || team) + '/members', { user_id: uid, enabled: !!target.value }, 'PUT')
  }
}

document.addEventListener('click', ev => {
  const button = (ev.target as Element).closest('button')
  if (!button) return
  const { action, id, go: page } = button.dataset
  if (page) void go(page).catch(notify)
  else if (action === 'remove-case') {
    if (confirm('Remove case?')) button.closest('.case')?.remove()
  } else if (action) void click(action, id || '').catch(notify)
})
el('#page').addEventListener('input', ev => {
  const form = (ev.target as Element).closest('form')
  if (!form || form.closest('#integrity')) return
  dirty = true
  if (view?.page === 'Setup') {
    form.dataset.dirty = 'true'
    el('#setup-status').hidden = false
    if (form.dataset.form === 'settings') el('#save-state').textContent = 'Unsaved changes'
  }
})
el('#page').addEventListener('submit', ev => {
  ev.preventDefault()
  void submitForm(ev.target as HTMLFormElement, (ev.submitter as HTMLButtonElement)?.value === 'copy').catch(notify)
})
document.addEventListener('change', ev => {
  if (ev.target instanceof HTMLInputElement || ev.target instanceof HTMLSelectElement) void change(ev.target).catch(notify)
})
document.addEventListener('keydown', ev => {
  if (ev.key === 'Escape' && sidebar.classList.contains('open') && menu.getClientRects().length && !dialog.open) {
    setMenu(false)
    menu.focus()
  }
})
document.addEventListener('focusin', ev => {
  if (sidebar.classList.contains('open') && ev.target instanceof Node &&
      !sidebar.contains(ev.target) && ev.target !== shade) setMenu(false)
})
matchMedia('(max-width: 960px)').addEventListener('change', () => setMenu(false))
document.addEventListener('themechange', () => editor?.theme())
let openingSession = false
signIn(next => {
  token = next
  if (me || openingSession) return
  openingSession = true
  el('#login-status').textContent = 'Loading your AYPC account…'
  void openSession().catch(error => {
    const detail = error instanceof Error ? error.message : String(error)
    el('#login-status').textContent = detail + ' Try signing in again.'
    notify(detail)
  }).finally(() => { openingSession = false })
})
icons()
setInterval(() => { if (view && !document.hidden) tick() }, 1000)
setInterval(() => {
  if (!root || document.hidden || busy || polling || openingSession) return
  if (view?.page === 'Integrity' || view?.page.startsWith('Edit/') || (view?.page === 'Setup' && view.e.state === 'draft')) return
  polling = true
  void refresh().catch(err => { el('#error').textContent = String(err) }).finally(() => { polling = false })
}, 1000 * (demo ? 4 : 12))
setInterval(() => { if (me?.demo && !me.worker_mode) void api(token, '/judging/reconcile', 'POST').catch(notify) }, 2000)
