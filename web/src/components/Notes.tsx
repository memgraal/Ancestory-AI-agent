import { useState } from 'react'
import { BookmarkSimpleIcon, PencilSimpleIcon, TrashIcon } from '@phosphor-icons/react'
import type { Note } from '../types'

export function Notes({ notes, onUpdate, onUse }: {
  notes: Note[]; onUpdate: (notes: Note[]) => boolean; onUse: (text: string) => void
}) {
  const [edit, setEdit] = useState<Note | null>(null)
  const [removeId, setRemoveId] = useState<string | null>(null)
  return <div className="notes">
    {notes.length ? <p className="modal-copy">Заметки хранятся в этом браузере. Вставьте нужную в чат и проверьте текст перед отправкой.</p>
      : <div className="empty-panel">
        <BookmarkSimpleIcon size={22} aria-hidden />
        <p>Заметок пока нет. Их можно добавить здесь или сохранить гипотезу из ответа.</p>
      </div>}
    {edit ? <NoteForm note={edit} onChange={setEdit} onCancel={() => setEdit(null)} onSubmit={() => {
      const updated = { ...edit, text: edit.text.trim() }
      const next = notes.some(({ id }) => id === edit.id)
        ? notes.map((note) => note.id === edit.id ? updated : note)
        : [...notes, updated]
      if (onUpdate(next)) setEdit(null)
    }} /> : <button className="button" onClick={() => {
      setRemoveId(null)
      setEdit({ id: crypto.randomUUID(), text: '' })
    }}>Добавить заметку</button>}
    <ul className="note-list">{notes.map((note) => <li key={note.id}>
      <p title={note.text}>{note.text}</p>
      {removeId === note.id ? <div className="note-controls">
        <span>Удалить?</span>
        <button className="button" onClick={() => setRemoveId(null)}>Отмена</button>
        <button className="button" onClick={() => {
          if (onUpdate(notes.filter(({ id }) => id !== note.id))) setRemoveId(null)
        }}>Удалить</button>
      </div> : <div className="note-controls">
        <button className="text-button" onClick={() => onUse(note.text)}>Вставить в чат</button>
        <button className="icon-button" aria-label="Редактировать заметку" onClick={() => {
          setRemoveId(null)
          setEdit(note)
        }}><PencilSimpleIcon size={17} aria-hidden /></button>
        <button className="icon-button" aria-label="Удалить заметку" onClick={() => {
          setEdit(null)
          setRemoveId(note.id)
        }}><TrashIcon size={17} aria-hidden /></button>
      </div>}
    </li>)}</ul>
  </div>
}

function NoteForm({ note, onChange, onSubmit, onCancel }: {
  note: Note; onChange: (note: Note) => void; onSubmit: () => void; onCancel: () => void
}) {
  return <form className="note-form" onSubmit={(event) => {
    event.preventDefault()
    if (note.text.trim()) onSubmit()
  }}>
    <label htmlFor="note-text">Текст заметки</label>
    <textarea id="note-text" rows={4} maxLength={1500} value={note.text}
      onChange={(event) => onChange({ ...note, text: event.target.value })} />
    <div className="modal-actions">
      <button className="button" type="button" onClick={onCancel}>Отмена</button>
      <button className="button primary" disabled={!note.text.trim()}>Сохранить</button>
    </div>
  </form>
}
