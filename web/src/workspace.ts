import type { Finding, Workspace, WorkspaceStatus } from './types'

const storageKey = (mode: WorkspaceStatus['mode']) =>
  mode === 'demo' ? 'ancestory.workspace.v1' : 'ancestory.workspace.archive.v1'

export async function fetchStatus(): Promise<WorkspaceStatus> {
  const response = await fetch('/api/status', { signal: AbortSignal.timeout(6000) })
  if (!response.ok) throw new Error('Локальный API недоступен.')
  return response.json()
}

export function loadWorkspace(status: WorkspaceStatus): Workspace {
  const saved = localStorage.getItem(storageKey(status.mode))
  if (!saved) return {
    activeId: 'first',
    dialogues: [{
      id: 'first',
      title: status.seed ? 'Родители Анны Петровой' : 'Новый диалог',
      context: status.seed ? 'Тульская губерния · 1895–1925' : undefined,
      turns: status.seed ? [status.seed] : [],
    }],
    notes: [],
  }
  const workspace = JSON.parse(saved) as Workspace
  if (!Array.isArray(workspace.dialogues) || !Array.isArray(workspace.notes)
    || !workspace.dialogues.some((dialogue) => dialogue.id === workspace.activeId)) {
    throw new Error('Invalid workspace')
  }
  if (status.seed) {
    return { ...workspace, dialogues: workspace.dialogues.map((dialogue) => ({
      ...dialogue,
      turns: dialogue.turns.map((turn) => turn.id === status.seed?.id ? status.seed : turn),
    })) }
  }
  return workspace
}

export function saveWorkspace(mode: WorkspaceStatus['mode'], workspace: Workspace) {
  localStorage.setItem(storageKey(mode), JSON.stringify(workspace))
}

export function clearWorkspace(mode: WorkspaceStatus['mode']) {
  localStorage.removeItem(storageKey(mode))
}

export async function research(question: string): Promise<Finding> {
  const response = await fetch('/api/research', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
    signal: AbortSignal.timeout(100_000),
  }).catch((error: unknown) => {
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new Error('Время ожидания архива истекло.')
    }
    throw new Error('Не удалось связаться с локальным API.')
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.error === 'string' ? body.error : 'Локальный API недоступен.')
  }
  return response.json()
}
