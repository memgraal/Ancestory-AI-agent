import { Proposals } from './Proposals'
import {
  ArrowDownIcon, ArrowUpIcon, BookmarkSimpleIcon, FileImageIcon, BookOpenTextIcon, GitForkIcon,
  InfoIcon, MapPinIcon, UserIcon,
} from '@phosphor-icons/react'
import { useEffect, useRef, type FormEvent } from 'react'
import type { Dialogue, Finding, SelectedSource, Turn, WorkspaceStatus } from '../types'
import { optionalText } from '../text'
import { HypothesisDetails, InlineSource } from './FindingDetails'
import { ErrorState, Skeleton } from './UI'

export function ResearchHeading({ dialogue }: { dialogue: Dialogue }) {
  return <header className="research-heading">
    <div className="eyebrow heading-kicker"><span aria-hidden /> Семейное исследование</div>
    <h1 title={dialogue.title}>{dialogue.title}</h1>
    <p className="heading-context">
      {dialogue.context && <MapPinIcon size={16} aria-hidden />}
      <span className="truncate">{dialogue.context ?? 'Начните с имени, места или примерной даты.'}</span>
    </p>
  </header>
}

export function AnswerSkeleton() {
  return <div className="answer answer-skeleton" role="status" aria-label="Загрузка ответа">
    <div className="answer-label"><Skeleton className="square" /><Skeleton className="short" /></div>
    <div className="answer-card"><p className="answer-summary">Разбираю вопрос и материалы диалога…</p>
      <Skeleton className="medium" /><Skeleton /><Skeleton className="medium" /></div>
  </div>
}

function Question({ text }: { text: string }) {
  return <article className="question">
    <div className="question-text"><p>{text}</p></div>
    <span className="user-mark" aria-label="Ваше сообщение" role="img"><UserIcon size={17} aria-hidden /></span>
  </article>
}

const comparisonLabels = {
  likely_same: 'Скорее всего, один человек',
  different: 'Разные люди',
  insufficient: 'Недостаточно данных',
}

function RecordComparison({ comparison }: { comparison: NonNullable<Finding['comparison']> }) {
  return <section className="record-comparison" aria-label="Сопоставление записей">
    <h3>{comparisonLabels[comparison.status]}</h3>
    <p>{comparison.explanation}</p>
    <ul>{comparison.fields.map((field, index) => <li key={index}>{field}</li>)}</ul>
  </section>
}

