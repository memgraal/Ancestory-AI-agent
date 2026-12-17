import { ArrowClockwiseIcon, XIcon } from '@phosphor-icons/react'
import { useEffect, useRef, type MouseEvent, type ReactNode } from 'react'

export function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return <div className="error-state" role="alert">
    <p>{message}</p>
    <button className="button" onClick={retry}><ArrowClockwiseIcon size={16} aria-hidden /> Повторить</button>
  </div>
}

function clickedBackdrop(event: MouseEvent<HTMLDialogElement>) {
  if (event.target !== event.currentTarget) return false
  const { left, right, top, bottom } = event.currentTarget.getBoundingClientRect()
  return event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom
}

export function Modal({ title, children, onClose, wide = false }: {
  title: string; children: ReactNode; onClose: () => void; wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const pressedBackdrop = useRef(false)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => { dialog?.close() }
  }, [])
  return <dialog ref={ref} className={wide ? 'modal modal-wide' : 'modal'} aria-labelledby="modal-title"
    onPointerDown={(event) => { pressedBackdrop.current = event.button === 0 && clickedBackdrop(event) }}
    onPointerCancel={() => { pressedBackdrop.current = false }}
    onClick={(event) => {
      const dismiss = pressedBackdrop.current && clickedBackdrop(event)
      pressedBackdrop.current = false
      if (dismiss) onClose()
    }}
    onCancel={(event) => { event.preventDefault(); onClose() }}>
    <header className="modal-header">
      <h2 id="modal-title" title={title}>{title}</h2>
      <button className="icon-button" aria-label="Закрыть" onClick={onClose}><XIcon size={20} aria-hidden /></button>
    </header>
    {children}
  </dialog>
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <span className={`skeleton ${className}`} aria-hidden />
}
