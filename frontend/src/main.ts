import { renderMarkdown } from './pages/solve'
import { listings, type Listing } from './pages/discover'
import { spectator } from './pages/contest'
import { monitor, type Monitor } from './services/integrity'
import { bindIntegrity } from './pages/integrity'
import type { EventData, Profile, View, Submission, Problem } from './types'
import type { mount } from './components/editor'
import { html, el, put, empty, option, skeleton } from './components/ui'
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

let perspective = '', browsing = false, navigation = 0, inspection = 0
const projection = location.hash.match(/^#spectator\/([\w-]+)$/)?.[1]
let listed: Listing[] = []
const diagrams = new Map<string,string>()

async function discover() {
  if (!canLeave()) return
  browsing = true
  ++serial
  ++navigation
  editor?.dispose()
  editor = undefined
  activity?.stop()
  activity = undefined
  setMenu(false)
  put('#heading',html`<h1>Find competitions</h1>`)
  put('#page',skeleton('Finding competitions',6))
  el('#events-status').replaceChildren()
  try {
    listed = await api<Listing[]>(token,'/discover')
    if (browsing) put('#page',listings(listed))
  } catch (err) { if (browsing) put('#page',empty(String(err))) }
}

async function projector() {
  if (polling) return
  polling = true
  try {
    const data = await api<EventData>(token,'/competitions/'+projection+'/spectator')
    data.role = 'competitor'
    clockStart = performance.now()
    put('#page',spectator(data))
    el('#error').textContent = ''
    view = {e:data,me,page:'Spectator',division:'',history:[],offset:0}
    tick()
  } catch (err) { el('#error').textContent = String(err) }
  finally { polling = false }
}

function alerts(e: EventData) {
  const ended = ['finished','published','archived'].includes(e.state)
  put('#events-status',html`
    ${e.preview && html`<div class="event-alert">Read-only preview · ${e.team?.name} <button data-action="return">Return to administration</button></div>`}
    ${ended && html`<p class="event-alert">Competition ended. Submissions are closed.</p>`}
    ${e.frozen && !e.config.hide_board && e.role === 'competitor' && html`<p class="event-alert">Placements and other teams’ scores are frozen. Your score continues to update.</p>`}`)
}

async function diagram(host: HTMLElement, pid: string) {
  const url = root + '/problems/' + pid + '/assets/png'
  try {
    const content = diagrams.get(url) || (await api<{content:string}>(token,url)).content
    if (diagrams.size >= 4) diagrams.clear()
    diagrams.set(url,content)
    put(host,html`<img alt="Problem diagram" src="data:image/png;base64,${content}">`)
  } catch (err) { host.textContent = String(err) }
}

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
  const previousCounts = document.querySelector('.counters')
  render(view)
  const nextCounts = document.querySelector('.counters')
  if (previousCounts && nextCounts) {
    previousCounts.querySelectorAll('b').forEach((n,i) => { n.textContent = nextCounts.querySelectorAll('b')[i].textContent })
    nextCounts.replaceWith(previousCounts)
  }
  alerts(view.e)
  const pid = view.page.startsWith('Solve/') ? view.page.split('/')[1] : undefined
  const image = document.getElementById('diagram')
  if (image && pid) void diagram(image,pid)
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
    e = await api<EventData>(token, root + (perspective || (view?.page === 'People' ? '' : '?compact=true')))
  } catch (error) {
    if (id === serial) throw error
    return
  }
  if (id !== serial) return
  const old = view
  const opensNow = old && old.e.now < e.config.opens && e.config.opens <= e.now
  if (!opensNow && !force && old && old.e.id === e.id && JSON.stringify({...old.e,now:0}) === JSON.stringify({...e,now:0})) {
    el('#error').textContent = ''
    return
  }
  if (old?.e.frozen && !e.frozen && e.state === 'live' && !e.config.hide_board) notify('Standings are live again.')
  alerts(e)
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
  const editing = /^(Solve|Edit|Setup|Integrity)/.test(view.page) || dirty || !!focused?.closest('form') ||
    (!!focused?.closest('#page') && focused.matches(':focus-visible'))
  const changed = reset || JSON.stringify(old?.e.config) !== JSON.stringify(e.config) || old?.e.state !== e.state || old?.e.needs_agreement !== e.needs_agreement || old?.e.eligible !== e.eligible
  if (changed) {
    editor?.dispose()
    editor = undefined
    activity?.stop()
    const url = root + '/integrity/events'
    activity = monitor(view, events => api(token, url, 'POST', { events }), notify)
  }
  activity?.extend(e.ends)
  if (changed || force || opensNow || !editing) draw()
  else { shell(view); icons(); tick() }
}