function Answer({ turn, demo, sourceId, onSource, onCloseSource, onSave, onAsk, citedTurn, onCitation, onDecide }: {
  citedTurn?: Turn; onCitation: (turnId: string, id: string) => void
  turn: Turn; demo: boolean; sourceId?: string; onSource: (id: string) => void
  onCloseSource: () => void; onSave: (text: string) => void
  onAsk?: (text: string) => void
  onDecide: (proposalId: string, approve: boolean) => Promise<string | null>
}) {
  const { finding } = turn
  const caution = optionalText(finding.caution)
  const activeSource = finding.sources.find(({ id }) => id === sourceId)
  return <article className="answer">
    <div className="answer-label">
      <span className="assistant-mark"><GitForkIcon size={16} weight="bold" aria-hidden /></span>
      <strong>Ancestory</strong>
      {!!finding.agent_steps?.length && <small>{finding.agent_steps.join(' → ')}</small>}
    </div>
    <div className="answer-card">
      {(finding.people.length > 0 || Boolean(finding.hypotheses?.length)) &&
        <span className="hypothesis"><span aria-hidden /> Гипотезы требуют проверки</span>}
      <h2>{finding.title}</h2>
      {finding.search_context && <p className="heading-context">{finding.search_context}</p>}
      <p className="answer-summary">{finding.summary.split(/(\[\d{1,2}\])/).map((text, i) => {
        const source = i % 2 ? citedTurn?.finding.sources[Number(text.slice(1, -1)) - 1] : undefined
        return source && citedTurn ? <button className="citation-link" key={i} title={source.title}
          onClick={() => onCitation(citedTurn.id, source.id)}>{text}</button> : text
      })}</p>
      {finding.archive_catalog_url && <a className="button source-link" href={finding.archive_catalog_url}
        target="_blank" rel="noopener noreferrer">Открыть архивный каталог</a>}
      {finding.comparison && <RecordComparison comparison={finding.comparison} />}
      {finding.link_evidence && (finding.link_evidence.matches.length > 0 || finding.link_evidence.conflicts.length > 0)
        && <div className="link-evidence">
          <div><h4>Совпало</h4>{finding.link_evidence.matches.length
            ? <ul>{finding.link_evidence.matches.map((item) => <li key={item}>{item}</li>)}</ul> : <p>—</p>}</div>
          <div><h4>Противоречит</h4>{finding.link_evidence.conflicts.length
            ? <ul>{finding.link_evidence.conflicts.map((item) => <li key={item}>{item}</li>)}</ul>
            : <p>Противоречий не найдено</p>}</div>
        </div>}
      <HypothesisDetails finding={finding} onSource={onSource} />
      {caution && <p className="caution"><InfoIcon size={17} aria-hidden /><span>{caution}</span></p>}
      {!!finding.unavailable_sources?.length && <p className="caution">
        <InfoIcon size={17} aria-hidden />
        <span>Не удалось проверить: {finding.unavailable_sources.join(', ')}.</span>
      </p>}
      {finding.sources.length > 0 && <footer className="answer-actions">
        <div className="citations">
          {finding.sources.map((source, index) => <button key={source.id} className="citation"
            title={source.title} aria-expanded={source.id === sourceId} onClick={() => onSource(source.id)}>
            <span className="citation-no">{String(index + 1).padStart(2, '0')}</span>
            <span className="truncate">{source.title}</span>
          </button>)}
        </div>
        <button className="icon-button save-button" aria-label="Предложить сохранение заметки"
          title="Сохранить как заметку" onClick={() => onSave(`${demo ? 'Учебные материалы: ' : ''}${finding.summary}`)}>
          <BookmarkSimpleIcon size={18} aria-hidden />
        </button>
      </footer>}
      {activeSource && <InlineSource source={activeSource} demo={demo} onClose={onCloseSource} />}
      {!!finding.checked_sources?.length && <p className="checked-sources">
        Проверено: {finding.checked_sources.join(' · ')}
      </p>}
      {!!finding.links?.length && <details className="guide-links" open={!finding.sources.length}>
        <summary>Где проверить вручную · {finding.links.length}</summary>
        {finding.links.map((link) => <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer">
          <strong>{link.title} ↗</strong><span>{link.detail}</span>
        </a>)}
      </details>}
      {finding.family_note && <button className="text-button save-family" onClick={() => onSave(finding.family_note!)}>
        <BookmarkSimpleIcon size={16} aria-hidden /> В заметки браузера</button>}
      {finding.follow_up && <p className="follow-up">{finding.follow_up}</p>}
      {onAsk && !!finding.actions?.length && <div className="reply-options">{finding.actions.map((action) =>
        <button key={action} className="button" onClick={() => onAsk(action)}>{action}</button>)}</div>}
      <Proposals proposals={finding.proposals ?? []} onDecide={onDecide} />
      {finding.usage && <p className="usage-line">
        {finding.usage.duration_s.toFixed(1)} с · {finding.usage.input_tokens + finding.usage.output_tokens} токенов
        {finding.usage.cost_rub != null && ` · ${finding.usage.reserve ? 'резерв' : '≈'} ${finding.usage.cost_rub.toFixed(2)} ₽`}
      </p>}
    </div>
  </article>
}

export interface Pending { question: string; state: 'loading' | 'error'; message?: string; file?: File }

interface DraftProps {
  draft: string
  setDraft: (text: string) => void
}

