import * as monaco from 'monaco-editor/esm/vs/editor/editor.api'
import 'monaco-editor/esm/vs/basic-languages/python/python.contribution'
import 'monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution'
import 'monaco-editor/esm/vs/basic-languages/java/java.contribution'
import type { View } from '../types'
import { draftKey } from '../services/utils'
import { el } from './ui'

Object.assign(self, { MonacoEnvironment: { getWorker: () => new Worker('/worker.js', { type: 'module' }) } })

export function mount(w: View, notify: (msg: string) => void) {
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
  function changeLanguage() {
    editor.getModel()?.dispose()
    const lang = me.languages[language.value]
    const key = draftKey(me.id, e.id, e.team!.id, pid, language.value)
    const model = monaco.editor.createModel(localStorage.getItem(key) || '', lang.editor)
    editor.setModel(model)
    request = crypto.randomUUID()
    upload.accept = lang.extension
    el('#java').hidden = language.value !== 'java'
    model.onDidChangeContent(() => {
      request = crypto.randomUUID()
      try { localStorage.setItem(key, model.getValue()) } catch { notify('Could not save draft locally') }
    })
  }
  language.onchange = changeLanguage
  upload.onchange = async () => {
    const file = upload.files?.[0]
    if (!file) return
    if (!file.name.endsWith(upload.accept) || file.size > 65536) return notify('Choose a ' + upload.accept + ' file up to 64 KiB.')
    const model = editor.getModel()
    if (!editor.getValue() || confirm('Replace your draft?')) {
      const text = await file.text()
      if (model === editor.getModel()) editor.setValue(text)
    }
  }
  theme()
  changeLanguage()
  return {
    theme,
    dispose() { editor.getModel()?.dispose(); editor.dispose() },
    submission() { return { source: editor.getValue(), language: language.value, problem_id: pid, request_id: request } }
  }
}
