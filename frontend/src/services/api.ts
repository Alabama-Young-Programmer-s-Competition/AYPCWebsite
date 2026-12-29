import { createClient } from '@supabase/supabase-js'

declare const PUBLIC_SETTINGS: {
  apiUrl: string
  supabaseUrl?: string
  publishableKey?: string
  demo: boolean
}

const settings = PUBLIC_SETTINGS
export const demo = settings.demo
export const auth = !demo && settings.supabaseUrl && settings.publishableKey
  ? createClient(settings.supabaseUrl, settings.publishableKey).auth : null

export async function api<T>(token: string, path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(settings.apiUrl + path, {
      method, headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(20_000)
    })
  } catch (error) {
    if (error instanceof Error && error.name === 'TimeoutError') {
      throw new Error('The AYPC server took too long to respond.')
    }
    throw new Error('Could not reach the AYPC server. Check the connection and deployment URL.')
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw Error(error?.detail || 'Server error ' + response.status)
  }
  if (path.endsWith('/export')) return await response.blob() as T
  return response.json()
}
