export function detectLanguage(text: string, filename = '') {
  const extensions: Record<string,string> = { py:'python', c:'c', cpp:'cpp', java:'java' }
  const extension = filename.split('.').pop()?.toLowerCase()
  if (extension && extensions[extension]) return extensions[extension]
  if (/\bclass\s+Main\b|System\.out\.|import\s+java\./.test(text)) return 'java'
  if (/std::|using\s+namespace\s+std|#include\s*<(iostream|bits\/stdc\+\+.h|vector)>|\b(cout|cin)\s*[<>]{2}/.test(text)) return 'cpp'
  if (/#include\s*<(stdio|stdlib)\.h>|\b(scanf|printf)\s*\(/.test(text)) return 'c'
  if (/^\s*(def\s+\w+\(|from\s+\w+\s+import|print\s*\(|import\s+\w+\s*$)|\binput\(\)/m.test(text)) return 'python'
}
