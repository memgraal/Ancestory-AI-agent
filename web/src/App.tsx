import { FolderOpenIcon, ListIcon, SidebarSimpleIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Evidence } from './components/Evidence'
import { Notes } from './components/Notes'
import { AnswerSkeleton, Conversation, type Pending } from './components/Research'
import { Brand, Sidebar } from './components/Sidebar'
import { ErrorState, Modal, Skeleton } from './components/UI'
import type { SelectedSource, Workspace, WorkspaceStatus } from './types'
import { clearWorkspace, fetchStatus, loadWorkspace, research, saveWorkspace } from './workspace'

type Overlay = { kind: 'save'; text: string } | { kind: 'notes' } | { kind: 'reset' } | { kind: 'history' }

export function App() {
  const [workspace, setWorkspace] = useState<Workspace>()
  const [status, setStatus] = useState<WorkspaceStatus>()
  const [loadError, setLoadError] = useState<'api' | 'storage'>()
  const [writeError, setWriteError] = useState(false)
  const [pending, setPending] = useState<Record<string, Pending>>({})
  const [overlay, setOverlay] = useState<Overlay | null>(null)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [selectedSource, setSelectedSource] = useState<SelectedSource | null>(null)
  const [mobilePanel, setMobilePanel] = useState<'nav' | 'evidence' | null>(null)
  const current = useRef<Workspace | undefined>(undefined)
  const questionRef = useRef<Set<string>>(new Set())
  const latestLoad = useRef(0)

  const reload = useCallback(async () => {
    const request = ++latestLoad.current
    setLoadError(undefined)
    let remote: WorkspaceStatus | undefined
    try {
      remote = await fetchStatus()
      if (request !== latestLoad.current) return
      setStatus(remote)
      const loaded = loadWorkspace(remote)
      current.current = loaded
      setWorkspace(loaded)
    } catch {
      if (request === latestLoad.current) setLoadError(remote ? 'storage' : 'api')
    }
  }, [])

  useEffect(() => { void reload() }, [reload])

  function commit(change: (previous: Workspace) => Workspace) {
    if (!current.current || !status) return false
    const next = change(current.current)
    try {
      if (next.keepHistory || current.current.keepHistory || next.notes !== current.current.notes) {
        saveWorkspace(status.mode, next)
      }
      current.current = next
      setWorkspace(next)
      setWriteError(false)
      return true
    } catch {
      setWriteError(true)
      return false
    }
  }

  async function ask(id: string, question: string) {
    if (questionRef.current.has(id)) return
    questionRef.current.add(id)
    setPending((previous) => ({ ...previous, [id]: { question, state: 'loading' } }))
    try {
      const activeDialogue = current.current?.dialogues.find((dialogue) => dialogue.id === id)
      const finding = await research(question, activeDialogue?.turns ?? [], activeDialogue?.relatives)
      const turn = { id: crypto.randomUUID(), question, finding }
      if (!commit((previous) => ({
        ...previous,
        dialogues: previous.dialogues.map((dialogue) => dialogue.id === id ? {
          ...dialogue,
          title: dialogue.turns.some((t) => t.finding.search_context) ? dialogue.title :
            finding.search_context || (dialogue.turns.length ? dialogue.title : question.slice(0, 95)),
          turns: [...dialogue.turns, turn],
        } : dialogue),
      }))) throw new Error('Ответ получен, но не сохранён.')
      setPending((previous) => {
        const next = { ...previous }
        delete next[id]
        return next
      })
    } catch (error) {
      const detail = error instanceof Error && error.name === 'Error' ? error.message : ''
      setPending((previous) => ({
        ...previous, [id]: { question, state: 'error',
          message: `${detail || 'Не удалось получить ответ.'} Запрос не потерян.` },
      }))
    } finally {
      questionRef.current.delete(id)
    }
  }

  function createDialogue() {
    const id = crypto.randomUUID()
    if (commit((previous) => ({
      ...previous,
      activeId: id,
      dialogues: [{ id, title: 'Новый диалог', turns: [] }, ...previous.dialogues],
    }))) {
      setMobilePanel(null)
      setSelectedSource(null)
      requestAnimationFrame(() => document.getElementById('question')?.focus())
    }
  }

  const dialogue = workspace?.dialogues.find(({ id }) => id === workspace.activeId)
  const closeOverlay = () => { setOverlay(null); setWriteError(false) }
  const toggleSource = (turnId: string, sourceId: string) => {
    setMobilePanel(null)
    setSelectedSource((current) => current?.turnId === turnId && current.sourceId === sourceId
      ? null : { turnId, sourceId })
  }
  const focusQuestion = () => {
    setMobilePanel(null)
    document.getElementById('question')?.focus()
  }

  if (!workspace || !dialogue || !status) return <>
    {loadError ? <main className="boot-error">
      <Brand />
      <ErrorState message={loadError === 'api' ? 'Локальный API недоступен. Запустите python -m ancestory.web.' :
        'Не удалось открыть локальную историю.'} retry={() => void reload()} />
      {loadError === 'storage' && <button className="button" onClick={() => setOverlay({ kind: 'reset' })}>
        Сбросить локальные данные
      </button>}
    </main> : <div className="workspace boot" aria-busy="true">
      <aside className="sidebar"><Brand /><Skeleton className="boot-button" /><Skeleton className="boot-row" /></aside>
      <main className="research"><div className="topbar"><Skeleton className="medium" /></div>
        <div className="conversation-inner boot-conversation">
          <Skeleton className="short" /><Skeleton className="boot-title" /><Skeleton className="medium" />
          <div className="notebook-divider" /><Skeleton className="boot-question" /><AnswerSkeleton />
        </div>
      </main>
      <Evidence loading expanded={false} onSource={() => {}} onAsk={() => {}} />
    </div>}
    {overlay?.kind === 'reset' && <Modal title="Сбросить локальные данные?" onClose={closeOverlay}>
      <p className="modal-copy">Диалоги и заметки в этом браузере будут удалены.</p>
      {writeError && <p role="alert">Браузер не разрешил удалить данные.</p>}
      <div className="modal-actions">
        <button className="button" onClick={closeOverlay}>Отмена</button>
        <button className="button primary" onClick={() => {
          try { if (status) clearWorkspace(status.mode); closeOverlay(); void reload() }
          catch { setWriteError(true) }
        }}>Сбросить</button>
      </div>
    </Modal>}
  </>

  const task = pending[dialogue.id]
  const demo = status.mode === 'demo'
  const latest = dialogue.turns.filter(t => t.finding.sources.length).at(-1)
  const setDraft = (value: string) => setDrafts((previous) => ({ ...previous, [dialogue.id]: value }))
  return <div className="workspace">
    <Sidebar dialogues={workspace.dialogues} activeId={dialogue.id} expanded={mobilePanel === 'nav'}
      keepHistory={Boolean(workspace.keepHistory)} onHistory={() => setOverlay({ kind: 'history' })}
      noteCount={workspace.notes.length} demo={demo} onNew={createDialogue} onNotes={() => setOverlay({ kind: 'notes' })}
      onSelect={(id) => {
        if (commit((previous) => ({ ...previous, activeId: id }))) {
          setMobilePanel(null)
          setSelectedSource(null)
        }
      }} />
    <main className="research">
      <header className="topbar">
        <button className="icon-button mobile-nav-toggle" aria-label="История диалогов" aria-controls="workspace-nav"
          aria-expanded={mobilePanel === 'nav'} onClick={() => setMobilePanel(mobilePanel === 'nav' ? null : 'nav')}>
          <ListIcon size={20} aria-hidden />
        </button>
        <div className="breadcrumb">
          <FolderOpenIcon size={17} aria-hidden /><span className="breadcrumb-parent">Исследования</span>
          <span className="breadcrumb-slash" aria-hidden>/</span><strong className="truncate" title={dialogue.title}>{dialogue.title}</strong>
        </div>
        <button className="text-button" onClick={() => setOverlay({ kind: 'notes' })}>Заметки</button>
        <span className="demo-label"><span aria-hidden /> {demo ? 'Демо' : status.ai ? 'Архив + ИИ' : 'Архив'}</span>
        <button className="icon-button mobile-evidence-toggle" aria-label="Материалы дела" aria-controls="workspace-evidence"
          aria-expanded={mobilePanel === 'evidence'} onClick={() => setMobilePanel(mobilePanel === 'evidence' ? null : 'evidence')}>
          <SidebarSimpleIcon size={19} className="flip-icon" aria-hidden />
        </button>
      </header>
      {writeError && !overlay && <div className="write-error" role="alert">
        Браузер не сохранил изменения. Освободите место или разрешите локальное хранилище и повторите действие.
      </div>}
      <Conversation key={dialogue.id} dialogue={dialogue} demo={demo} status={status}
        draft={drafts[dialogue.id] ?? ''} setDraft={setDraft}
        pending={task} onAsk={(question) => void ask(dialogue.id, question)}
        onRetry={() => task && void ask(dialogue.id, task.question)} selectedSource={selectedSource}
        onSource={toggleSource} onCloseSource={() => setSelectedSource(null)}
        onSave={(text) => setOverlay({ kind: 'save', text })} />
    </main>
    <Evidence key={dialogue.id} finding={latest?.finding} turns={dialogue.turns} demo={demo} loading={task?.state === 'loading' && !latest && !dialogue.relatives?.length}
      relatives={dialogue.relatives} persistent={workspace.keepHistory}
      onOpen={({ turnId, sourceId }) => toggleSource(turnId, sourceId)}
      onChange={relatives => commit(previous => ({ ...previous, dialogues: previous.dialogues.map(d =>
        d.id === dialogue.id ? { ...d, relatives } : d) }))}
      failed={task?.state === 'error'} onRetry={() => task && void ask(dialogue.id, task.question)}
      expanded={mobilePanel === 'evidence'} onSource={(id) => latest && toggleSource(latest.id, id)}
      onAsk={focusQuestion} />
    {overlay && <Modal title={overlay.kind === 'save' ? 'Сохранить заметку?' : overlay.kind === 'history' ?
        (workspace.keepHistory ? 'Отключить хранение чатов?' : 'Хранить чаты на устройстве?') : 'Семейные заметки'} onClose={closeOverlay}>
      {overlay.kind === 'history' && <>
        <p className="modal-copy">{workspace.keepHistory ?
          'Сохранённые диалоги будут удалены из памяти браузера. До перезагрузки они останутся на экране. Заметки сохранятся.' :
          'Текущие и новые вопросы, ответы, деревья и источники сохранятся в этом браузере после перезапуска. Это можно отключить в боковом меню.'}</p>
        <div className="modal-actions">
          <button className="button" onClick={closeOverlay}>Отмена</button>
          <button className="button primary" onClick={() => {
            if (commit((previous) => ({ ...previous, keepHistory: !previous.keepHistory }))) closeOverlay()
          }}>{workspace.keepHistory ? 'Отключить и удалить' : 'Сохранять'}</button>
        </div>
      </>}
      {overlay.kind === 'notes' && <Notes notes={workspace.notes} onUpdate={(notes) => commit((previous) => ({ ...previous, notes }))}
        onUse={(text) => {
          setDraft([drafts[dialogue.id], text].filter(Boolean).join('\n'))
          closeOverlay()
          setMobilePanel(null)
          requestAnimationFrame(focusQuestion)
        }} />}
      {writeError && <p className="modal-copy" role="alert">Изменения не сохранены. Проверьте доступ к локальному хранилищу и повторите.</p>}
      {overlay.kind === 'save' && <>
        <p className="modal-copy">Заметка будет доступна в других диалогах на этом устройстве. Статус связи не изменится.</p>
        <blockquote>{overlay.text}</blockquote>
        <div className="modal-actions">
          <button className="button" onClick={closeOverlay}>Не сохранять</button>
          <button className="button primary" onClick={() => {
            const note = { id: crypto.randomUUID(), text: overlay.text }
            if (commit((previous) => ({ ...previous, notes: [note, ...previous.notes] }))) closeOverlay()
          }}>Сохранить</button>
        </div>
      </>}
    </Modal>}
  </div>
}
