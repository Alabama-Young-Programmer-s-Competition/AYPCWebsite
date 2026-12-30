import type { View, Settings, Division, Example, EventData, Profile } from '../types'
import { html, table, badge, icon, panel, check, option, el } from '../components/ui'
import { dateInput } from '../services/utils'
import { teams, connectivity } from './contest'

const sections: Record<string, Partial<Record<keyof Settings, string>>> = {
  General: { description: 'Description', rules: 'Rules', logo: 'Logo URL (HTTPS)', accent: 'Accent color' },
  Schedule: { opens: 'Registration opens', closes: 'Registration closes', start: 'Scheduled start', duration: 'Minutes', practice: 'Practice starts (optional)', freeze: 'Leaderboard freeze (optional)' },
  Teams: { minimum: 'Minimum size', maximum: 'Maximum size', capacity: 'Maximum teams', self_register: 'Self-registration', approval: 'Require approval', require_school: 'Require school' },
  Scoring: { partial: 'Partial credit', penalty: 'Points lost per incorrect attempt', tiebreak: 'Tiebreaker' },
  Judging: { seconds: 'Time limit (s)', memory: 'Memory (MB)', comparison: 'Output comparison' }
}
const dates = ['opens', 'closes', 'start', 'practice', 'freeze']
const choices: Record<string, string[]> = { tiebreak: ['earliest', 'solved', 'fewest attempts'], comparison: ['lines', 'tokens', 'exact'] }

function setting(k: string, label: string, value: unknown) {
  if (typeof value === 'boolean') return check(k, label, value)
  if (choices[k]) return html`<label>${label}<select name="${k}">${choices[k].map(o => option(o, o, o === value))}</select></label>`
  if (['rules', 'description'].includes(k)) return html`<label class="full-field">${label}<textarea name="${k}" rows="${k === 'rules' ? 5 : 3}">${value}</textarea></label>`
  const type = dates.includes(k) ? 'datetime-local' : typeof value === 'number' ? 'number' : k === 'accent' ? 'color' : 'text'
  return html`<label>${label}<input name="${k}" type="${type}" value="${dates.includes(k) ? dateInput(Number(value)) : value}" ${type === 'number' && 'step=any'}></label>`
}

export function settingsData(data: FormData, config: Settings) {
  const result: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(config)) {
    const raw = String(data.get(k) || '')
    result[k] = dates.includes(k) ? Date.parse(raw) || 0 : typeof v === 'boolean' ? data.has(k) : typeof v === 'number' ? Number(raw) : raw
  }
  result.languages = data.getAll('languages')
  return { name: data.get('name'), config: result }
}

function divisionForm(locked: boolean, d?: Division) {
  return html`<form data-form="division" data-id="${d?.id}"><fieldset ${locked && 'disabled'}>
    <div class="fields"><label>Division name<input name="name" value="${d?.name}" required></label>
    <label>Eligibility<input name="eligibility" value="${d?.eligibility}"></label>
    ${check('restricted', 'Manual eligibility review', !!d?.restricted)}</div>
    <div class="actions"><button>${d ? 'Update' : 'Add division'}</button>
      ${d && html`<button type="button" class="danger" data-action="remove-division" data-id="${d.id}">Remove</button>`}</div>
  </fieldset></form>`
}

export function languageOptions(me: Profile, selected: string[]) {
  const available = new Set(['python', ...(me.worker_languages ?? []), ...selected])
  return html`${Object.entries(me.languages)
    .filter(([id]) => !me.worker_mode || available.has(id))
    .map(([id, language]) => check('languages', language.name, selected.includes(id), id))}`
}

export function setup({ e, me }: View) {
  const locked = e.state !== 'draft'
  const config = html`<form class="pad" data-form="settings"><fieldset ${locked && 'disabled'}>
    <label>Competition name<input name="name" value="${e.name}" required></label>
    ${Object.entries(sections).map(([section, labels]) => html`<div class="form-section"><h3>${section}</h3>
      ${section === 'Schedule' && html`<p>Local time · Registration closes and the contest starts automatically at the saved times.</p>`}
      <div class="fields">${Object.entries(labels).map(([key, label]) => setting(key, label, e.config[key as keyof Settings]))}</div></div>`)}
    <div class="form-section"><h3>Languages</h3><div class="actions" id="language-options">${languageOptions(me, e.config.languages)}</div>
    ${me.worker_mode && !locked && html`<p>Start the organizer worker, then select Check under Provider to refresh available languages.</p>`}</div>
    ${me.reviewed_java && html`<p>Java 17 uses CheerpJ. Review each Java submission under Submissions before it can run.</p>`}
    <button class="primary">${locked ? 'Settings locked' : 'Save settings'}</button>
  </fieldset></form>`
  const checklist = html`<div class="pad stack">${Object.entries(e.checklist).map(([label, ok]) => html`
    <span class="actions ${ok ? 'success' : ''}">${icon(ok ? 'circle-check' : 'circle')}${label}</span>`)}
    </div>`
  return html`<div class="overview"><div>${panel('Competition settings', config)}
    ${panel('Divisions', html`<div class="pad">${e.divisions.map(d => divisionForm(locked, d))}${!locked && divisionForm(false)}</div>`)}</div>
    <div>${panel('Launch checklist', checklist)}${panel('Provider', html`<div class="pad">${connectivity()}</div>`)}</div></div>`
}

