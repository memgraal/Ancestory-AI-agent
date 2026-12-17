import { Proposals } from './Proposals'
import {
  ArrowDownIcon, ArrowUpIcon, BookmarkSimpleIcon, FileImageIcon, BookOpenTextIcon, GitForkIcon,
  InfoIcon, MapPinIcon, UserIcon,
} from '@phosphor-icons/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import type { Dialogue, Finding, SelectedSource, Turn } from '../types'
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
    <div className="answer-card"><Skeleton className="medium" /><Skeleton /><Skeleton /><Skeleton className="medium" /></div>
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

function Answer({ turn, demo, sourceId, onSource, onCloseSource, onSave, onDecide }: {
  turn: Turn; demo: boolean; sourceId?: string; onSource: (id: string) => void
  onCloseSource: () => void; onSave: (text: string) => void
  onDecide: (proposalId: string, approve: boolean) => Promise<string | null>
}) {
  const { finding } = turn
  const caution = optionalText(finding.caution)
  const activeSource = finding.sources.find(({ id }) => id === sourceId)
  return <article className="answer">
    <div className="answer-label">
      <span className="assistant-mark"><GitForkIcon size={16} weight="bold" aria-hidden /></span>
      <strong>Ancestory</strong><span className="answer-divider" /><span>Разбор записей</span>
    </div>
    <div className="answer-card">
      {(finding.people.length > 0 || Boolean(finding.hypotheses?.length)) &&
        <span className="hypothesis"><span aria-hidden /> Гипотезы требуют проверки</span>}
      <h2>{finding.title}</h2>
      {finding.search_context && <p className="heading-context">{finding.search_context}</p>}
      <p className="answer-summary">{finding.summary}</p>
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
      <Proposals proposals={finding.proposals ?? []} onDecide={onDecide} />
      {finding.usage && <p className="usage-line">
        {finding.usage.duration_s.toFixed(1)} с · {finding.usage.input_tokens + finding.usage.output_tokens} токенов
        {finding.usage.cost_rub != null && ` · ≈ ${finding.usage.cost_rub.toFixed(2)} ₽`}
      </p>}
    </div>
  </article>
}

export interface Pending { question: string; state: 'loading' | 'error'; message?: string }

export function Conversation({ dialogue, demo, suggestions, pending, selectedSource,
  onAsk, onRetry, onSource, onCloseSource, onSave, onDecide, onScan }: {
  demo: boolean; suggestions: string[]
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
    listRef.current.scrollTop = listRef.current.scrollHeight
  }, [pending, dialogue.turns.length])

  return <div className="conversation">
    <div className="conversation-scroll" ref={listRef}>
      <div className="conversation-inner">
        <ResearchHeading dialogue={dialogue} />
        <div className="notebook-divider"><span className="eyebrow">Диалог</span></div>
        <div className="turns" aria-live="polite">
          {!dialogue.turns.length && !pending && <div className="empty-chat">
            <BookOpenTextIcon size={24} aria-hidden />
            <h2>С чего начнём?</h2>
            <p>Укажите, кого ищете и что уже знаете{demo ? ', или откройте учебный пример.' : '.'}</p>
            <div className="suggestions">{suggestions.map((question) =>
              <button className="button" key={question} onClick={() => onAsk(question)}>{question}</button>)}</div>
          </div>}
          {dialogue.turns.map((turn) => <div className="turn" key={turn.id}>
            <Question text={turn.question} />
            <Answer turn={turn} demo={demo} sourceId={selectedSource?.turnId === turn.id ? selectedSource.sourceId : undefined}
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
    <Composer demo={demo} busy={pending?.state === 'loading'} onSubmit={onAsk} onScan={onScan}
      onLatest={() => listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'instant' })} />
  </div>
}

function Composer({ demo, busy, onSubmit, onLatest, onScan }: {
  demo: boolean; busy: boolean; onSubmit: (question: string) => void; onLatest: () => void
  onScan?: (file: File) => void
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [draft, setDraft] = useState('')
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (busy || !draft.trim()) return
    onSubmit(draft.trim())
    setDraft('')
  }
  return <footer className="composer-wrap">
    <form className="composer" onSubmit={submit}>
      <label className="sr-only" htmlFor="question">Вопрос об архиве</label>
      <textarea id="question" rows={2} placeholder="Задайте вопрос о вашей семье…" value={draft} maxLength={1500}
        onChange={(event) => setDraft(event.target.value)} />
      <div className="composer-actions">
        {onScan && <>
          <input ref={fileRef} type="file" hidden accept=".jpg,.jpeg,.png,.webp,.pdf" onChange={(event) => {
            const file = event.target.files?.[0]
            if (file) onScan(file)
            event.target.value = ''
          }} />
          <button className="icon-button" type="button" aria-label="Прочитать скан" title="Прочитать скан (VLM)"
            disabled={busy} onClick={() => fileRef.current?.click()}><FileImageIcon size={18} aria-hidden /></button>
        </>}
        <button className="icon-button" aria-label="К последнему сообщению" title="К последнему сообщению"
          type="button" onClick={onLatest}><ArrowDownIcon size={17} aria-hidden /></button>
        <button className="icon-button send-button" aria-label="Отправить вопрос" disabled={busy || !draft.trim()}>
          <ArrowUpIcon size={18} weight="bold" aria-hidden />
        </button>
      </div>
    </form>
    <p className="composer-caption">{demo ? 'Учебные записи не подтверждают реальное родство.' :
      'Вопрос и архивные фрагменты обрабатываются Yandex AI Studio. Не вводите данные живых людей.'}</p>
  </footer>
}
