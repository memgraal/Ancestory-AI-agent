import { useId, useLayoutEffect, useRef, useState } from 'react'
import type { Finding } from '../types'

interface Node { id: string; name: string; years?: string }
interface Edge { from: string; to: string; kind: 'parent' | 'siblings' }
const NODE_W = 116
const NODE_H = 52
const GAP = 24
const PAD = 12

function layout(finding: Finding) {
  const nodes = new Map<string, Node>()
  const edges: Edge[] = []
  for (const hint of finding.hypotheses ?? []) {
    const [from, to] = hint.source_ids
    if (from === to) continue
    nodes.set(from, { id: from, name: hint.first })
    nodes.set(to, { id: to, name: hint.second })
    edges.push({ from, to, kind: hint.relation === 'father' ? 'parent' : 'siblings' })
  }
  const child = finding.people.find(({ role }) => role === 'Дочь' || role === 'Ребёнок')
  if (child) {
    for (const person of finding.people) {
      const id = `person-${person.id}`
      nodes.set(id, { id, name: person.name, years: person.years })
      if (person.role === 'Отец' || person.role === 'Мать') edges.push({ from: id, to: `person-${child.id}`, kind: 'parent' })
    }
  }

  // Sibling hypotheses belong to the same horizontal generation.
  const groups = new Map([...nodes.keys()].map((id) => [id, id]))
  for (const edge of edges.filter(({ kind }) => kind === 'siblings')) {
    const first = groups.get(edge.from)!
    const second = groups.get(edge.to)!
    for (const [id, group] of groups) if (group === second) groups.set(id, first)
  }
  const depths = new Map([...groups.values()].map((group) => [group, 0]))
  for (let pass = 0; pass < nodes.size; pass++) {
    let updated = false
    for (const { from, to, kind } of edges) {
      if (kind !== 'parent') continue
      const first = groups.get(from)!
      const second = groups.get(to)!
      const depth = depths.get(first)! + 1
      if (first !== second && depth > depths.get(second)! && depth < nodes.size) {
        depths.set(second, depth)
        updated = true
      }
    }
    if (!updated) break
  }
  const rows = new Map<number, Node[]>()
  for (const node of nodes.values()) {
    const depth = depths.get(groups.get(node.id)!)!
    rows.set(depth, [...(rows.get(depth) ?? []), node])
  }
  const rowWidth = (count: number) => count * (NODE_W + GAP) - GAP
  const width = Math.max(236, ...[...rows.values()].map((row) => rowWidth(row.length) + PAD * 2))
  const points = new Map<string, { x: number; y: number }>()
  let height = PAD
  const paths: { edge: Edge; d: string }[] = []
  for (const [, row] of [...rows].sort(([a], [b]) => a - b)) {
    const siblings = edges.filter(({ from, kind }) => kind === 'siblings' && row.some(({ id }) => id === from))
    height += siblings.length ? 9 + siblings.length * 9 : 0
    const y = height
    const parents = edges.filter(({ kind, to }) => kind === 'parent' && row.some(({ id }) => id === to))
      .flatMap(({ from }) => points.has(from) ? [points.get(from)!.x + NODE_W / 2] : [])
    const center = parents.length ? parents.reduce((total, x) => total + x, 0) / parents.length : width / 2
    const start = Math.max(PAD, Math.min(center - rowWidth(row.length) / 2, width - PAD - rowWidth(row.length)))
    row.forEach(({ id }, index) => {
      points.set(id, { x: start + index * (NODE_W + GAP), y })
    })
    siblings.forEach((edge, index) => {
      const a = points.get(edge.from)!.x + NODE_W / 2
      const b = points.get(edge.to)!.x + NODE_W / 2
      const rail = y - 9 * (index + 1)
      paths.push({ edge, d: `M ${a} ${y} V ${rail} H ${b} V ${y}` })
    })
    height += NODE_H + 44
  }
  for (const edge of edges.filter(({ kind }) => kind === 'parent')) {
    const a = points.get(edge.from)!
    const b = points.get(edge.to)!
    const from = a.x + NODE_W / 2
    const to = b.x + NODE_W / 2
    const start = a.y + NODE_H
    const end = b.y - 2
    const middle = Math.max(start + 10, (start + end) / 2)
    if (end > start) paths.push({ edge, d: `M ${from} ${start} V ${middle} H ${to} V ${end}` })
  }
  return { nodes, points, paths, width, height: height - 44 + PAD, edges }
}

export function FamilyGraph({ finding }: { finding: Finding }) {
  const marker = useId()
  const { nodes, points, paths, width, height, edges } = layout(finding)
  const viewport = useRef<HTMLDivElement>(null)
  const [available, setAvailable] = useState(0)
  useLayoutEffect(() => {
    const element = viewport.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setAvailable(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  // Shrink a wide tree to the side panel; past 72% the text gets too small, so the panel scrolls instead.
  const scale = available && width > available ? Math.max(0.72, available / width) : 1
  return <figure className="family-graph" aria-label="Схема семейных связей">
    <div ref={viewport} className="family-graph-viewport tree-grid" tabIndex={0} role="region" aria-label="Дерево с прокруткой">
      <div style={{ width: width * scale, height: height * scale, marginInline: 'auto' }}>
      <div className="family-graph-canvas" aria-hidden
        style={{ width, height, transform: scale < 1 ? `scale(${scale})` : undefined, transformOrigin: '0 0' }}>
        <svg width={width} height={height} aria-hidden>
          <defs><marker id={marker} viewBox="0 0 8 8" refX="8" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M 0 0 L 8 4 L 0 8 z" className="family-arrow" />
          </marker></defs>
          {paths.map(({ edge, d }) => <path key={`${edge.from}-${edge.to}-${edge.kind}`} d={d}
            className={`family-edge ${edge.kind}`} markerEnd={edge.kind === 'parent' ? `url(#${marker})` : undefined} />)}
        </svg>
        {[...nodes.values()].map(({ id, name, years }) => <div key={id} className="family-node"
          style={{ left: points.get(id)!.x, top: points.get(id)!.y, width: NODE_W, height: NODE_H }} title={name}>
          <strong>{name}</strong>{years && <small className="truncate">{years}</small>}
        </div>)}
      </div>
      </div>
    </div>
    <figcaption className="family-legend">
      {edges.some(({ kind }) => kind === 'parent') && <span>↓ Родитель → ребёнок</span>}
      {edges.some(({ kind }) => kind === 'siblings') && <span><i aria-hidden /> Возможные братья</span>}
      <span>Связи требуют проверки</span>
      {width > 284 && <span>Схема прокручивается по горизонтали</span>}
    </figcaption>
    <ul className="sr-only">{edges.map(({ from, to, kind }) => <li key={`${from}-${to}-${kind}`}>
      {nodes.get(from)?.name} и {nodes.get(to)?.name}: {kind === 'siblings' ? 'возможные братья' : 'родитель и ребёнок'}
    </li>)}</ul>
  </figure>
}