export function people(e: EventData) {
  const registration = ['registration', 'draft'].includes(e.state)
  const teamRows = e.teams.map(t => html`<tr><td>${t.name}<p>${t.school}</p></td><td>${e.divisions.find(d => d.id === t.division_id)?.name}</td>
    <td>${t.size}</td><td><code>${t.invite}</code></td><td>${badge(t.approved ? 'Approved' : 'Pending')}</td>
    <td><button data-action="approve" data-id="${t.id}" ${!registration && e.state !== 'ready' && 'disabled'}>${t.approved ? 'Revoke' : 'Approve'}</button></td></tr>`)
  const users = e.users.filter(u => !u.admin).map(u => html`<tr><td>${u.email}</td><td>
      <select aria-label="Team for ${u.email}" data-member="${u.id}" ${(!registration || !!u.judge) && 'disabled'}>
      <option value="">Unassigned</option>${e.teams.filter(t => !u.team_id || u.team_id === t.id).map(t => option(t.id, t.name, u.team_id === t.id))}</select></td>
      <td><button data-action="judge" data-id="${u.id}" ${!!u.team_id && 'disabled'}>${u.judge ? 'Remove judge' : 'Assign judge'}</button></td>
      <td><button data-action="disabled" data-id="${u.id}">${u.disabled ? 'Enable' : 'Disable'}</button></td></tr>`)
  return html`${registration && teams(e)}${panel('Teams', table(['Team', 'Division', 'Size', 'Invite code', 'Status', 'Approval'], teamRows))}
    ${panel('Accounts', html`<p class="pad">Accounts can exist without joining this competition. Assign a team here to add someone to this event.</p>
      ${table(['Email', 'Team', 'Judge access', 'Organization access'], users)}`)}`
}

export function testRow(item?: Example) {
  return html`<div class="fields case"><label>Standard input<textarea name="stdin">${item?.stdin}</textarea></label>
    <label>Expected output<textarea name="expected">${item?.expected}</textarea></label>
    <button type="button" data-action="remove-case">Remove</button></div>`
}

export function problemForm({ e, problem: p, me }: View) {
  return panel('', html`<form class="pad" data-form="problem">
    <div class="fields">
      <label>Identifier<input name="code" required value="${p?.code}"></label>
      <label>Title<input name="title" required value="${p?.title}"></label>
      <label>Difficulty<select name="difficulty">${['Easy', 'Medium', 'Hard'].map(x => option(x, x, p?.difficulty === x))}</select></label>
      <label>Points<input name="points" type="number" min="1" value="${p?.points || 100}" required></label>
      <label>Seconds<input name="seconds" type="number" step="0.1" placeholder="${e.config.seconds}" value="${p?.seconds}"></label>
      <label>Memory (MB)<input name="memory" type="number" placeholder="${e.config.memory}" value="${p?.memory}"></label>
    </div>
    <div class="actions">${e.divisions.map(d => check('divisions', d.name, !p || p.divisions.includes(d.id), d.id))}</div>
    ${(['description', 'input_format', 'output_format', 'constraints'] as const).map(k => html`
      <label class="capitalize">${k === 'description' ? 'Statement (Markdown)' : k.replace('_', ' ')}
      <textarea name="${k}" rows="${k === 'description' ? 7 : 2}" ${k === 'description' && 'required'}>${p?.[k]}</textarea></label>`)}
    <h3 class="form-section">Public examples</h3><div id="examples">${p?.examples.map(testRow)}</div>
    <button type="button" data-action="add-case" data-id="examples">Add example</button>
    <h3 class="form-section">Private tests</h3><label>Replace with JSON file<input type="file" id="import" accept=".json"></label>
    <div id="tests">${p ? p.tests.map(testRow) : testRow()}</div><button type="button" data-action="add-case" data-id="tests">Add case</button>
    <h3 class="form-section">Reference solution (optional)</h3>
    <p>Judging uses the private test inputs and expected outputs. Add a reference solution only if you want to check the tests against it.</p>
    <select name="reference_language" aria-label="Reference language">${Object.entries(me.languages)
      .filter(([id]) => !me.worker_mode || e.config.languages.includes(id) || id === p?.reference_language)
      .map(([id, l]) => option(id, l.name, p?.reference_language === id))}</select>
    <textarea name="reference_source" aria-label="Reference source" rows="6">${p?.reference_source}</textarea>
    <div class="actions">${check('published', 'Published for release', p?.published)}${check('practice', 'Practice only', p?.practice)}
    <button class="primary">Save problem</button>
    ${p && html`<button type="submit" value="copy">Duplicate</button>
      ${p.reference_source?.trim() && html`<button type="button" data-action="validate" data-id="${p.id}">Validate saved tests</button>`}
      <button type="button" class="danger" data-action="delete" data-id="${p.id}">Delete</button>`}</div></form>`)
}

function cases(name: string) {
  return Array.from(document.querySelectorAll('#' + name + ' .case'), row => ({
    stdin: el<HTMLTextAreaElement>('[name=stdin]', row).value, expected: el<HTMLTextAreaElement>('[name=expected]', row).value
  }))
}

export function problemData(data: FormData) {
  data.delete('stdin')
  data.delete('expected')
  return {
    ...Object.fromEntries(data), examples: cases('examples'), tests: cases('tests'), divisions: data.getAll('divisions'),
    points: Number(data.get('points')), memory: Number(data.get('memory')) || null, seconds: Number(data.get('seconds')) || null,
    published: data.has('published'), practice: data.has('practice')
  }
}
