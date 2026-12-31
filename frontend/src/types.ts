import type { Policy } from './services/integrity'
export type Registry = Record<string, { name: string; extension: string; editor: string }>
export interface User {
  id: string; email: string; admin: number; disabled: number; team_id?: string; judge?: string
}
export interface Profile extends User { languages: Registry; demo: boolean; mock: boolean; domjudge?: boolean; worker_mode?: boolean; reviewed_java?: boolean; worker_languages?: string[] | null }
export interface Settings {
  hide_board: boolean
  integrity: Policy
  description: string; rules: string; logo: string; accent: string
  opens: number; closes: number; start: number; duration: number; practice: number; freeze: number
  minimum: number; maximum: number; capacity: number; self_register: boolean; approval: boolean; require_school: boolean
  partial: boolean; penalty: number; tiebreak: string; languages: string[]
  seconds: number; memory: number; comparison: string
}
export interface Division { id: string; name: string; eligibility: string; restricted: number }
export interface Team { id: string; name: string; school: string; division_id: string; invite: string; approved: number; size: number }
export interface Example { stdin: string; expected: string }
export interface Problem {
  bonus_of?: string; prize_only?: boolean; prize?: string; eligibility?: string; assets?: string[]
  language_seconds?: Record<string, number>; allowed_languages?: string[]
  id: string; code: string; title: string; description: string; input_format: string; output_format: string
  constraints: string; difficulty: string; points: number; divisions: string[]; examples: Example[]; tests: Example[]
  reference_source: string; reference_language: string; seconds?: number; memory?: number; published: boolean; practice: boolean
}
export interface Entry {
  id: string; name: string; school: string; division_id: string; score: number; solved: number; attempts: number
  reached: number; rank: number; parts: Record<string, { points: number; solved: boolean; attempts: number }>
}
export interface Submission {
  problem_id: string
  id: string; team: string | null; code: string; language: string; verdict: string; submitted: number; passed: number; total: number; attempt: number
}
export interface Question {
  staff_origin?: boolean; can_reply?: boolean
  replies?: { id: string; parent_id: string; staff: number; message: string; sent: number }[]
  id: string; problem_id?: string; team_id?: string; message: string; answer?: string; shared: number; resolved: number; updated: number
}
export interface EventData {
  preview?: boolean; members?: string[]
  winners?: {team:string;problem_id:string;language:string}[]
  needs_agreement?: boolean
  id: string; name: string; config: Settings; state: string; started: number; ends: number; now: number; frozen: boolean
  role: 'admin' | 'competitor' | 'judge'; team: Team | null; eligible: boolean; mine: Entry | null
  divisions: Division[]; board: Entry[]; problems: Problem[]; history: Submission[]; attempts?: Record<string, { n: number; solved: number }>
  notices: { id: string; message: string; sent: number }[]; questions: Question[]
  pending: number; active: number; stats: { verdict: string; n: number }[]; teams: Team[]; users: User[]; checklist: Record<string, boolean>
}
export interface View {
  e: EventData
  me: Profile
  page: string
  division: string
  offset: number
  history: Submission[]
  problem?: Problem
}
