import type { EventData, View, Settings } from '../types'
import { html, table, badge, icon, empty, panel, check, option } from '../components/ui'
import { clock, duration } from '../services/utils'

export const actions: Record<string, string> = {
  register: 'Open registration', ready: 'Close registration', start: 'Start now', end: 'End early', extend: 'Extend time',
  freeze: 'Freeze leaderboard', unfreeze: 'Unfreeze leaderboard', publish: 'Publish results', archive: 'Archive'
}

export function scheduled(c: Settings) {
  return !!(c.opens || c.closes || c.start || c.practice || c.freeze)
}

export function controlsFor(e: EventData) {
  if (e.role !== 'admin') return html``
  const manual = !scheduled(e.config)
  const steps: Record<string, string[]> = {
    draft: manual ? ['start', 'register'] : ['register'],
    registration: manual ? ['start', 'ready'] : ['ready'],
    ready: ['start'], live: ['extend', 'end'], finished: ['publish'], published: ['archive']
  }
  const available = steps[e.state] || []
  if (['live', 'finished'].includes(e.state)) available.push(e.frozen ? 'unfreeze' : 'freeze')
  return html`<div class="actions">${available.map((a, i) => html`
    <button class="${a === 'end' ? 'danger' : i === 0 ? 'primary' : ''}" data-action="transition" data-id="${a}">${actions[a]}</button>`)}</div>`
}

function controls(e: EventData) {
  const incomplete = e.role === 'admin' && e.state === 'draft' && Object.values(e.checklist).includes(false)
  return panel('Contest controls', html`<div class="pad stack">
    ${incomplete ? html`<button class="primary" data-go="Setup">Finish setup</button>` : controlsFor(e)}
    ${connectivity()}
    <div class="actions">${e.stats.map(s => html`<span>${badge(s.verdict)} ${s.n}</span>`)}</div>
  </div>`)
}

export const connectivity = () => html`<div class="actions"><strong>Judge</strong><span id="connection" role="status">Checking…</span><button type="button" data-action="check">Check</button></div>`

function metric(title: string, value: string | number, suffix?: string) {
  return html`<div><span>${title}</span><strong>${value}</strong> ${suffix}</div>`
}

export function overview(w: View) {
  const { e } = w
  const player = e.role === 'competitor'
  const division = e.divisions.find(d => d.id === e.team?.division_id)?.name
  const rank = e.board.find(r => r.id === e.team?.id)?.rank
  const metrics = player ? [
    metric('Team score', e.mine?.score || 0, 'pts'),
    metric('Solved', e.problems.filter(p => e.attempts?.[p.id]?.solved).length, '/ ' + e.problems.length),
    metric('Division rank', rank ? '#' + rank : '—', division)
  ] : [
    metric('Registered teams', e.teams.length, e.active + ' active'),
    metric('Submissions', e.stats.reduce((n, s) => n + s.n, 0), (e.stats.find(s => s.verdict === 'Accepted')?.n || 0) + ' accepted'),
    metric('Pending jobs', e.pending, e.questions.filter(q => !q.resolved).length + ' open questions')
  ]
  return html`${player && html`<p class="subtitle">${e.team ? [e.team.name, e.team.school, division].filter(Boolean).join(' / ') : e.config.description}</p>`}
    ${player && !e.eligible && teams(e)}
    <div class="metrics">${metrics}</div>
    ${!player && controls(e)}
    <div class="overview"><div>${player && problems(e)}${history(w, true)}</div>
      <div>${notices(e, false)}
      ${panel('Clarifications', e.questions.length ? e.questions.slice(0, 4).map(q => html`
        <div class="item">${badge(q.resolved ? 'Resolved' : 'Pending')}<p>${q.message}</p></div>`) : empty('No questions yet'))}</div>
    </div>`
}

export function problems(e: EventData, embedded = true) {
  const edit = e.role === 'admin' && e.state === 'draft'
  const player = e.role === 'competitor'
  const rows = e.problems.map((p, i) => {
    const a = e.attempts?.[p.id]
    const status = player ? a?.solved ? 'Solved' : a ? 'Attempted' : 'Unsolved' : p.published ? 'Published' : 'Draft'
    return html`<tr><td><button class="link problem-link" data-go="${edit ? 'Edit' : 'Solve'}/${p.id}"><span class="code">${p.code}</span>${p.title}</button></td>
      <td>${badge(p.difficulty)}</td><td class="number">${p.points}</td><td class="${player ? 'number' : ''}">${player ? a?.n || 0 : p.practice ? 'Practice' : 'Main'}</td><td>${badge(status)}</td>
      ${edit && html`<td><button data-action="up" data-id="${i}" aria-label="Move problem ${p.code} up" ${!i && 'disabled'}>${icon('chevron-up')}</button>
        <button data-action="down" data-id="${i}" aria-label="Move problem ${p.code} down" ${i === e.problems.length - 1 && 'disabled'}>${icon('chevron-down')}</button></td>`}</tr>`
  })
  return panel(embedded ? 'Problems' : '', table(['Problem', 'Difficulty', 'Points', player ? 'Tries' : 'Round', 'Status', ...(edit ? ['Order'] : [])], rows, 'No problems available yet', ['Points', 'Tries']),
    edit ? html`<div class="actions"><button data-go="Setup">Review setup</button><button class="primary" data-go="Edit/new">Add problem</button></div>` : undefined)
}