async function choose(id: string, preview = '') {
  browsing = false
  perspective = preview
  ++navigation
  ++inspection
  el('#events-status').replaceChildren()
  root = '/competitions/' + id
  picker.value = id
  sessionStorage.setItem('aypc:last:'+me.id,id)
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
  put('#page', skeleton('Loading competition',7))
  try { await refresh(true) }
  catch (error) {
    put('#page',html`<p>${String(error)}</p><button data-action="retry">Retry</button>`)
    throw error
  }
}

function canLeave() {
  if (busy) { notify('Saving changes…'); return false }
  return !dirty || !(view?.page === 'Setup' || view?.page.startsWith('Edit/')) ||
    confirm('Discard unsaved changes?')
}

async function go(page: string) {
  if (!view || !canLeave()) return
  if (browsing) { await choose(view.e.id); if (!view) return }
  const ticket = ++navigation
  const w = view
  const pid = page.split('/')[1]
  if (page === 'People' && w.e.role === 'admin') {
    put('#page',skeleton('Loading team accounts',6))
    try {
      const data = await api<EventData>(token, root)
      if (ticket !== navigation || !view) return
      view.e = data
      clockStart = performance.now()
    } catch (error) { if (ticket === navigation) draw(); throw error }
  }
  let problem: Problem | undefined
  if (page.startsWith('Edit/') && pid !== 'new') {
    put('#page',skeleton('Opening problem',7))
    try { problem = await api<Problem>(token,root+'/problems/'+pid+'/tests') }
    catch (err) { if (ticket === navigation) draw(); throw err }
  }
  if (ticket !== navigation) return
  if (!view || w.e.id !== view.e.id) return
  view = { ...view, page, problem, offset: 0, history: [] }
  if (sidebar.classList.contains('open')) setMenu(false)
  draw()
  el('#workspace-content').focus({ preventScroll: true })
  window.scrollTo(0, 0)
}

async function openSession() {
  if (projection) {
    el('#restoring').hidden = el('#login').hidden = sidebar.hidden = menu.hidden = true
    el('#portal').hidden = false
    put('#page',skeleton('Loading standings',8))
    await projector()
    return
  }
  const [account, events] = await Promise.all([
    api<Profile>(token, '/me'), api<Pick<EventData, 'id' | 'name'>[]>(token, '/competitions')
  ])
  me = account
  el('#restoring').hidden = true
  el<HTMLFormElement>('#credentials').reset()
  el('#login').hidden = true
  el('#portal').hidden = false
  el<HTMLAnchorElement>('.skip-link').hash = 'workspace-content'
  el('#email').textContent = me.email
  el('[data-action=create]').hidden = !me.admin
  el('.demo').hidden = !me.demo
  el('.demo').textContent = 'Local demo' + (me.mock ? ' · Mock judge · No code is executed' : '')
  put(picker, html`${events.map(e => option(e.id, e.name))}`)
  const last = sessionStorage.getItem('aypc:last:'+me.id)
  if (events.length) await choose(events.find(event=>event.id===last)?.id || events[0].id)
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
  if (busy) return notify('A change is still saving.')
  if (view?.e.preview) return
  busy = true
  ++serial
  const page = el('#page')
  const activeForm = document.activeElement?.closest('form')
  const locked = activeForm || (view?.page.startsWith('Edit/') || path === '/submissions' ? page : undefined)
  if (locked) locked.inert = true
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
    if (locked) locked.inert = false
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
    if (locked) locked.inert = false
    page.removeAttribute('aria-busy')
    picker.disabled = false
    busy = false
  }
}

