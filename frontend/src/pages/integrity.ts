import { el, html, option, panel, put, table } from '../components/ui'
import { switches, tracking } from '../services/integrity'
import type { EventData } from '../types'

const kinds: Record<string, string> = {
  agree: 'Agreement', open: 'Problem opened', leave: 'Tab left', return: 'Tab returned', blur: 'Focus lost',
  focus: 'Focus restored', exit: 'Fullscreen exited', paste: 'Paste', edit: 'Snapshot',
  submit: 'Submitted', run: 'Judging completed', similarity: 'Similarity'
}
const states: Record<string, string> = { open: 'Open', reviewing: 'Under review', dismissed: 'Dismissed', resolved: 'Resolved' }

export function disclosure(e: EventData) {
  const c = e.config.integrity
  if (!c || !e.team || e.role !== 'competitor' || e.state !== 'live') return html``
  const features = Object.entries(switches).filter(([k]) =>
    k !== 'warnings' && k !== 'agreement' && c[k as keyof typeof c]).map(([, label]) => label)
  const notice = html`${tracking(c) && html`<p>AYPC records problem opens, submissions and judging activity on this site.
    Enabled checks include ${features.join(', ').toLowerCase()}. Integrity records are kept for ${c.retention_days} days after the event.</p>`}
    ${c.fullscreen && html`<button data-action="fullscreen">Enter fullscreen</button>`}`
  if (e.needs_agreement) return panel('Competition integrity agreement', html`<div class="pad stack">
    <p>Do not use unauthorized AI tools, get outside help or share solutions.</p>${notice}
    <p>Administrators may review recorded activity. An automated flag alone does not establish misconduct or affect your score.</p>
    <button class="primary" data-action="agree">I agree and will follow the rules</button></div>`)
  return tracking(c) ? html`<details class="integrity-notice"><summary>Competition monitoring is on</summary>${notice}</details>` : html``
}

interface Entry {
  id: string; team_id: string; other_team?: string; problem_id?: string; language?: string
  submission_id?: string; other_submission?: string; kind: string; occurred: number; received: number
  amount?: number; status?: string; reason?: string; has_evidence: boolean
}
interface Timeline { stats: Record<string, number>; items: Entry[]; more: boolean }
interface Detail { evidence?: string; notes: string; status?: string; reason?: string; reviewed?: number }
type Request = <T>(path: string, method?: string, body?: unknown) => Promise<T>

export function integrityPanel(e: EventData) {
  const c = e.config.integrity
  if (!c || (!tracking(c) && !c.agreement)) return html`<p>Integrity monitoring is off for this event.</p>`
  return html`<div id="integrity" class="stack">
    <div id="counts" class="actions" role="status">Loading activity…</div>
    <p>Signals are prompts for review. Browser activity can be incomplete. No automatic penalties apply.</p>
    <form id="filters"><div class="fields">
      <label>Team<input list="team-names" name="team" placeholder="Search team name"></label>
      <datalist id="team-names">${e.teams.map(t => option(t.name, t.name))}</datalist>
      <label>Problem<select name="problem"><option value="">All problems</option>${e.problems.map(p => option(p.id, p.title))}</select></label>
      <label>Activity<select name="kind"><option value="">All activity</option>${Object.entries(kinds).map(([k,v]) => option(k,v))}</select></label>
      <label>Review status<select name="status"><option value="">All statuses</option>${Object.entries(states).map(([k,v]) => option(k,v))}</select></label>
    </div><button>Apply filters / refresh</button></form>
    ${c.similarity && html`<details><summary>Compare submissions</summary>
      ${['finished','published','archived'].includes(e.state) ? html`<form id="scan">
        <p>Select a problem above. Checks the latest live submission per team and language, up to 32 submissions and 4,000 tokens each.</p>
        <label>Provided starter code to exclude (optional)<textarea name="starter" maxlength="16000"></textarea></label>
        <button>Run similarity scan</button></form>` : html`<p>Available after the contest ends.</p>`}</details>`}
    <div id="integrity-message" role="status"></div>
    <div id="evidence" tabindex="-1"></div><div id="timeline"></div>
  </div>`
}

