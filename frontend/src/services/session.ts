import type { AuthChangeEvent, Session } from '@supabase/supabase-js'
import { auth, demo } from './api'
import { el, html, put, icon } from '../components/ui'

export function signIn(start: (token: string) => void) {
  const form = el<HTMLFormElement>('#credentials')
  const status = el('#login-status')
  function ready(signedIn: boolean) {
    el('#restoring').hidden = true
    el('#login').hidden = signedIn
  }
  if (demo) {
    ready(!!sessionStorage.account)
    form.hidden = true
    el('#demo-users').hidden = false
    put('#demo-users', html`<p>Local demo · Choose an account</p>
      ${['student', 'admin', 'judge', 'partner', 'rival'].map(id => html`<button class="capitalize" data-user="${id}">${id}${icon('chevron-right')}</button>`)}`)
    el('#demo-users').onclick = ev => {
      const user = (ev.target as Element).closest('button')?.dataset.user
      if (user) { sessionStorage.account = user; start(user) }
    }
    if (sessionStorage.account) start(sessionStorage.account)
    return
  }
  if (!auth) {
    ready(false)
    form.hidden = true
    status.textContent = 'Configure Supabase Auth or enable the local demo. See README.md.'
    return
  }
  const client = auth
  let register = false
  const toggle = el<HTMLButtonElement>('[data-action="signup"]')
  toggle.onclick = () => {
    register = !register
    el('#auth-title').textContent = register ? 'Create your AYPC account' : 'Sign in to AYPC'
    el('#auth-intro').textContent = register ? 'Register with an email you can verify.' : 'Use your existing competition account.'
    el('#repeat').hidden = !register
    el<HTMLInputElement>('#repeat input').disabled = !register
    toggle.textContent = register ? 'Back to sign in' : 'Create account'
    el('[type=submit]', form).textContent = register ? 'Register' : 'Sign in'
    el('input[name=password]', form).setAttribute('autocomplete', register ? 'new-password' : 'current-password')
    status.textContent = ''
  }
  form.onsubmit = async ev => {
    ev.preventDefault()
    const submit = el<HTMLButtonElement>('[type=submit]', form)
    if (submit.disabled) return
    const creatingAccount = register
    if (register && el<HTMLInputElement>('#repeat input').value !== el<HTMLInputElement>('[name=password]').value) {
      status.textContent = 'Passwords must match.'
      return
    }
    submit.disabled = toggle.disabled = true
    status.textContent = creatingAccount ? 'Creating your account…' : 'Signing in…'
    const data = new FormData(form)
    const credentials = { email: String(data.get('email')), password: String(data.get('password')) }
    try {
      const result = creatingAccount ? await client.signUp(credentials) : await client.signInWithPassword(credentials)
      if (result.error) status.textContent = result.error.message
      else if (creatingAccount && !result.data.session) status.textContent = 'Check your email to verify your account.'
    } catch (err) { status.textContent = String(err) }
    finally { submit.disabled = toggle.disabled = false }
  }
  client.onAuthStateChange((event: AuthChangeEvent, session: Session | null) => {
    if (session) start(session.access_token)
    else if (event === 'INITIAL_SESSION') ready(false)
    else if (event === 'SIGNED_OUT') location.reload()
  })
}

export async function signOut() {
  sessionStorage.removeItem('account')
  for (const key of Object.keys(sessionStorage)) if (key.startsWith('aypc:events:')) sessionStorage.removeItem(key)
  for (const k of Object.keys(localStorage)) if (k.startsWith('aypc:source:')) localStorage.removeItem(k)
  if (auth) await auth.signOut()
  location.reload()
}