async function submitForm(form: HTMLFormElement, copy: boolean) {
  if (!view || view.e.preview) return
  const data = new FormData(form)
  const fields = Object.fromEntries(data)
  const id = form.dataset.id
  switch (form.dataset.form) {
    case 'reply': return run('/clarifications/'+id+'/replies',fields)
    case 'settings': {
      if (view.e.state !== 'draft' && !confirm('Apply settings now? Changes can affect scores, eligibility and monitoring.')) return
      const settings = settingsData(data, view.e.config)
      if (view.e.state === 'live') {
        for (const key of ['opens','closes','start','practice','duration'] as const) settings.config[key] = view.e.config[key]
      }
      return run('', settings, 'PUT')
    }
    case 'division': return run('/divisions' + (id ? '/' + id : ''), { ...fields, restricted: data.has('restricted') }, id ? 'PUT' : 'POST')
    case 'problem': {
      const original = view
      const problem = await problemData(data)
      if (!form.isConnected || original !== view) return
      diagrams.clear()
      if (copy) Object.assign(problem,{title: String(data.get('title'))+' (copy)',published:false})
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
    case 'retry': return choose(picker.value, perspective)
    case 'discover': return discover()
    case 'enter': {
      const item = listed.find(x=>x.id===id)
      if (!item) return
      if (!Array.from(picker.options).some(o=>o.value===id)) picker.add(new Option(item.name,id))
      await choose(id)
      if (!me.admin && (item.available || item.team_id)) await go('Team')
      return
    }
    case 'return':
      if (projection) { location.assign(location.pathname+'?portal=1'); return }
      if (view) return choose(view.e.id)
      return
    case 'preview': if (view) return choose(view.e.id,'/preview/'+el<HTMLSelectElement>('#perspective').value)
      return
    case 'spectate': if (view) window.open('#spectator/'+view.e.id,'_blank','noopener')
      return
    case 'preview-text':
      put(dialog,html`<header><h2 id="detail-title">Statement preview</h2><button data-action="close">Close</button></header><article class="statement"></article>`)
      dialog.showModal()
      renderMarkdown(el<HTMLTextAreaElement>('[name=description]').value,el('article',dialog))
      return
    case 'pdf': {
      notify('Preparing PDF…')
      const file = await api<{content:string}>(token, root+'/problems/'+id+'/assets/pdf')
      const link = document.createElement('a')
      link.href = 'data:application/pdf;base64,'+file.content
      link.download = 'statement.pdf'
      link.click()
      return
    }
    case 'jump': {
      if (view?.page !== 'Messages') await go('Messages')
      const target = document.getElementById('msg-'+id)
      target?.scrollIntoView({block:'center'})
      target?.classList.add('highlight')
      setTimeout(()=>target?.classList.remove('highlight'),1800)
      return
    }
    case 'delete-event':
      if (view && !busy && prompt('Permanently delete all teams, problems, submissions, scores, messages and audit history for this event? Type the competition name to confirm: '+view.e.name)===view.e.name) {
        busy = true
        notify('Deleting competition…')
        try {
          await api(token,root+'?confirm='+encodeURIComponent(view.e.id),'DELETE')
          root = ''
          view = undefined
          el('#workspace-nav').replaceChildren()
          delete el('#workspace-nav').dataset.role
          await openSession()
          notify('Competition deleted')
        } finally { busy = false }
      }
      return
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
    case 'close': ++inspection; dialog.close(); return
    case 'check': return check(true)
    case 'create': {
      if (!canLeave()) return
      const name = prompt('Competition name', title)
      if (!name) return
      notify('Creating competition…')
      busy = true
      let added: {id:string}
      try { added = await api<{ id: string }>(token, '/competitions', 'POST', { name }) }
      finally { busy = false }
      el('.toast').hidden = true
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
      if (busy) return
      const previous = e.problems
      e.problems = ids.map(pid=>previous.find(p=>p.id===pid)!)
      draw()
      try { await run('/order', ids) }
      catch (err) { e.problems = previous; draw(); throw err }
      return
    }
    case 'delete':
      if (confirm('Delete problem and tests?')) return run('/problems/' + id, undefined, 'DELETE', 'Problems')
      break
    case 'validate': return run('/problems/' + id + '/tests/validate', undefined, 'POST', 'Submissions')
    case 'add-case': el('#' + id).insertAdjacentHTML('beforeend', testRow().value); break
    case 'previous': case 'next': {
      const offset = view.offset + (action === 'next' ? 30 : -30)
      notify('Loading submissions…')
      const list = await api<Submission[]>(token, root + '/submissions?offset=' + offset)
      if (view?.e.id === e.id && view.page === 'Submissions') { el('.toast').hidden = true; view.offset = offset; view.history = list; draw() }
      break
    }
    case 'inspect': {
      const ticket = ++inspection
      put(dialog,html`<header><h2 id="detail-title">Submission</h2><button data-action="close">Close</button></header><div id="source-load">${skeleton('Loading source',6)}</div>`)
      dialog.showModal()
      const detail = await api<{ source: string; verdict: string; java_review?: boolean; results?: unknown[] }>(token, root + '/submissions/' + id).catch(err=>{
        if (ticket===inspection && dialog.open) put(el('#source-load',dialog),empty(String(err)))
      })
      if (!detail || !dialog.open || ticket !== inspection || view?.e.id !== e.id) return
      put(dialog, html`<header><h2 id="detail-title">${detail.verdict}</h2><button data-action="close" aria-label="Close">×</button></header>
        <pre>${detail.source}</pre>${detail.results?.map(r => html`<pre>${JSON.stringify(r, null, 2)}</pre>`)}
        ${detail.java_review && html`<p>Approve only trusted, fully reviewed Java 17 console programs. Reject unsafe or unclear code. Approval sends this submission to the organizer’s Mac.</p>
          <div class="actions"><button class="primary" data-action="approve-java" data-id="${id}">Approve for judging</button>
          <button class="danger" data-action="reject-java" data-id="${id}">Reject</button></div>`}
        ${!detail.java_review && !['finished','published','archived'].includes(e.state) && e.role !== 'competitor' && !['Pending', 'Rejected'].includes(detail.verdict) && html`<div class="actions"><button data-action="rejudge" data-id="${id}">Rejudge</button>
          <button data-action="report" data-id="${id}">Report test case</button></div>`}`)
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
    case 'domjudge-package':
    case 'export': {
      const path = action === 'export' ? '/leaderboard/export' : '/problems/' + id + '/domjudge.zip'
      notify('Preparing download…')
      const a = document.createElement('a')
      a.href = URL.createObjectURL(await api<Blob>(token, root + path))
      a.download = action === 'export' ? 'AYPC-results.csv' : 'domjudge-problem.zip'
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
    if (busy) { target.value = team || ''; return }
    try {
      await run('/teams/' + (target.value || team) + '/members', { user_id: uid, enabled: !!target.value }, 'PUT')
    } catch (error) {
      target.value = team || ''
      throw error
    }
  }
}

document.addEventListener('click', ev => {
  const button = (ev.target as Element).closest('button')
  if (!button) return
  const { action, id, go: page } = button.dataset
  if (button.dataset.jump) {
    void click('jump',button.dataset.jump).catch(notify)
    return
  }
  if (action === 'cancel-reply') {
    button.closest('form')?.reset()
    button.closest('details')?.removeAttribute('open')
    return
  }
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
  if (me || openingSession || (projection && view)) return
  openingSession = true
  el('#login-status').textContent = 'Loading your AYPC account…'
  void openSession().catch(error => {
    const detail = error instanceof Error ? error.message : String(error)
    el('#restoring').textContent = detail + ' Reload to retry.'
    el('#login-status').textContent = detail + ' Try signing in again.'
    notify(detail)
  }).finally(() => { openingSession = false })
})
icons()
let lastDashboardPoll = 0
setInterval(() => { if (view && !document.hidden) tick() }, 1000)
setInterval(() => {
  if (projection && !document.hidden && token && !openingSession) return void projector()
  if (browsing || !root || document.hidden || busy || polling || openingSession) return
  if (view && ['draft','published','archived'].includes(view.e.state) && performance.now()-clockStart < 30000) return
  if ((view?.page === 'Integrity' && view.e.state !== 'live') || view?.page.startsWith('Edit/') || (view?.page === 'Setup' && view.e.state === 'draft')) return
  const pending = view?.e.history.some(s => ['Queued','Running','Compiling'].includes(s.verdict) ||
    (s.verdict === 'Pending' && !(s.language === 'java' && me.reviewed_java)))
  const interval = pending ? 3000 : demo ? 4000 : 12000
  if (performance.now() - lastDashboardPoll < interval) return
  lastDashboardPoll = performance.now()
  polling = true
  void refresh().catch(err => { el('#error').textContent = String(err) }).finally(() => { polling = false })
}, 1000)
setInterval(() => { if (me?.demo && !me.worker_mode) void api(token, '/judging/reconcile', 'POST').catch(notify) }, 2000)
