import { detectLanguage } from '../services/language'
import type { Monitor } from '../services/integrity'
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api'
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution'
import 'monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution'
import 'monaco-editor/esm/vs/basic-languages/java/java.contribution'
import type { View } from '../types'
import { draftKey } from '../services/utils'
import { el } from './ui'

Object.assign(self, { MonacoEnvironment: { getWorker: () => new Worker('/worker.js', { type: 'module' }) } })

export function mount(w: View, notify: (msg: string) => void, monitor?: Monitor) {
  const { e, me } = w
  const pid = w.page.split('/')[1]
  const language = el<HTMLSelectElement>('#language')
  const upload = el<HTMLInputElement>('#upload')
  let request: string = crypto.randomUUID()
  const editor = monaco.editor.create(el('#editor'), {
    automaticLayout: true, minimap: { enabled: false }, fontSize: 14, padding: { top: 14 }, scrollBeyondLastLine: false,
    ariaLabel: 'Solution source code', model: null
  })
  function theme() { monaco.editor.setTheme(document.documentElement.classList.contains('dark') ? 'vs-dark' : 'vs') }
  let snapshot = () => {}
  const timer = monitor && e.config.integrity.history ? setInterval(() => snapshot(), 45000) : undefined
  window.addEventListener('pagehide', saveSnapshot)
  function saveSnapshot() { snapshot() }
  const key = draftKey(me.id, e.id, e.team!.id, pid, 'current')
  const options = Array.from(language.options, option => option.value)
  const stored = localStorage.getItem(key + ':language')
  const previous = options.find(id => localStorage.getItem(draftKey(me.id,e.id,e.team!.id,pid,id)))
  language.value = stored && options.includes(stored) ? stored : previous || language.value
  const legacy = draftKey(me.id,e.id,e.team!.id,pid,language.value)
  const model = monaco.editor.createModel(localStorage.getItem(key) ?? localStorage.getItem(legacy) ?? '', me.languages[language.value].editor)
  editor.setModel(model)
  upload.accept = options.map(id => me.languages[id].extension).join(',')
  let manual = false
  function changeLanguage() {
    request = crypto.randomUUID()
    monaco.editor.setModelLanguage(model, me.languages[language.value].editor)
    el('#java').hidden = language.value !== 'java'
    try {
      localStorage.setItem(key + ':language',language.value)
      localStorage.setItem(key,model.getValue())
    } catch { notify('Could not save draft locally') }
  }
  function detect(text: string, filename?: string) {
    const detected = detectLanguage(text, filename)
    if (!manual && detected && options.includes(detected) && detected !== language.value) {
      language.value = detected
      changeLanguage()
    }
  }
  {
    let changed = false, largest = 0, lastSnapshot = -Infinity
    snapshot = () => {
      if (changed) {
        monitor?.edit(language.value, model.getValue(), largest)
        lastSnapshot = performance.now()
      }
      largest = 0
      changed = false
    }
    model.onDidChangeContent(event => {
      if (monitor && e.config.integrity.history) {
        changed = true
        for (const change of event.changes) largest = Math.max(largest, change.text.length - change.rangeLength)
        if (largest >= e.config.integrity.addition && performance.now() - lastSnapshot > 5000) queueMicrotask(() => { if (!model.isDisposed()) snapshot() })
      }
      request = crypto.randomUUID()
      try { localStorage.setItem(key, model.getValue()) } catch { notify('Could not save draft locally') }
    })
  }
  editor.onDidPaste(event => {
    detect(model.getValueInRange(event.range))
    const c = e.config.integrity
    if (c?.paste || c?.warnings) {
      const size = editor.getModel()?.getValueLengthInRange(event.range) || 0
      if (monitor) monitor.paste(language.value, size)
      else if (e.state === 'live' && c.warnings && size >= c.paste_chars) notify('Large paste. Check the contest rules.')
    }
  })
  language.onchange = () => { snapshot(); manual = true; changeLanguage() }
  upload.onchange = async () => {
    const file = upload.files?.[0]
    if (!file) return
    if (!upload.accept.split(',').some(ext => file.name.toLowerCase().endsWith(ext)) || file.size > 65536) return notify('Choose a ' + upload.accept + ' file up to 64 KiB.')
    const model = editor.getModel()
    if (!editor.getValue() || confirm('Replace your draft?')) {
      const text = await file.text()
      if (model === editor.getModel()) { detect(text,file.name); editor.setValue(text) }
    }
  }
  theme()
  changeLanguage()
  return {
    theme,
    dispose() {
      snapshot()
      clearInterval(timer)
      window.removeEventListener('pagehide', saveSnapshot)
      editor.getModel()?.dispose()
      editor.dispose()
    },
    submission() { snapshot(); return { source: editor.getValue(), language: language.value, problem_id: pid, request_id: request } }
  }
}
