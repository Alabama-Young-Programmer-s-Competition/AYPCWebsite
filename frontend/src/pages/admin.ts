import { switches, thresholds, type Policy } from '../services/integrity'
import type { View, Settings, Division, Example, EventData, Profile } from '../types'
import { html, table, badge, panel, check, option, el } from '../components/ui'
import { dateInput } from '../services/utils'
import { teams, connectivity, scheduled, controlsFor } from './contest'

const sections: Record<string, Partial<Record<keyof Settings, string>>> = {
  'Description and branding': { description: 'Description', logo: 'Logo URL (HTTPS)', accent: 'Accent color' },
  Teams: { minimum: 'Minimum size', maximum: 'Maximum size', capacity: 'Maximum teams', self_register: 'Self-registration', approval: 'Require approval', require_school: 'Require school' },
  Scoring: { hide_board: 'Hide standings', partial: 'Partial credit', penalty: 'Points lost per incorrect attempt', tiebreak: 'Tiebreaker' },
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
  if (config.integrity) {
    result.integrity = Object.fromEntries(Object.entries(config.integrity).map(([key, value]) =>
      [key, typeof value === 'boolean' ? data.has('integrity_' + key) : Number(data.get('integrity_' + key))]))
  }
  if (!data.has('scheduled')) {
    for (const key of dates) result[key] = 0
  } else if (!result.opens || !result.closes || !result.start) {
    throw Error('Enter all three schedule times or turn off automatic scheduling.')
  }
  result.languages = data.getAll('languages')
  if (!data.has('languages')) throw Error('Choose at least one language.')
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

function launch(e: EventData) {
  const missing = Object.keys(e.checklist).filter(key => !e.checklist[key])
  const divisions = e.divisions.filter(d => !e.problems.some(p =>
    p.published && !p.practice && p.divisions.includes(d.id)))
  const candidate = e.problems.find(p => divisions.some(d => p.divisions.includes(d.id)))
  const hints: Record<string, string> = {
    Rules: 'Add the competition rules and save.',
    'Registration and start times': 'Open registration before it closes. Start at or after closing.',
    'Practice window': 'Start practice during registration or before the contest begins.',
    'Freeze within contest': 'Set the freeze between the start and end.',
    'Team size limits': 'Minimum team size must not exceed the maximum.',
    'Published problems in every division': 'Publish a main round problem for ' + divisions.map(d => d.name).join(', ') + '.',
    'Practice problems': 'Publish a practice problem or clear the practice time.'
  }
  const beforeStart = ['draft', 'registration', 'ready'].includes(e.state)
  return html`<div class="pad stack" aria-live="polite">
    ${missing.map(key => html`<p>${hints[key] || key}</p>`)}
    ${candidate && e.state === 'draft' && html`<div>
      <p>Under Availability, choose “Publish for the main round” and save.</p>
      <button class="link" data-go="Edit/${candidate.id}">Edit ${candidate.title}</button></div>`}
    ${!missing.length && beforeStart && html`<strong class="success">Setup complete · ${e.config.duration} minutes</strong>
      <p>${e.teams.length} teams registered. ${scheduled(e.config) ? 'Scheduled start: ' + new Date(e.config.start).toLocaleString() : 'You control when the clock starts.'}</p>
      ${controlsFor(e)}`}
    ${!beforeStart && html`<button data-go="Overview">Go to contest controls</button>`}
    ${e.state === 'draft' && html`<div class="actions"><button data-go="${e.problems.length ? 'Problems' : 'Edit/new'}">${e.problems.length ? 'Manage problems' : 'Add problem'}</button>
      <button data-go="People">Set up teams</button></div>`}
    <p id="setup-status" hidden>Save your changes to update launch checks.</p>
  </div>`
}

export function setup({ e, me }: View) {
  const locked = ['finished','published','archived'].includes(e.state)
  const c = e.config
  const config = html`<form class="pad" data-form="settings"><fieldset ${locked && 'disabled'}>
    <div class="fields"><label>Competition name<input name="name" value="${e.name}" required></label>
    <label>Duration (minutes)<input name="duration" ${e.state === 'live' && 'readonly'} type="number" min="1" max="1440" value="${c.duration}" required></label></div>
    ${setting('rules', 'Competition rules', c.rules)}
    <div><h3>Languages</h3><div class="actions" id="language-options">${languageOptions(me, c.languages)}</div>
    ${me.worker_mode && !locked && html`<p>Use Check under Judge to find more languages.</p>`}</div>
    ${me.reviewed_java && html`<p>Review Java submissions before they run under Submissions.</p>`}
    <div class="form-section" ${e.state === 'live' && 'hidden'}>${check('scheduled', 'Schedule an automatic start', scheduled(c))}
      <p id="manual-help" ${scheduled(c) && 'hidden'}>Start now with existing teams, or open registration and start when everyone is ready.</p>
      <div id="schedule" ${!scheduled(c) && 'hidden'}>
        <p>Local time. Open registration after saving to activate this schedule.</p>
        <div class="fields">${setting('opens', 'Registration opens', c.opens)}${setting('closes', 'Registration closes', c.closes)}
        ${setting('start', 'Contest starts', c.start)}${setting('practice', 'Practice (optional)', c.practice)}
        ${setting('freeze', 'Freeze (optional)', c.freeze)}</div>
      </div></div>
    ${Object.entries(sections).map(([section, labels]) => html`<details class="form-section"><summary>${section}</summary>
      <div class="fields">${Object.entries(labels).map(([key, label]) => setting(key, label, c[key as keyof Settings]))}</div></details>`)}
    ${c.integrity && html`<details class="form-section"><summary>Integrity settings</summary>
      <p>Live round only. Review signals never change scores. Warnings can be local without recording paste sizes.</p>
      <div class="fields">${Object.entries(switches).map(([key, label]) => setting('integrity_' + key, label, c.integrity[key as keyof Policy]))}</div>
      <h3 class="form-section">Review thresholds</h3>
      <div class="fields">${Object.entries(thresholds).map(([key, label]) => setting('integrity_' + key, label, c.integrity[key as keyof Policy]))}</div>
      <p>History records editor snapshots. Choose 1–90 days of retention. Scans use 50–100% similarity.</p>
    </details>`}
    ${e.state !== 'draft' && !locked && html`<p>Changing scoring, languages or team limits can affect existing results and eligibility. Changes are logged. Use Extend time for a live round.</p>`}
    <div class="actions save-row"><button class="primary">${locked ? 'Settings locked' : 'Save settings'}</button>
      <span id="save-state" role="status">${locked ? 'Results are locked.' : ''}</span></div>
  </fieldset></form>`
  return html`<div class="overview"><div>${panel('Competition settings', config)}
    ${panel('Divisions', html`<div class="pad">${e.divisions.map(d => divisionForm(e.state !== 'draft', d))}${e.state === 'draft' && divisionForm(false)}</div>`)}</div>
    <div><button class="danger" data-action="delete-event">Delete competition</button>${panel('Launch checklist', launch(e))}${panel('Provider', html`<div class="pad">${connectivity()}</div>`)}</div></div>`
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

      <label>Title<input name="title" required value="${p?.title}"></label>
      <label>Difficulty<select name="difficulty">${['Easy', 'Medium', 'Hard'].map(x => option(x, x, p?.difficulty === x))}</select></label>
      <label>Points<input name="points" type="number" min="1" value="${p?.points || 100}" required></label>
      <label>Seconds<input name="seconds" type="number" step="0.1" placeholder="${e.config.seconds}" value="${p?.seconds}"></label>
      <label>Memory (MB)<input name="memory" type="number" placeholder="${e.config.memory}" value="${p?.memory}"></label>
    </div>
    <div class="actions">${e.divisions.map(d => check('divisions', d.name, !p || p.divisions.includes(d.id), d.id))}</div>
    ${(['description', 'input_format', 'output_format', 'constraints'] as const).map(k => html`
      <label class="capitalize">${k === 'description' ? 'Statement or PDF introduction' : k.replace('_', ' ')}
      <textarea name="${k}" rows="${k === 'description' ? 7 : 2}" ${k === 'description' && 'required'}>${p?.[k]}</textarea></label>`)}
    <div class="fields">${['pdf','png'].map(kind => html`<label>${kind === 'pdf' ? 'Statement PDF' : 'Diagram PNG'} · 1 MiB
      <input type="file" name="${kind}" accept=".${kind}"></label>
      ${p?.assets?.includes(kind) && check('remove_'+kind,'Remove saved '+kind)}`)}</div>
    <button type="button" data-action="preview-text">Preview statement</button>
    <details class="form-section"><summary>Language limits and eligibility</summary>
      <p>Leave language selections empty to allow all enabled languages. Blank limits use the problem or competition default.</p>
      ${Object.entries(me.languages).map(([id,l]) => html`<div class="fields">${check('allowed_languages',l.name,p?.allowed_languages?.includes(id),id)}
      <label>${l.name} seconds<input name="limit_${id}" type="number" min=".1" max="10" step=".1" value="${p?.language_seconds?.[id]}"></label></div>`)}
    </details>
    <details class="form-section" ${p?.bonus_of && 'open'}><summary>Bonus challenge</summary>
      <label>Base problem<select name="bonus_of"><option value="">Standard problem</option>
      ${e.problems.filter(x => x.id !== p?.id && x.published && !x.practice && !x.bonus_of).map(x=>option(x.id,x.title,x.id===p?.bonus_of))}</select></label>
      <label>Prize<input name="prize" value="${p?.prize}"></label>
      <label>Eligibility requirements<input name="eligibility" value="${p?.eligibility}"></label>
      ${check('prize_only','Prize only · exclude from standings',p?.prize_only)}
    </details>
    <h3 class="form-section">Public examples</h3><div id="examples">${p?.examples.map(testRow)}</div>
    <button type="button" data-action="add-case" data-id="examples">Add example</button>
    <h3 class="form-section">Private tests</h3><label>Replace with JSON file<input type="file" id="import" accept=".json"></label>
    <div id="tests">${p ? p.tests.map(testRow) : testRow()}</div><button type="button" data-action="add-case" data-id="tests">Add case</button>
    <details class="form-section"><summary>Reference solution (optional)</summary>
    <p>Judging uses the private test inputs and expected outputs. Add a reference solution only if you want to check the tests against it.</p>
    <select name="reference_language" aria-label="Reference language">${Object.entries(me.languages)
      .filter(([id]) => !me.worker_mode || e.config.languages.includes(id) || id === p?.reference_language)
      .map(([id, l]) => option(id, l.name, p?.reference_language === id))}</select>
    <textarea name="reference_source" aria-label="Reference source" rows="6">${p?.reference_source}</textarea></details>
    <label>Availability<select name="release">
      ${option('draft', 'Draft · hidden from teams', !p?.published && !p?.practice)}
      ${option('main', 'Publish for the main round', !!p?.published && !p.practice)}
      ${option('practice', 'Publish for practice only', !!p?.published && !!p.practice)}
      ${p?.practice && !p.published && option('practice-draft', 'Practice draft · hidden from teams', true)}
    </select></label><div class="actions">
    <button class="primary">Save problem</button>
    ${p && html`<button type="submit" value="copy">Duplicate</button>
      <button type="button" data-action="domjudge-package" data-id="${p.id}">Download DOMjudge package</button>
      ${!me.domjudge && p.reference_source?.trim() && html`<button type="button" data-action="validate" data-id="${p.id}">Validate saved tests</button>`}
      <button type="button" class="danger" data-action="delete" data-id="${p.id}">Delete</button>`}</div></form>`)
}

function cases(name: string) {
  return Array.from(document.querySelectorAll('#' + name + ' .case'), row => ({
    stdin: el<HTMLTextAreaElement>('[name=stdin]', row).value, expected: el<HTMLTextAreaElement>('[name=expected]', row).value
  }))
}

export async function problemData(data: FormData) {
  const files: Record<string,string> = {}
  for (const kind of ['pdf','png']) {
    const file = data.get(kind) as File
    if (file?.size) {
      if (file.size > 1048576) throw Error('Choose a file up to 1 MiB.')
      const bytes = new Uint8Array(await file.arrayBuffer())
      let binary = ''
      for (let i=0; i<bytes.length; i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192))
      files[kind] = btoa(binary)
    } else if (data.has('remove_'+kind)) files[kind] = ''
    data.delete(kind)
    data.delete('remove_'+kind)
  }
  const language_seconds: Record<string,number> = {}
  for (const key of Array.from(data.keys())) if (key.startsWith('limit_')) {
    if (data.get(key)) language_seconds[key.slice(6)] = Number(data.get(key))
    data.delete(key)
  }
  const release = data.get('release')
  data.delete('release')
  data.delete('stdin')
  data.delete('expected')
  return {
    ...Object.fromEntries(data), files, language_seconds, allowed_languages: data.getAll('allowed_languages'),
    bonus_of: data.get('bonus_of') || null, prize_only: data.has('prize_only'), examples: cases('examples'), tests: cases('tests'), divisions: data.getAll('divisions'),
    points: Number(data.get('points')), memory: Number(data.get('memory')) || null, seconds: Number(data.get('seconds')) || null,
    published: release === 'main' || release === 'practice', practice: release === 'practice' || release === 'practice-draft'
  }
}
