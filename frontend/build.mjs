import { copyFileSync, existsSync, mkdirSync, watch } from 'node:fs'
import { spawn } from 'node:child_process'
import { context } from 'esbuild'

const dev = process.argv.includes('--serve')
if (existsSync('.env')) process.loadEnvFile('.env')
const env = process.env
// Never pass process.env or private server credentials to the client.
const settings = {
  apiUrl: env.PUBLIC_API_URL || 'http://localhost:8000/api/v1',
  supabaseUrl: env.PUBLIC_SUPABASE_URL,
  publishableKey: env.PUBLIC_SUPABASE_PUBLISHABLE_KEY,
  demo: dev && env.PUBLIC_LOCAL_DEMO === '1'
}

mkdirSync('dist', {recursive:true})
const copy = () => copyFileSync('index.html','dist/index.html')
copy()
const css = spawn('tailwindcss', ['-i','src/style.css','-o','dist/style.css', dev?'--watch=always':'--minify'], {stdio:'inherit'})
css.on('exit', code => { if (code) process.exitCode = code })

const build = await context({
  entryPoints: { main:'src/main.ts', worker:'node_modules/monaco-editor/esm/vs/editor/editor.worker.js' },
  bundle:true, format:'esm', splitting:true, outdir:'dist', target:'es2022', minify:!dev,
  define:{PUBLIC_SETTINGS:JSON.stringify(settings)}, loader:{'.ttf':'file'}, logLevel:'info'
})
if (dev) {
  watch('index.html',copy)
  await build.watch()
  await build.serve({servedir:'dist',host:'127.0.0.1',port:5173})
  console.log('Open http://localhost:5173 and reload after edits.')
} else {
  await build.rebuild()
  await build.dispose()
}
