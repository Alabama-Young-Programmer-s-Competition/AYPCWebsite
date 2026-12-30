import { el } from './components/ui'

const root = document.documentElement
const toggle = el<HTMLButtonElement>('.theme-toggle')

function setTheme(dark: boolean) {
  root.classList.toggle('dark', dark)
  toggle.setAttribute('aria-pressed', String(dark))
}

setTheme(localStorage.theme === 'dark')
toggle.hidden = false
toggle.addEventListener('click', () => {
  const dark = !root.classList.contains('dark')
  setTheme(dark)
  localStorage.theme = dark ? 'dark' : 'light'
  document.dispatchEvent(new Event('themechange'))
})

// Older Supabase confirmation links may still return to the site's root URL.
if (location.pathname === '/') {
  const authFragment = new URLSearchParams(location.hash.slice(1))
  if (authFragment.has('access_token') || authFragment.has('error_code')) {
    location.replace('/portal/' + location.search + location.hash)
  }
}
