import { BookmarkSimpleIcon, ChatCenteredTextIcon, GitForkIcon, PlusIcon, TreeStructureIcon } from '@phosphor-icons/react'
import type { Dialogue } from '../types'

interface Props {
  dialogues: Dialogue[]
  activeId: string
  expanded: boolean
  noteCount: number
  demo: boolean
  onNew: () => void
  onSelect: (id: string) => void
  onNotes: () => void
  keepHistory: boolean
  onHistory: () => void
  onTree: () => void
}

export function Brand() {
  return <div className="brand">
    <span className="brand-mark"><GitForkIcon size={20} weight="bold" aria-hidden /></span>
    <span><strong>Ancestory</strong><small>Семейный архив</small></span>
  </div>
}

export function Sidebar({ dialogues, activeId, expanded, noteCount, demo, onNew, onSelect, onNotes, onTree, keepHistory, onHistory }: Props) {
  return <aside className={`sidebar${expanded ? ' expanded' : ''}`} id="workspace-nav">
    <Brand />
    <button className="button new-chat" onClick={onNew}>
      <PlusIcon size={17} aria-hidden /> Новый диалог
    </button>
    <nav className="chat-nav" aria-label="История диалогов">
      <h2 className="eyebrow">История</h2>
      <ul>
        {dialogues.map((dialogue) => <li key={dialogue.id}>
          <button className="history-item" aria-current={dialogue.id === activeId ? 'page' : undefined}
            onClick={() => onSelect(dialogue.id)}>
            <ChatCenteredTextIcon size={17} aria-hidden />
            <span className="truncate" title={dialogue.title}>{dialogue.title}</span>
          </button>
        </li>)}
      </ul>
    </nav>
    <footer className="sidebar-bottom">
      {!demo && <button className="history-item memory-button" onClick={onTree}>
        <TreeStructureIcon size={18} aria-hidden /> Сохранённые связи
      </button>}
      <button className="history-item memory-button" onClick={onNotes}>
        <BookmarkSimpleIcon size={18} aria-hidden /> {demo ? 'Учебные заметки' : 'Память о семье'}
        {noteCount > 0 && <span className="note-count">{noteCount}</span>}
      </button>
      <label className="history-choice">
        <input type="checkbox" checked={keepHistory} onChange={onHistory} /> Хранить чаты на устройстве
      </label>
      <div className="workspace-status"><span aria-hidden /> {demo ? 'Учебное пространство' :
        keepHistory ? 'Диалоги сохранены в браузере' : 'Чаты до перезагрузки'}</div>
    </footer>
  </aside>
}