export function bindIntegrity(host: HTMLElement, e: EventData, request: Request) {
  const form = el<HTMLFormElement>('#filters', host)
  const message = el('#integrity-message', host)
  const evidence = el('#evidence', host)
  const teamName = (id: string) => e.teams.find(t => t.id === id)?.name || id
  let offset = 0
  async function perform(task: () => Promise<void>) {
    if (host.inert) return
    message.textContent = 'Loading…'
    host.inert = true
    try {
      await task()
      if (message.textContent === 'Loading…') message.textContent = ''
    } catch (error) { message.textContent = String(error) }
    finally { host.inert = false }
  }
  async function load() {
    const data = new FormData(form)
    const name = String(data.get('team')).trim().toLowerCase()
    const team = e.teams.find(t => t.name.toLowerCase() === name)
    if (name && !team) throw Error('Select a team from the suggestions.')
    const query = new URLSearchParams({ team: team?.id || '', offset: String(offset) })
    for (const k of ['problem', 'status', 'kind']) query.set(k, String(data.get(k)))
    const { stats, items, more } = await request<Timeline>('?' + query)
    evidence.replaceChildren()
    put(el('#counts', host), html`<b>${stats.teams} monitored teams</b> · ${stats.attention} teams requiring review ·
      ${stats.unresolved} unresolved flags · ${stats.reviewed} reviewed flags`)
    const rows = items.map(x => html`<tr>
      <td>${new Date(x.occurred).toLocaleString()}</td>
      <td>${teamName(x.team_id)}${x.other_team && html` / ${teamName(x.other_team)}`}</td>
      <td>${e.problems.find(p => p.id === x.problem_id)?.title || '—'} ${x.language}</td>
      <td>${kinds[x.kind]} ${x.amount != null && html`· ${x.amount} chars`}<p>${x.reason}</p></td>
      <td>${x.status && states[x.status]}</td><td>
        ${(x.has_evidence || x.status || (x.kind === 'submit' && e.config.integrity.manual_review)) &&
          html`<button data-evidence="${x.id}">${x.kind === 'edit' ? 'View code' : 'Review'}</button>`}
        ${x.submission_id && html`<button data-action="inspect" data-id="${x.submission_id}">Source</button>`}
        ${x.other_submission && html`<button data-action="inspect" data-id="${x.other_submission}">Other source</button>`}
      </td></tr>`)
    const timeline = el('#timeline', host)
    put(timeline, html`${table(['Time', 'Team', 'Problem', 'Activity', 'Status', 'Details'], rows, 'No matching activity')}
      <div class="actions"><button data-step="-50" ${!offset && 'disabled'}>Newer</button>
      <button data-step="50" ${!more && 'disabled'}>Older</button></div>`)
    timeline.onclick = ev => {
      const button = (ev.target as Element).closest('button')
      if (button?.dataset.step) {
        offset += Number(button.dataset.step)
        void perform(load)
      }
      const row = items.find(x => x.id === button?.dataset.evidence)
      if (row) void perform(() => inspect(row))
    }
  }
  async function inspect(x: Entry) {
    const d = await request<Detail>('/' + x.id)
    put(evidence, panel(teamName(x.team_id) + ' · ' + kinds[x.kind], html`<div class="pad stack">
      <p>${new Date(x.occurred).toLocaleString()} · Received ${new Date(x.received).toLocaleString()} · ${x.language}</p>
      ${d.reason && html`<p>${d.reason}</p>`}${d.evidence != null && html`<pre>${d.evidence}</pre>`}
      ${(d.status || x.kind === 'submit') && html`<form>
        <label>Status<select name="status">${['reviewing','dismissed','resolved'].map(s => option(s, states[s], s === d.status))}</select></label>
        <label>Administrator notes<textarea name="notes" maxlength="2000" ${!d.reason && 'required'}>${d.notes}</textarea></label>
        <button class="primary">Save review</button></form>`}
      <button id="hide-evidence">Close</button></div>`))
    el('#hide-evidence', evidence).onclick = () => evidence.replaceChildren()
    const review = evidence.querySelector('form')
    if (review) review.onsubmit = ev => {
      ev.preventDefault()
      void perform(async () => {
        await request('/' + x.id, 'PUT', Object.fromEntries(new FormData(review)))
        await load()
        message.textContent = 'Review saved.'
      })
    }
    evidence.scrollIntoView({ block: 'nearest' })
  }
  form.onsubmit = ev => { ev.preventDefault(); offset = 0; void perform(load) }
  const scan = host.querySelector<HTMLFormElement>('#scan')
  if (scan) scan.onsubmit = ev => {
    ev.preventDefault()
    void perform(async () => {
      const pid = new FormData(form).get('problem')
      if (!pid) throw Error('Choose a problem before comparing.')
      const result = await request<{compared: number; matches: number; limited: boolean}>('/scan/' + pid, 'POST', Object.fromEntries(new FormData(scan)))
      form.reset()
      el<HTMLSelectElement>('[name=problem]', form).value = String(pid)
      el<HTMLSelectElement>('[name=kind]', form).value = 'similarity'
      offset = 0
      await load()
      message.textContent = result.compared + ' submissions checked · ' + result.matches + ' matches.' +
        (result.limited ? ' Partial scan. Limit of 32 submissions or 50 stored matches reached.' : '')
    })
  }
  void perform(load)
}
