import { ArrowClockwiseIcon, XIcon } from '@phosphor-icons/react'
import { useEffect, useRef, type ReactNode } from 'react'

export function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return <div className="error-state" role="alert">
    <p>{message}</p>
    <button className="button" onClick={retry}><ArrowClockwiseIcon size={16} aria-hidden /> Повторить</button>
  </div>
}

export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => { dialog?.close() }
  }, [])
  return <dialog ref={ref} className="modal" aria-labelledby="modal-title"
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
