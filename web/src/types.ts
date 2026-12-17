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
  reserve?: boolean
  input_tokens: number
  output_tokens: number
  cost_rub: number | null
  duration_s: number
}

export interface Proposal {
  id: string
  kind: 'save_fact' | 'save_link'
  summary: string
  status: 'pending' | 'approved' | 'rejected'
}

export interface Finding {
  title: string
  summary: string
  agent_steps?: string[]
  evidence_key?: string | null
  scan?: boolean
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
  usage?: Usage | null
  proposals?: Proposal[]
  link_evidence?: { matches: string[]; conflicts: string[] } | null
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

export interface Fact {
  id: string
  text: string
  created_at: string
  updated_at: string
}

export interface SavedLink {
  id: string
  child: string
  parent: string
  role: 'Отец' | 'Мать'
  source_ids: string[]
  locator: string
  url?: string | null
  matches: string[]
  conflicts: string[]
  confirmed_at: string
}

export interface Memory {
  facts: Fact[]
  links: SavedLink[]
}

export interface TreeEdge {
  id: string
  parent: string
  child: string
  role: 'Отец' | 'Мать'
  locator: string
  url?: string | null
  source_ids: string[]
  matches: string[]
  conflicts: string[]
}

export interface Tree {
  nodes: { id: string; name: string }[]
  edges: TreeEdge[]
}
