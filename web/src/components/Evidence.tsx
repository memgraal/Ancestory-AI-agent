import { ArrowUpRightIcon, FileTextIcon, GitForkIcon } from '@phosphor-icons/react'
import type { Finding, Relative, SelectedSource, Turn } from '../types'
import { FamilyBranch } from './FamilyBranch'
import { FamilyGraph } from './FamilyGraph'
import { Skeleton } from './UI'

export function Evidence({ finding, turns = [], loading, failed, expanded, demo, onSource, onAsk, onRetry,
  relatives = [], onChange, onOpen, persistent }: {
  relatives?: Relative[]; onChange?: (items: Relative[]) => boolean; onOpen?: (source: SelectedSource) => void; persistent?: boolean
  turns?: Turn[]
  finding?: Finding; loading: boolean; failed?: boolean; expanded: boolean
  demo?: boolean
  onSource: (id: string) => void; onAsk: () => void; onRetry?: () => void
}) {
  const trees = turns.filter(({ finding: item }) => item.people.length || item.hypotheses?.length)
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
      </header>
      {loading ? <div className="tree-grid tree-skeleton" aria-label="Загрузка дерева" role="status">
        <div className="generation"><Skeleton /><Skeleton /></div><div className="tree-lines" />
        <div className="generation child"><Skeleton /></div>
      </div> : <>
        {!demo && onChange && onOpen && <FamilyBranch turns={turns} relatives={relatives}
          onChange={onChange} onOpen={onOpen} persistent={!!persistent} />}
        {trees.map((turn) => <details key={turn.id} open={turn === trees.at(-1)}>
          <summary>{turn.finding.title}</summary>
          <FamilyGraph finding={turn.finding} />
        </details>)}
      </>}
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
          <button className="source-row" onClick={() => onSource(source.id)}>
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
