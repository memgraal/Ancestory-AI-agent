import { useState } from 'react'
import { CheckIcon, XIcon } from '@phosphor-icons/react'
import type { Proposal } from '../types'

export function Proposals({ proposals, onDecide }: {
  proposals: Proposal[]
  onDecide: (id: string, approve: boolean) => Promise<string | null>
}) {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (!proposals.length) return null
  return <section className="proposals" aria-label="Предложения сохранить в память">
    <p className="proposals-title">Добавить в память о семье? ИИ сможет учитывать это в других чатах.</p>
    {proposals.map((proposal) => <div className="proposal" key={proposal.id}>
      <span>{proposal.summary}</span>
      {proposal.status === 'pending' ? <div className="proposal-actions">
        <button className="button" disabled={busy !== null} onClick={async () => {
          setBusy(proposal.id)
          setError(await onDecide(proposal.id, false))
          setBusy(null)
        }}><XIcon size={15} aria-hidden /> Не сохранять</button>
        <button className="button primary" disabled={busy !== null} onClick={async () => {
          setBusy(proposal.id)
          setError(await onDecide(proposal.id, true))
          setBusy(null)
        }}><CheckIcon size={15} aria-hidden /> Сохранить</button>
      </div> : <span className={`proposal-status ${proposal.status}`}>
        {proposal.status === 'approved' ? 'Сохранено' : 'Не сохранено'}
      </span>}
    </div>)}
    {error && <p className="caution" role="alert">{error}</p>}
  </section>
}
