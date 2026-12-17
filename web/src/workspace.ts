import type { Finding, Relative, Turn, Workspace, WorkspaceStatus } from './types'

const storageKey = (mode: WorkspaceStatus['mode']) =>
  mode === 'demo' ? 'ancestory.workspace.v1' : 'ancestory.workspace.archive.v1'

export async function fetchStatus(): Promise<WorkspaceStatus> {
  const response = await fetch('/api/status', { signal: AbortSignal.timeout(6000) })
  if (!response.ok) throw new Error('Локальный API недоступен.')
  return response.json()
}

export function loadWorkspace(status: WorkspaceStatus): Workspace {
  const saved = localStorage.getItem(storageKey(status.mode))
  const initial: Workspace = {
    activeId: 'first',
    dialogues: [{
      id: 'first',
      title: status.seed ? 'Родители Анны Петровой' : 'Новый диалог',
      context: status.seed ? 'Тульская губерния · 1895–1925' : undefined,
      turns: status.seed ? [status.seed] : [],
    }],
    notes: [], keepHistory: false,
  }
  if (!saved) return initial
  const workspace = JSON.parse(saved) as Workspace
  if (workspace.keepHistory === false && Array.isArray(workspace.notes)) return { ...initial, notes: workspace.notes }
  if (!Array.isArray(workspace.dialogues) || !Array.isArray(workspace.notes)
    || !workspace.dialogues.some((dialogue) => dialogue.id === workspace.activeId)) {
    throw new Error('Invalid workspace')
  }
  return { ...workspace, keepHistory: true, dialogues: workspace.dialogues.map((dialogue) => ({
    ...dialogue,
    turns: dialogue.turns.map((turn) => {
      if (turn.id === status.seed?.id) return status.seed
      // Older versions could attach unrelated Memorial hypotheses to an empty result.
      if (turn.finding.title === 'Подходящих записей нет' && turn.finding.hypotheses?.length) {
        return { ...turn, finding: { ...turn.finding, hypotheses: [], sources: [], caution: null } }
      }
      return turn
    }),
  })) }
}

export function saveWorkspace(mode: WorkspaceStatus['mode'], workspace: Workspace) {
  const saved = workspace.keepHistory ? workspace : { notes: workspace.notes, keepHistory: false }
  localStorage.setItem(storageKey(mode), JSON.stringify(saved))
}

export function clearWorkspace(mode: WorkspaceStatus['mode']) {
  localStorage.removeItem(storageKey(mode))
}

function archiveQuestion(text: string) {
  const choice = text.trim().replace(/[.!?]+$/, '').trim().toLowerCase()
  if (choice === 'мама' || choice === 'мать' || choice === 'материнская линия') return 'по маме'
  if (choice === 'папа' || choice === 'отец' || choice === 'отцовская линия') return 'по папе'
  return text
}

export async function research(question: string, turns: Turn[], relatives: Relative[] = []): Promise<Finding> {
  const tree = relatives.map(r => `${r.name} — ${r.relation}; для: ${
    relatives.find(person => person.id === r.relativeTo)?.name ?? 'меня'}`).join('\n').slice(0, 1500)
  const history = turns.map((turn) => {
    const source_ids = turn.finding.sources.map(({ id }) => id).slice(0, 8)
    return {
      question: turn.finding.scan ? 'Загружен скан' : archiveQuestion(turn.question).slice(0, 1500),
      scan_text: turn.finding.scan ? turn.finding.summary.slice(0, 8000) : undefined,
      archive_summary: turn.finding.scan ? undefined :
        [turn.finding.summary, turn.finding.follow_up].filter(Boolean).join('\n').slice(0, 900),
      search_context: turn.finding.search_context?.slice(0, 400),
      evidence_key: turn.finding.evidence_key,
      excerpts: turn.finding.sources.slice(0, 8).map(s => `${s.title} · ${s.locator}\n${s.excerpt}`.slice(0, 620)),
      source_ids,
    }
  })
  const response = await fetch('/api/research', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question: archiveQuestion(question), history, tree }),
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
