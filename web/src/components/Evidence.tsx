import { ArrowUpRightIcon, CornersOutIcon, FileTextIcon, GitForkIcon } from '@phosphor-icons/react'
import type { Finding, Person, Source } from '../types'
import { optionalText } from '../text'
import { Skeleton } from './UI'

function PersonCard({ person }: { person: Person }) {
  return <div className={`person-card${isChild(person) ? ' person-root' : ''}`}>
    <span className="person-role">{person.role}</span>
    <strong className="truncate" title={person.name}>{person.name}</strong>
    {person.years && <small className="truncate">{person.years}</small>}
  </div>
}

const isChild = (person: Person) => person.role === 'Дочь' || person.role === 'Ребёнок'

export function Tree({ people }: { people: Person[] }) {
  const parents = people.filter((person) => !isChild(person))
  const child = people.find(isChild)
  return <div className="tree-grid" aria-label="Гипотеза о родителях">
    <div className={`generation${parents.length === 1 ? ' child' : ''}`}>{parents.map((person) => <PersonCard key={person.id} person={person} />)}</div>
    <div className={`tree-lines${parents.length === 1 ? ' single' : ''}`} aria-hidden><span /></div>
    {child && <div className="generation child"><PersonCard person={child} /></div>}
  </div>
}

export function TreeContent({ finding }: { finding: Finding }) {
  const caution = optionalText(finding.caution)
  return <>
    {finding.people.length > 0 && <Tree people={finding.people} />}
    <HypothesisTree finding={finding} detailed />
    <p className="tree-legend"><span aria-hidden /> Связь требует проверки</p>
    {caution && <p className="modal-copy">{caution}</p>}
  </>
}

function HypothesisTree({ finding, detailed = false }: { finding: Finding; detailed?: boolean }) {
  const hints = finding.hypotheses ?? []
  if (!hints.length) return null
  return <section className="hypothesis-tree" aria-label="Неподтверждённые семейные связи">
    <h4>Возможные связи</h4>
    <ul>{hints.slice(0, detailed ? hints.length : 3).map((hint) =>
      <li key={`${hint.relation}-${hint.source_ids.join('-')}`}>
        <div className="hypothesis-pair">
          <strong title={hint.first}>{hint.first}</strong>
          <span>{hint.relation === 'siblings' ? 'Возможные братья' : 'Возможный отец → сын'}</span>
          <strong title={hint.second}>{hint.second}</strong>
        </div>
        {detailed && <>
          <p>{hint.reason}</p>
          <div className="hypothesis-sources">{hint.source_ids.map((id) => {
            const source = finding.sources.find((item) => item.id === id)
            return source?.url && <a key={id} href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a>
          })}</div>
        </>}
      </li>)}
    </ul>
  </section>
}

export function SourceContent({ source, demo }: { source: Source; demo: boolean }) {
  return <div className="source-content">
    <p className="source-locator">{source.locator}{demo ? ' · Учебный пример' : ''}</p>
    <h3>Фрагмент записи</h3>
    <blockquote>{source.excerpt}</blockquote>
    <h3>Что подтверждает запись</h3>
    <p>{source.evidence}</p>
    {source.url && <a className="button source-link" href={source.url} target="_blank" rel="noopener noreferrer">
      Открыть страницу архива <ArrowUpRightIcon size={15} aria-hidden />
    </a>}
  </div>
}

export function Evidence({ finding, loading, failed, expanded, demo, onTree, onSource, onAsk, onRetry }: {
  finding?: Finding; loading: boolean; failed?: boolean; expanded: boolean
  demo?: boolean
  onTree: (finding: Finding) => void; onSource: (source: Source) => void; onAsk: () => void; onRetry?: () => void
}) {
  const people = finding?.people ?? []
  const hasTree = people.length > 0 || Boolean(finding?.hypotheses?.length)
  const sources = finding?.sources ?? []
  return <aside className={`evidence${expanded ? ' expanded' : ''}`} id="workspace-evidence"
    aria-labelledby="evidence-title" aria-busy={loading}>
    <div className="evidence-heading">
      <p className="eyebrow"><span aria-hidden /> Материалы</p>
      <h2 id="evidence-title">По делу</h2>
    </div>
    {failed && <div className="empty-panel" role="status">
      <p>{finding ? 'Новые материалы не загрузились. Ниже — последнее успешное исследование.' : 'Материалы не загрузились.'}</p>
      <button className="text-button" onClick={onRetry}>Повторить</button>
    </div>}
    <section className="evidence-section">
      <header className="section-header">
        <h3><GitForkIcon size={18} aria-hidden /> Семейное дерево</h3>
        {!loading && finding && hasTree && <button className="icon-button" aria-label="Увеличить дерево"
          title="Увеличить дерево" onClick={() => onTree(finding)}><CornersOutIcon size={17} aria-hidden /></button>}
      </header>
      {loading ? <div className="tree-grid tree-skeleton" aria-label="Загрузка дерева" role="status">
        <div className="generation"><Skeleton /><Skeleton /></div><div className="tree-lines" />
        <div className="generation child"><Skeleton /></div>
      </div> : finding && hasTree ? <>
        {people.length > 0 && <Tree people={people} />}
        <HypothesisTree finding={finding} />
        <p className="tree-legend"><span aria-hidden /> Связь требует проверки</p>
      </> : <div className="empty-panel">
        <p>Пока нет связей для дерева.</p>
        <button className="text-button" onClick={onAsk}>Задать вопрос <ArrowUpRightIcon size={13} aria-hidden /></button>
      </div>}
    </section>
    <section className="evidence-section source-section">
      <header className="section-header">
        <h3><FileTextIcon size={18} aria-hidden /> Источники</h3>
        {!loading && <span className="source-count" aria-label={`${sources.length} источников`}>{String(sources.length).padStart(2, '0')}</span>}
      </header>
      {loading ? <div className="source-list" role="status" aria-label="Загрузка источников">
        <Skeleton className="source-placeholder" /><Skeleton className="source-placeholder" />
      </div> : sources.length ? <ol className="source-list">
        {sources.map((source, index) => <li key={source.id}>
          <button className="source-row" onClick={() => onSource(source)}>
            <span className="source-number">{String(index + 1).padStart(2, '0')}</span>
            <span className="source-info"><strong className="truncate" title={source.title}>{source.title}</strong>
              <small className="truncate">{source.locator}</small></span>
            <ArrowUpRightIcon size={16} aria-hidden />
          </button>
        </li>)}
      </ol> : <div className="empty-panel">
        <p>Здесь появятся записи, на которые ссылается ответ.</p>
        <button className="text-button" onClick={onAsk}>Задать вопрос <ArrowUpRightIcon size={13} aria-hidden /></button>
      </div>}
    </section>
    {demo && sources.length > 0 && !loading && <p className="evidence-footnote">Учебные фрагменты, не сканы архива.</p>}
  </aside>
}
