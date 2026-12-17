export interface Source {
  id: string
  title: string
  locator: string
  excerpt: string
  evidence: string
  url?: string | null
}

export interface Person {
  id: string
  name: string
  role: 'Отец' | 'Мать' | 'Дочь' | 'Ребёнок'
  years: string
}

export interface KinshipHypothesis {
  first: string
  second: string
  relation: 'siblings' | 'father'
  reason: string
  source_ids: [string, string]
}

export interface Finding {
  title: string
  summary: string
  agent_steps?: string[]
  evidence_key?: string | null
  unavailable_sources?: string[]
  checked_sources?: string[]
  links?: { title: string; url: string; detail: string }[]
  actions?: string[]
  follow_up?: string | null
  family_note?: string | null
  reported_relative?: string | null
  hypotheses?: KinshipHypothesis[]
  caution?: string | null
  search_context?: string | null
  archive_catalog_url?: string | null
  comparison?: {
    status: 'likely_same' | 'different' | 'insufficient'
    explanation: string
    fields: string[]
  } | null
  people: Person[]
  sources: Source[]
}

export interface Turn {
  id: string
  question: string
  finding: Finding
}

export interface SelectedSource {
  turnId: string
  sourceId: string
}

export interface Dialogue {
  id: string
  title: string
  context?: string
  turns: Turn[]
  relatives?: Relative[]
}

export interface Relative {
  id: string
  name: string
  relation: string
  relativeTo: string
  record?: SelectedSource
}

export interface Note {
  id: string
  text: string
}

export interface Workspace {
  dialogues: Dialogue[]
  activeId: string
  notes: Note[]
  keepHistory?: boolean
}

export interface WorkspaceStatus {
  mode: 'demo' | 'archive'
  seed: Turn | null
  suggestions: string[]
  public_search?: boolean
  ai?: boolean
}
