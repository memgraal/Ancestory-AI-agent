import type { Memory, Proposal, Tree, Usage } from './types'

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
    signal: AbortSignal.timeout(10_000),
  }).catch(() => { throw new Error('Не удалось связаться с локальным API.') })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.error === 'string' ? body.error : 'Память недоступна.')
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const fetchMemory = () => call<Memory>('/api/memory')

export const addFact = (text: string) =>
  call('/api/memory/facts', { method: 'POST', body: JSON.stringify({ text }) })

export const updateFact = (id: string, text: string) =>
  call(`/api/memory/facts/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify({ text }) })

export const deleteFact = (id: string) =>
  call(`/api/memory/facts/${encodeURIComponent(id)}`, { method: 'DELETE' })

export const deleteLink = (id: string) =>
  call(`/api/memory/links/${encodeURIComponent(id)}`, { method: 'DELETE' })

export const decideProposal = (id: string, approve: boolean) =>
  call<Proposal>(`/api/actions/${encodeURIComponent(id)}`, { method: 'POST', body: JSON.stringify({ approve }) })

export const fetchTree = () => call<Tree>('/api/tree')

export async function uploadScan(file: File): Promise<{ filename: string; text: string; blocked: boolean; usage: Usage }> {
  const body = new FormData()
  body.append('file', file)
  const response = await fetch('/api/scan', { method: 'POST', body, signal: AbortSignal.timeout(190_000) })
    .catch(() => { throw new Error('Не удалось связаться с локальным API.') })
  const result = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof result?.error === 'string' ? result.error : 'Скан не прочитан.')
  return result
}
