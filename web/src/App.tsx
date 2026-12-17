import { FolderOpenIcon, ListIcon, SidebarSimpleIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Evidence } from './components/Evidence'
import { FamilyTree } from './components/FamilyTree'
import { Notes } from './components/Notes'
import { AnswerSkeleton, Conversation, type Pending } from './components/Research'
import { Brand, Sidebar } from './components/Sidebar'
import { ErrorState, Modal, Skeleton } from './components/UI'
import type { Memory, SelectedSource, Workspace, WorkspaceStatus } from './types'
import { addFact, decideProposal, deleteFact, deleteLink, fetchMemory, updateFact, uploadScan } from './memory'
import { clearWorkspace, fetchStatus, loadWorkspace, research, saveWorkspace } from './workspace'

type Overlay = { kind: 'save'; text: string } | { kind: 'notes' } | { kind: 'tree' } | { kind: 'reset' }

export function App() {
  const [workspace, setWorkspace] = useState<Workspace>()
  const [status, setStatus] = useState<WorkspaceStatus>()
  const [loadError, setLoadError] = useState<'api' | 'storage'>()
  const [writeError, setWriteError] = useState(false)
  const [memory, setMemory] = useState<Memory>({ facts: [], links: [] })
  const [memoryError, setMemoryError] = useState<string | null>(null)
  const [pending, setPending] = useState<Record<string, Pending>>({})
  const [overlay, setOverlay] = useState<Overlay | null>(null)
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
      // Older versions kept notes in the browser: move them to the server memory once.
      if (loaded.notes.length) {
        for (const note of loaded.notes) await addFact(note.text)
        loaded.notes = []
        saveWorkspace(remote.mode, loaded)
      }
      current.current = loaded
      setWorkspace(loaded)
      fetchMemory().then(setMemory, (error: Error) => setMemoryError(error.message))
    } catch {
      if (request === latestLoad.current) setLoadError(remote ? 'storage' : 'api')
    }
  }, [])

  useEffect(() => { void reload() }, [reload])

  function commit(change: (previous: Workspace) => Workspace) {
    if (!current.current || !status) return false
    const next = change(current.current)
    try {
      saveWorkspace(status.mode, next)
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
      const finding = await research(question, activeDialogue?.turns ?? [])
      const turn = { id: crypto.randomUUID(), question, finding }
      if (!commit((previous) => ({
        ...previous,
        dialogues: previous.dialogues.map((dialogue) => dialogue.id === id ? {
          ...dialogue,
          title: dialogue.turns.length ? dialogue.title : question.slice(0, 95),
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

  async function changeMemory(action: () => Promise<unknown>) {
    try {
      await action()
      setMemory(await fetchMemory())
      setMemoryError(null)
      return true
    } catch (error) {
      setMemoryError(error instanceof Error ? error.message : 'Память недоступна.')
      return false
    }
  }

  async function scanFile(id: string, file: File) {
    const question = `Скан: ${file.name}`
    setPending((previous) => ({ ...previous, [id]: { question, state: 'loading' } }))
    try {
      const result = await uploadScan(file)
      const finding = {
        title: `Расшифровка скана ${result.filename}`, summary: result.text, people: [], sources: [],
        caution: result.blocked ? null : 'Машинное чтение моделью Qwen: сверяйте имена и даты с оригиналом.',
      }
      commit((previous) => ({
        ...previous,
        dialogues: previous.dialogues.map((dialogue) => dialogue.id === id
          ? { ...dialogue, turns: [...dialogue.turns, { id: crypto.randomUUID(), question, finding }] } : dialogue),
      }))
      setPending((previous) => { const next = { ...previous }; delete next[id]; return next })
    } catch (error) {
      setPending((previous) => ({ ...previous, [id]: { question, state: 'error',
        message: error instanceof Error ? error.message : 'Скан не прочитан.' } }))
    }
  }

  async function decide(dialogueId: string, turnId: string, proposalId: string, approve: boolean) {
    try {
      const decided = await decideProposal(proposalId, approve)
      commit((previous) => ({
        ...previous,
        dialogues: previous.dialogues.map((dialogue) => dialogue.id !== dialogueId ? dialogue : {
          ...dialogue,
          turns: dialogue.turns.map((turn) => turn.id !== turnId ? turn : {
            ...turn,
            finding: { ...turn.finding, proposals: (turn.finding.proposals ?? []).map((proposal) =>
              proposal.id === proposalId ? { ...proposal, status: decided.status } : proposal) },
          }),
        }),
      }))
      setMemory(await fetchMemory())
      return null
    } catch (error) {
      return error instanceof Error ? error.message : 'Решение не сохранено.'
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
  const latest = dialogue.turns.at(-1)
  return <div className="workspace">
    <Sidebar dialogues={workspace.dialogues} activeId={dialogue.id} expanded={mobilePanel === 'nav'}
      noteCount={memory.facts.length + memory.links.length} demo={demo} onNew={createDialogue} onNotes={() => setOverlay({ kind: 'notes' })}
      onTree={() => setOverlay({ kind: 'tree' })}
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
        <span className="demo-label"><span aria-hidden /> {demo ? 'Демо' : 'Архив'}</span>
        <button className="icon-button mobile-evidence-toggle" aria-label="Материалы дела" aria-controls="workspace-evidence"
          aria-expanded={mobilePanel === 'evidence'} onClick={() => setMobilePanel(mobilePanel === 'evidence' ? null : 'evidence')}>
          <SidebarSimpleIcon size={19} className="flip-icon" aria-hidden />
        </button>
      </header>
      {writeError && !overlay && <div className="write-error" role="alert">
        Браузер не сохранил изменения. Освободите место или разрешите локальное хранилище и повторите действие.
      </div>}
      <Conversation key={dialogue.id} dialogue={dialogue} demo={demo} suggestions={status.suggestions}
        pending={task} onAsk={(question) => void ask(dialogue.id, question)}
        onRetry={() => task && void ask(dialogue.id, task.question)} selectedSource={selectedSource}
        onSource={toggleSource} onCloseSource={() => setSelectedSource(null)}
        onSave={(text) => setOverlay({ kind: 'save', text })}
        onDecide={(turnId, proposalId, approve) => decide(dialogue.id, turnId, proposalId, approve)}
        onScan={demo ? undefined : (file) => void scanFile(dialogue.id, file)} />
    </main>
    <Evidence finding={latest?.finding} demo={demo} loading={task?.state === 'loading'}
      failed={task?.state === 'error'} onRetry={() => task && void ask(dialogue.id, task.question)}
      expanded={mobilePanel === 'evidence'} onSource={(id) => latest && toggleSource(latest.id, id)}
      onAsk={focusQuestion} />
    {overlay && <Modal title={overlay.kind === 'save' ? 'Запомнить эти сведения?'
      : overlay.kind === 'tree' ? 'Семейное древо' : 'Память о семье'} onClose={closeOverlay}
      wide={overlay.kind === 'tree'}>
      {overlay.kind === 'tree' && <FamilyTree version={memory.links.length}
        onDeleteLink={(id) => changeMemory(() => deleteLink(id))} />}
      {overlay.kind === 'notes' && <Notes memory={memory}
        onAdd={(text) => changeMemory(() => addFact(text))}
        onUpdate={(id, text) => changeMemory(() => updateFact(id, text))}
        onDelete={(id) => changeMemory(() => deleteFact(id))}
        onDeleteLink={(id) => changeMemory(() => deleteLink(id))} />}
      {memoryError && <p className="modal-copy" role="alert">{memoryError}</p>}
      {writeError && <p className="modal-copy" role="alert">Изменения не сохранены. Проверьте доступ к локальному хранилищу и повторите.</p>}
      {overlay.kind === 'save' && <>
        <p className="modal-copy">Агент будет учитывать эти сведения в следующих диалогах. Статус связи не изменится.</p>
        <blockquote>{overlay.text}</blockquote>
        <div className="modal-actions">
          <button className="button" onClick={closeOverlay}>Не сохранять</button>
          <button className="button primary" onClick={() => {
            void changeMemory(() => addFact(overlay.text.slice(0, 1500))).then((saved) => saved && closeOverlay())
          }}>Сохранить</button>
        </div>
      </>}
    </Modal>}
  </div>
}
