import { useState } from 'react'
import { PencilSimpleIcon, PlusIcon } from '@phosphor-icons/react'
import type { Relative, SelectedSource, Turn } from '../types'
import { Modal } from './UI'

const roles = ['Отец', 'Мать', 'Дед', 'Бабушка', 'Прадед', 'Прабабушка', 'Брат', 'Сестра', 'Сын', 'Дочь', 'Супруг', 'Супруга', 'Родственник']

function candidates(turns: Turn[]) {
  const found = new Map<string, SelectedSource>()
  for (const turn of [...turns].reverse()) {
    for (const source of turn.finding.sources) {
      const names = source.id.startsWith('cartea-')
        ? source.excerpt.split('\n').map(line => line.split(',')[0])
        : /^(memorial-|openlist-)/.test(source.id) ? [source.title] : []
      for (let name of names) {
        const year = source.excerpt.match(/Дата рождения\/Возраст: [^\n]*?(\d{4})/)?.[1]
        if (year) name += ` (${year})`
        if (name && !found.has(name)) found.set(name, { turnId: turn.id, sourceId: source.id })
      }
    }
  }
  return [...found.entries()]
}

export function FamilyBranch({ turns, relatives, onChange, onOpen, persistent }: {
  turns: Turn[]; relatives: Relative[]; onChange: (items: Relative[]) => boolean
  onOpen: (source: SelectedSource) => void; persistent: boolean
}) {
  const [edit, setEdit] = useState<Relative>()
  const [removing, setRemoving] = useState(false)
  const [all, setAll] = useState(false)
  const reported = turns.filter(t => t.finding.reported_relative).at(-1)?.finding.reported_relative
  const suggestions = candidates(turns).filter(([name]) => !relatives.some(r => r.name === name))
  function add(name = '', record?: SelectedSource) {
    const role = roles.find(r => name.toLowerCase().startsWith(r.toLowerCase() + ' '))
    setEdit({ id: crypto.randomUUID(), name: role ? name.slice(role.length + 1) : name,
      relation: role ?? '', relativeTo: '', record })
  }
  function close() { setEdit(undefined); setRemoving(false) }
  const existing = relatives.some(item => item.id === edit?.id)
  const children = relatives.some(item => item.relativeTo === edit?.id)
  function branch(id: string) {
    const items = relatives.filter(r => r.relativeTo === id)
    if (!items.length) return null
    return <ul>{items.map(person => <li key={person.id}>
      <button className="branch-node" onClick={() => setEdit(person)} title="Изменить связь">
        <small>{person.relation}</small><strong>{person.name}</strong><PencilSimpleIcon size={12} />
      </button>
      {person.record && <button className="text-button" onClick={() => onOpen(person.record!)}>Источник ↗</button>}
      {branch(person.id)}
    </li>)}</ul>
  }
  return <>
    <div className="branch tree-grid">
      <strong className="branch-self">Вы</strong>
      {branch('')}
      {reported && !relatives.some(r => reported.toLowerCase().startsWith(`${r.relation} ${r.name}`.toLowerCase())) &&
        <button className="branch-node suggested" onClick={() => add(reported)}>
          <small>Из разговора · уточнить</small><strong>{reported}</strong><PlusIcon size={14} />
        </button>}
      <button className="text-button" onClick={() => add()}><PlusIcon size={14} /> Добавить родственника</button>
    </div>
    {!!suggestions.length && <div className="branch-candidates">
      <strong>Из архивов · родство не проверено</strong>
      {suggestions.slice(0, all ? undefined : 3).map(([name, record]) => <div key={name}>
        <button onClick={() => onOpen(record)} title="Открыть источник">{name}</button>
        <button className="icon-button" aria-label={`Добавить в дерево: ${name}`} onClick={() => add(name, record)}>
          <PlusIcon size={15} /></button>
      </div>)}
      {suggestions.length > 3 && <button className="text-button" onClick={() => setAll(!all)}>
        {all ? 'Свернуть' : `Все кандидаты (${suggestions.length})`}</button>}
    </div>}
    {edit && <Modal title={existing ? 'Изменить связь' : 'Добавить в дерево'} onClose={close}>
      <form className="note-form relative-form" onSubmit={event => {
        event.preventDefault()
        if (!edit.name.trim() || !edit.relation) return
        const person = { ...edit, name: edit.name.trim() }
        if (onChange(existing ? relatives.map(r => r.id === person.id ? person : r) : [...relatives, person])) close()
      }}>
        <label>Имя и годы жизни<input required autoFocus maxLength={140} value={edit.name}
          onChange={event => setEdit({ ...edit, name: event.target.value })} /></label>
        <label>Кем приходится<select required value={edit.relation}
          onChange={event => setEdit({ ...edit, relation: event.target.value })}>
          <option value="">Выберите связь</option>
          {roles.map(role => <option key={role}>{role}</option>)}
        </select></label>
        <label>Кому<select value={edit.relativeTo} onChange={event => setEdit({ ...edit, relativeTo: event.target.value })}>
          <option value="">Мне</option>
          {relatives.slice(0, existing ? relatives.findIndex(r => r.id === edit.id) : undefined)
            .map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select></label>
        <p className="modal-copy">Связь с ваших слов. ИИ увидит её при следующем сообщении. {persistent ? 'Сохранится вместе с чатом на устройстве.' :
          'До перезагрузки страницы. Для сохранения включите историю чатов.'}</p>
        {children && <p className="modal-copy">Перед удалением перенесите или удалите связанные ветки.</p>}
        <div className="modal-actions">
          {existing && !children && <button type="button" className="button" onClick={() => {
            if (!removing) setRemoving(true)
            else if (onChange(relatives.filter(r => r.id !== edit.id))) close()
          }}>{removing ? 'Подтвердить удаление' : 'Удалить'}</button>}
          <button type="button" className="button" onClick={close}>Отмена</button>
          <button className="button primary" disabled={!edit.name.trim() || !edit.relation}>Сохранить связь</button>
        </div>
      </form>
    </Modal>}
  </>
}