export function Conversation({ dialogue, demo, status, pending, selectedSource,
  onAsk, onRetry, onSource, onCloseSource, onSave, draft, setDraft, onScan, onDecide }: DraftProps & {
  demo: boolean; status: WorkspaceStatus
  dialogue: Dialogue; pending?: Pending; selectedSource: SelectedSource | null
  onAsk: (question: string) => void; onRetry: () => void
  onSource: (turnId: string, sourceId: string) => void; onCloseSource: () => void; onSave: (text: string) => void
  onDecide: (turnId: string, proposalId: string, approve: boolean) => Promise<string | null>
  onScan?: (file: File) => void
}) {
  const listRef = useRef<HTMLDivElement>(null)
  const userSubmitted = useRef(false)
  useEffect(() => {
    if (pending?.state === 'loading') userSubmitted.current = true
    if (!userSubmitted.current || !listRef.current) return
    const list = listRef.current
    const answer = list.querySelector('.turn:last-child .answer')
    if (answer) list.scrollTop += answer.getBoundingClientRect().top - list.getBoundingClientRect().top - 12
    else list.scrollTop = list.scrollHeight
  }, [pending, dialogue.turns.length])

  return <div className="conversation">
    <div className="conversation-scroll" ref={listRef}>
      <div className="conversation-inner">
        <ResearchHeading dialogue={dialogue} />
        <div className="notebook-divider"><span className="eyebrow">Диалог</span></div>
        <div className="turns" aria-live="polite">
          {!dialogue.turns.length && !pending && <div className="empty-chat">
            <BookOpenTextIcon size={24} aria-hidden />
            <h2>Что вы знаете о своей семье?</h2>
            <p>{status.public_search ? 'Расскажите своими словами. Хватит фамилии и места, даже если вы не уверены в написании.' :
              'Укажите, кого ищете и что уже знаете.'}</p>
            <div className="suggestions">{status.suggestions.map((question) =>
              <button className="button" key={question} onClick={() => onAsk(question)}>{question}</button>)}</div>
          </div>}
          {dialogue.turns.map((turn) => <div className="turn" key={turn.id}>
            <Question text={turn.question} />
            <Answer turn={turn} demo={demo} sourceId={selectedSource?.turnId === turn.id ? selectedSource.sourceId : undefined}
               citedTurn={turn.finding.sources.length ? turn : turn.finding.evidence_key ?
                 dialogue.turns.find(t => t.finding.evidence_key === turn.finding.evidence_key && t.finding.sources.length) : undefined}
               onCitation={onSource}
              onAsk={!pending && turn === dialogue.turns.at(-1) ? onAsk : undefined}
              onSource={(id) => onSource(turn.id, id)} onCloseSource={onCloseSource} onSave={onSave}
              onDecide={(id, approve) => onDecide(turn.id, id, approve)} />
          </div>)}
          {pending && <div className="turn">
            <Question text={pending.question} />
            {pending.state === 'loading' ? <AnswerSkeleton /> :
              <ErrorState message={pending.message ?? 'Не удалось получить ответ. Запрос не потерян.'} retry={onRetry} />}
          </div>}
        </div>
      </div>
    </div>
    <Composer status={status} draft={draft} setDraft={setDraft} busy={pending?.state === 'loading'} onSubmit={onAsk} onScan={onScan}
      onLatest={() => listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'instant' })} />
  </div>
}

function Composer({ status, busy, onSubmit, onLatest, draft, setDraft, onScan }: DraftProps & {
  status: WorkspaceStatus; busy: boolean; onSubmit: (question: string) => void; onLatest: () => void
  onScan?: (file: File) => void
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (busy || !draft.trim() || draft.length > 1500) return
    onSubmit(draft.trim())
    setDraft('')
  }
  return <footer className="composer-wrap">
    <form className="composer" onSubmit={submit}>
      <label className="sr-only" htmlFor="question">Вопрос об архиве</label>
      <textarea id="question" rows={2} placeholder="Задайте вопрос о вашей семье…" value={draft} maxLength={1500}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault()
            event.currentTarget.form?.requestSubmit()
          }
        }}
        onChange={(event) => setDraft(event.target.value)} />
      <div className="composer-actions">
        {onScan && <>
          <input ref={fileRef} type="file" hidden accept=".jpg,.jpeg,.png,.webp,.pdf" onChange={(event) => {
            const file = event.target.files?.[0]
            if (file) onScan(file)
            event.target.value = ''
          }} />
          <button className="icon-button" type="button" aria-label="Прочитать скан" title="Прочитать скан в Yandex AI Studio (у PDF — первая страница)"
            disabled={busy} onClick={() => fileRef.current?.click()}><FileImageIcon size={18} aria-hidden /></button>
        </>}
        <button className="icon-button" aria-label="К последнему сообщению" title="К последнему сообщению"
          type="button" onClick={onLatest}><ArrowDownIcon size={17} aria-hidden /></button>
        <button className="icon-button send-button" aria-label="Отправить вопрос" disabled={busy || !draft.trim() || draft.length > 1500}>
          <ArrowUpIcon size={18} weight="bold" aria-hidden />
        </button>
      </div>
    </form>
    <p className="composer-caption">{draft.length > 1500 ? 'Сократите вопрос до 1500 символов.' :
      status.mode === 'demo' ? 'Учебные записи не подтверждают реальное родство.' :
        `${status.ai ? 'Диалог, память, источники и сканы обрабатывает Yandex AI Studio. ' : 'Поиск без ИИ. '}
         ${status.public_search ? 'Имя и фамилия для поиска передаются в открытые указатели' + (status.ai ? ' и Яндекс Поиск.' : '.') : ''}`}</p>
  </footer>
}
