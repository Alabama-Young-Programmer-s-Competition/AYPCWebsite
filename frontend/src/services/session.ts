import type { AuthChangeEvent, Session } from '@supabase/supabase-js'
import { auth, demo } from './api'
import { el, html, put, icon } from '../components/ui'

export function signIn(start: (token: string) => void) {
  const form = el<HTMLFormElement>('#credentials')
  const status = el('#login-status')
  if (demo) {
    form.hidden = true
    el('#demo-users').hidden = false
    put('#demo-users', html`<p>Local demo · Choose an account</p>
      ${['student', 'admin', 'judge', 'partner', 'rival'].map(id => html`<button class="wide capitalize" data-user="${id}">${id}${icon('chevron-right')}</button>`)}`)
    el('#demo-users').onclick = ev => {
      const user = (ev.target as Element).closest('button')?.dataset.user
      if (user) { sessionStorage.account = user; start(user) }
    }
    if (sessionStorage.account) start(sessionStorage.account)
    return
  }
  if (!auth) {
    form.hidden = true
    status.textContent = 'Configure Supabase Auth or enable the local demo. See README.md.'
    return
  }
  const client = auth
  let register = false
  const toggle = el('[data-action="signup"]')
  toggle.onclick = () => {
    register = !register
    toggle.textContent = register ? 'Back to sign in' : 'Create account'
    el('[type=submit]', form).textContent = register ? 'Register' : 'Sign in'
    el('input[name=password]', form).setAttribute('autocomplete', register ? 'new-password' : 'current-password')
    status.textContent = ''
  }
  form.onsubmit = async ev => {
    ev.preventDefault()
    const data = new FormData(form)
    const credentials = { email: String(data.get('email')), password: String(data.get('password')) }
    try {
      const result = register ? await client.signUp(credentials) : await client.signInWithPassword(credentials)
      status.textContent = result.error?.message || (register ? 'Check your email to verify your account.' : 'Signing in…')
    } catch (err) { status.textContent = String(err) }
  }
  client.onAuthStateChange((event: AuthChangeEvent, session: Session | null) => {
    if (session) start(session.access_token)
    else if (event === 'SIGNED_OUT') location.reload()
  })
}

export async function signOut() {
  sessionStorage.removeItem('account')
  for (const k of Object.keys(localStorage)) if (k.startsWith('aypc:source:')) localStorage.removeItem(k)
  if (auth) await auth.signOut()
  location.reload()
}
