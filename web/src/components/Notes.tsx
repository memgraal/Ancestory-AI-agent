import { useState } from 'react'
import { BookmarkSimpleIcon, PencilSimpleIcon, TrashIcon } from '@phosphor-icons/react'
import type { Note, SavedLink } from '../types'

type Editing = { id: string | null; text: string }

export function Notes({ memory, onAdd, onUpdate, onDelete, onDeleteLink, onUse, local }: {
  memory: { facts: Note[]; links: SavedLink[] }
  local: boolean
  onUse: (text: string) => void
  onAdd: (text: string) => Promise<boolean>
  onUpdate: (id: string, text: string) => Promise<boolean>
  onDelete: (id: string) => Promise<boolean>
  onDeleteLink: (id: string) => Promise<boolean>
}) {
  const [edit, setEdit] = useState<Editing | null>(null)
  const [removeId, setRemoveId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const empty = !memory.facts.length && !memory.links.length

  async function act(action: () => Promise<boolean>, done: () => void) {
    setBusy(true)
    try { if (await action()) done() } finally { setBusy(false) }
  }

  return <div className="notes">
    <p className="modal-copy">{local
      ? 'Только в этом браузере. Вставьте заметку в чат, чтобы передать её ассистенту.'
      : 'Сведения хранятся на этом компьютере. ИИ получает их в новых диалогах. Сохраняйте только то, что хотите использовать во всех чатах.'}</p>
    {empty && <div className="empty-panel">
      <BookmarkSimpleIcon size={22} aria-hidden />
      <p>{local ? 'Заметок пока нет.' : 'Добавьте сведения или подтвердите предложение под ответом.'}</p>
    </div>}
    {memory.links.length > 0 && <>
      <h3 className="memory-heading">Подтверждённые связи</h3>
      <ul className="note-list">{memory.links.map((link) => <li key={link.id}>
        <p title={link.locator}>{link.parent} — {link.role.toLowerCase()} — {link.child}</p>
        {removeId === link.id ? <div className="note-controls">
          <span>Удалить?</span>
          <button className="button" onClick={() => setRemoveId(null)}>Отмена</button>
          <button className="button" disabled={busy}
            onClick={() => void act(() => onDeleteLink(link.id), () => setRemoveId(null))}>Удалить</button>
        </div> : <div className="note-controls">
          <button className="icon-button" aria-label="Удалить связь" onClick={() => setRemoveId(link.id)}>
            <TrashIcon size={17} aria-hidden />
          </button>
        </div>}
      </li>)}</ul>
    </>}
    {memory.facts.length > 0 && <h3 className="memory-heading">Сведения о семье</h3>}
    {edit ? <NoteForm text={edit.text} busy={busy} onChange={(text) => setEdit({ ...edit, text })}
      onCancel={() => setEdit(null)} onSubmit={() => void act(
        () => edit.id ? onUpdate(edit.id, edit.text.trim()) : onAdd(edit.text.trim()),
        () => setEdit(null),
      )} /> : <button className="button" onClick={() => {
      setRemoveId(null)
      setEdit({ id: null, text: '' })
    }}>{local ? 'Добавить заметку' : 'Добавить сведения'}</button>}
    <ul className="note-list">{memory.facts.map((fact) => <li key={fact.id}>
      <p title={fact.text}>{fact.text}</p>
      {removeId === fact.id ? <div className="note-controls">
        <span>Удалить?</span>
        <button className="button" onClick={() => setRemoveId(null)}>Отмена</button>
        <button className="button" disabled={busy}
          onClick={() => void act(() => onDelete(fact.id), () => setRemoveId(null))}>Удалить</button>
      </div> : <div className="note-controls">
        <button className="text-button" onClick={() => onUse(fact.text)}>Вставить в чат</button>
        <button className="icon-button" aria-label="Редактировать заметку" onClick={() => {
          setRemoveId(null)
          setEdit({ id: fact.id, text: fact.text })
        }}><PencilSimpleIcon size={17} aria-hidden /></button>
        <button className="icon-button" aria-label="Удалить заметку" onClick={() => {
          setEdit(null)
          setRemoveId(fact.id)
        }}><TrashIcon size={17} aria-hidden /></button>
      </div>}
    </li>)}</ul>
  </div>
}

function NoteForm({ text, busy, onChange, onSubmit, onCancel }: {
  text: string; busy: boolean; onChange: (text: string) => void; onSubmit: () => void; onCancel: () => void
}) {
  return <form className="note-form" onSubmit={(event) => {
    event.preventDefault()
    if (text.trim()) onSubmit()
  }}>
    <label htmlFor="note-text">Текст</label>
    <textarea id="note-text" rows={4} maxLength={1500} value={text}
      onChange={(event) => onChange(event.target.value)} />
    <div className="modal-actions">
      <button className="button" type="button" onClick={onCancel}>Отмена</button>
      <button className="button primary" disabled={busy || !text.trim()}>Сохранить</button>
    </div>
  </form>
}
