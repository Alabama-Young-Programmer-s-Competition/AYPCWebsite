import { existsSync, mkdirSync, readFileSync, watch, writeFileSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { context } from 'esbuild'

const dev = process.argv.includes('--serve')
const fixture = process.argv.includes('--java-fixture')
const outputDir = fixture ? process.env.AYPC_FIXTURE_DIR : 'dist'
if (!outputDir || (fixture && dev)) throw Error('Expected a separate Java fixture directory')
if (!fixture && existsSync('.env')) process.loadEnvFile('.env')
const env = process.env
// Never pass process.env or private server credentials to the client.
const settings = fixture ? { apiUrl: '/api/v1', demo: true } : {
  apiUrl: env.PUBLIC_API_URL || 'http://localhost:8000/api/v1',
  supabaseUrl: env.PUBLIC_SUPABASE_URL,
  publishableKey: env.PUBLIC_SUPABASE_PUBLISHABLE_KEY,
  demo: dev && env.PUBLIC_LOCAL_DEMO === '1'
}

mkdirSync(outputDir + '/portal', {recursive:true})
function buildPages() {
  const layout = readFileSync('index.html', 'utf8')
  const title = "Alabama Young Programmer's Competition"
  const navigation = `<nav class="site-nav" aria-label="On this page">
        <a href="#announcements">Announcements</a>
        <a href="#registration">Registration</a>
        <a href="#contest-guide">Contest guide</a>
      </nav>`
  for (const page of ['home', 'portal']) {
    const portal = page === 'portal'
    const content = readFileSync(`pages/${page}.html`, 'utf8').trimEnd()
    const output = layout
      .replace('<!-- title -->', portal ? `Competition portal | ${title}` : title)
      .replace('<!-- portal-assets -->', portal ? '<link rel="stylesheet" href="/main.css">\n  <script type="module" src="/main.js"></script>' : '')
      .replace('<!-- site-navigation -->', portal ? '' : navigation)
      .replace('  <!-- content -->', () => content)
    writeFileSync(outputDir + (portal ? '/portal/index.html' : '/index.html'), output)
  }
}
buildPages()
const css = spawn('tailwindcss', ['-i','src/style.css','-o',outputDir + '/style.css', dev?'--watch=always':'--minify'], {stdio:'inherit'})
css.on('exit', code => { if (code) process.exitCode = code })

const build = await context({
  entryPoints: { site:'src/site.ts', main:'src/main.ts', worker:'node_modules/monaco-editor/esm/vs/editor/editor.worker.js' },
  bundle:true, format:'esm', splitting:true, outdir:outputDir, target:'es2022', minify:!dev,
  define:{PUBLIC_SETTINGS:JSON.stringify(settings)}, loader:{'.ttf':'file'}, logLevel:'info'
})
if (dev) {
  watch('index.html', buildPages)
  watch('pages', buildPages)
  await build.watch()
  await build.serve({servedir:'dist',host:'127.0.0.1',port:5173})
  console.log('Open http://localhost:5173 and reload after edits.')
} else {
  await build.rebuild()
  await build.dispose()
}
