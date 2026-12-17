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

export interface Usage {
  input_tokens: number
  output_tokens: number
  cost_rub: number | null
  duration_s: number
}

export interface Finding {
  title: string
  summary: string
  unavailable_sources?: string[]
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
  usage?: Usage | null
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
}

export interface Note {
  id: string
  text: string
}

export interface Workspace {
  dialogues: Dialogue[]
  activeId: string
  notes: Note[]
}

export interface WorkspaceStatus {
  mode: 'demo' | 'archive'
  seed: Turn | null
  suggestions: string[]
}