export function history(w: View, compact = false) {
  const staff = w.e.role !== 'competitor'
  const list = compact ? w.e.history.slice(0, 6) : w.offset ? w.history : w.e.history
  const rows = list.map(s => html`<tr><td>${clock(s.submitted)}</td><td><span class="code">${s.code}</span></td>${staff && html`<td>${s.team || 'Reference'}</td>`}
    <td>${s.language}</td><td><button class="link" aria-label="Inspect ${s.code} submission, ${s.verdict}" data-action="inspect" data-id="${s.id}">${badge(s.language === 'java' && s.verdict === 'Pending' ? 'Awaiting review' : s.verdict)}</button></td>
    <td class="number">${s.passed}/${s.total}</td></tr>`)
  return panel(compact ? 'Recent submissions' : '',
    table(['Time', 'Problem', ...(staff ? ['Team'] : []), 'Language', 'Verdict', 'Passed'], rows, 'No submissions yet', ['Passed']),
    compact ? undefined : html`<div class="actions">
      <button data-action="previous" ${!w.offset && 'disabled'}>Previous</button><button data-action="next" ${list.length < 30 && 'disabled'}>Next</button></div>`)
}

export function board({ e, division }: View) {
  const ps = e.problems.filter(p => p.published && !p.practice && p.divisions.includes(division))
  const rows = e.board.filter(r => r.division_id === division).map(r => html`
    <tr class="${e.team?.id === r.id ? 'highlight' : ''}"><td class="number">#${r.rank}</td><td><strong>${r.name}</strong></td><td>${r.school}</td>
    <td class="number"><strong>${r.score}</strong></td><td class="number">${r.solved}</td><td class="number">${r.reached ? duration(r.reached - e.started) : '—'}</td><td class="number">${r.attempts}</td>
    ${ps.map(p => html`<td class="number">${r.parts[p.id]?.solved ? badge('Solved') : r.parts[p.id]?.points ?? '—'}</td>`)}</tr>`)
  return panel('', html`
    ${table(['Rank', 'Team', 'School', 'Points', 'Solved', 'Last gain', 'Tries', ...ps.map(p => p.code)], rows, 'No eligible teams', ['Rank', 'Points', 'Solved', 'Last gain', 'Tries', ...ps.map(p => p.code)])}
    <p class="item">Tiebreaker · ${e.config.tiebreak} · Updates automatically</p>`,
    html`<div class="actions">${e.frozen && badge(e.role === 'competitor' ? 'Frozen' : 'Frozen for teams')}
      <select id="division" aria-label="Division">${e.divisions.map(d => option(d.id, d.name, d.id === division))}</select>
      ${e.role === 'admin' && html`<button data-action="export">${icon('download')}CSV</button>`}</div>`)
}

function notices(e: EventData, compose = true) {
  return panel('Announcements', html`
    ${compose && e.role !== 'competitor' && html`<form class="pad" data-form="notice">
      <label>New announcement<textarea name="message" rows="3" required></textarea></label><button class="primary">Publish</button></form>`}
    ${e.notices.length ? e.notices.map(n => html`<div class="item"><small>${new Date(n.sent).toLocaleString()}</small><p>${n.message}</p></div>`) : empty('No announcements yet')}`)
}

export function messages(e: EventData) {
  const staff = e.role !== 'competitor'
  const questions = html`
    ${(staff || e.team) && html`<form class="pad" data-form="question">
      <label>Topic<select name="problem_id"><option value="">General rules</option>${e.problems.map(p => option(p.id, p.title))}</select></label>
      <label>${staff ? 'Private staff report' : 'Ask the judges'}<textarea required name="message" rows="3"></textarea></label><button class="primary">Send</button></form>`}
    ${e.questions.map(q => html`<div class="item"><small>${new Date(q.updated).toLocaleString()} · ${e.problems.find(p => p.id === q.problem_id)?.code || 'General'} ${staff && (e.teams.find(t => t.id === q.team_id)?.name || 'Staff')}</small>
      <p>${q.message}</p>${badge(q.resolved ? 'Resolved' : 'Pending')}${q.answer && html`<p><strong>${q.shared ? 'Public' : 'Private'} reply</strong> ${q.answer}</p>`}
      ${staff && html`<form data-form="answer" data-id="${q.id}">
        <label>Response<textarea name="answer" required>${q.answer}</textarea></label>
        ${q.team_id && check('shared', 'Publish to teams', !!q.shared)}${check('resolved', 'Resolved', true)}<button>Reply</button></form>`}</div>`)}`
  return html`<div class="overview">${panel('Clarifications', questions)}${notices(e)}</div>`
}

export function teams(e: EventData) {
  const admin = e.role === 'admin', t = e.team
  if (t) return panel(t.name, html`<div class="pad">${e.divisions.find(d => d.id === t.division_id)?.name} · ${t.school}
    <p>Team invite code <code>${t.invite}</code></p><p>Team size · ${e.config.minimum}–${e.config.maximum} required</p></div>`, badge(t.approved ? 'Approved' : 'Pending'))
  const allowed = admin || (e.config.self_register && e.state === 'registration' && e.now >= e.config.opens)
  return panel('Register a team', !allowed ? html`<div class="pad">Self-registration unavailable. ${e.config.self_register && scheduled(e.config) ? new Date(e.config.opens).toLocaleString() + ' – ' + new Date(e.config.closes).toLocaleString() : 'Contact the organizers.'}</div>` :
    html`<div class="pad"><form data-form="team"><div class="fields">
      <label>Team name<input name="name" required></label><label>School<input name="school" ${e.config.require_school && 'required'}></label>
      <label>Division<select name="division_id">${e.divisions.map(d => option(d.id, d.name + ' · ' + d.eligibility))}</select></label></div>
      <button class="primary">Create team</button></form>
    ${!admin && html`<form class="actions" data-form="join"><label>Team invite code<input name="invite" required></label><button>Join team</button></form>`}</div>`)
}
