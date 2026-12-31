import { html, panel, empty } from '../components/ui'
import type { Division } from '../types'

export interface Listing {
  id: string; name: string; description: string; start: number; state: string
  team_id?: string; available: boolean; divisions: Division[]; opens: number; closes: number
}
export function listings(events: Listing[]) {
  if (!events.length) return empty('No competitions are listed yet.')
  return html`${events.map(e => panel(e.name, html`<div class="pad stack">
    <p>${e.description}</p><p>${e.start ? new Date(e.start).toLocaleString() : 'Manual start'} · ${e.state}</p>
    <p>${e.divisions.map(d=>[d.name,d.eligibility,d.restricted?'Approval required':''].filter(Boolean).join(' · ')).join(' / ')}</p>
    ${!!e.opens && html`<p>Registration · ${new Date(e.opens).toLocaleString()} – ${new Date(e.closes).toLocaleString()}</p>`}
    <div class="actions"><button class="primary" data-action="enter" data-id="${e.id}">${e.team_id ? 'Registered · View team' : e.available ? 'Create or join a team' : 'Open competition'}</button>
    ${!e.team_id && !e.available && 'Self-registration unavailable'}
    <a href="#spectator/${e.id}" target="_blank" rel="noopener">Spectator display</a></div></div>`))}`
}
