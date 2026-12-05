import { ArrowUpRightIcon, XIcon } from '@phosphor-icons/react'
import { useEffect, useRef } from 'react'
import type { Finding, Source } from '../types'

export function HypothesisDetails({ finding, onSource }: {
  finding: Finding; onSource: (id: string) => void
}) {
  if (!finding.hypotheses?.length) return null
  return <section className="inline-hypotheses" aria-label="Возможные семейные связи">
    <h3>Возможные семейные связи</h3>
    <ul>{finding.hypotheses.map((hint) =>
      <li key={`${hint.relation}-${hint.source_ids.join('-')}`}>
        <p className="eyebrow">{hint.relation === 'siblings' ? 'Возможные братья' : 'Возможный отец и сын'}</p>
        <strong title={`${hint.first} — ${hint.second}`}>{hint.first} — {hint.second}</strong>
        <p>{hint.reason}</p>
        <div className="inline-hypothesis-links">
          {hint.source_ids.map((id) => {
            const index = finding.sources.findIndex((source) => source.id === id)
            if (index < 0) return null
            return <button type="button" className="text-button" key={id}
              title={finding.sources[index].title} onClick={() => onSource(id)}>Источник {index + 1}</button>
          })}
        </div>
      </li>)}
    </ul>
  </section>
}

export function InlineSource({ source, demo, onClose }: {
  source: Source; demo: boolean; onClose: () => void
}) {
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    ref.current?.focus({ preventScroll: true })
    ref.current?.scrollIntoView({ block: 'nearest' })
  }, [source.id])
  return <section className="inline-source source-content" ref={ref} tabIndex={-1}
    aria-label={`Источник: ${source.title}`}>
    <header>
      <h3 title={source.title}>{source.title}</h3>
      <button className="icon-button" aria-label="Свернуть источник" onClick={onClose}><XIcon size={16} aria-hidden /></button>
    </header>
    <p>{source.locator}{demo ? ' · Учебный пример' : ''}</p>
    <blockquote>{source.excerpt}</blockquote>
    <p>{source.evidence}</p>
    {source.url && <a className="button source-link" href={source.url} target="_blank" rel="noopener noreferrer">
      Открыть страницу архива <ArrowUpRightIcon size={15} aria-hidden />
    </a>}
  </section>
}
