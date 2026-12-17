import { useEffect, useState } from 'react'
import { ArrowSquareOutIcon, TreeStructureIcon } from '@phosphor-icons/react'
import type { Tree, TreeEdge } from '../types'
import { fetchTree } from '../memory'

const NODE_W = 150
const NODE_H = 44
const GAP_X = 24
const GAP_Y = 56
const PAD = 16

function layout(tree: Tree) {
  // Ancestors on top: a child's generation is one below its lowest-placed parent.
  const level = new Map(tree.nodes.map(({ id }) => [id, 0]))
  for (let pass = 0; pass < tree.nodes.length; pass++) {
    let changed = false
    for (const { parent, child } of tree.edges) {
      const next = level.get(parent)! + 1
      if (next > level.get(child)! && next < tree.nodes.length) { level.set(child, next); changed = true }
    }
    if (!changed) break
  }
  const rows = new Map<number, string[]>()
  for (const { id } of tree.nodes) rows.set(level.get(id)!, [...(rows.get(level.get(id)!) ?? []), id])
  const widest = Math.max(...[...rows.values()].map((row) => row.length))
  const width = PAD * 2 + widest * NODE_W + (widest - 1) * GAP_X
  const points = new Map<string, { x: number; y: number }>()
  for (const [depth, row] of rows) {
    const rowWidth = row.length * NODE_W + (row.length - 1) * GAP_X
    row.forEach((id, index) => points.set(id, {
      x: (width - rowWidth) / 2 + index * (NODE_W + GAP_X), y: PAD + depth * (NODE_H + GAP_Y),
    }))
  }
  const height = PAD * 2 + rows.size * NODE_H + (rows.size - 1) * GAP_Y
  return { width, height, points }
}

export function FamilyTree({ version, onDeleteLink }: {
  version: number; onDeleteLink: (id: string) => Promise<boolean>
}) {
  const [tree, setTree] = useState<Tree | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  useEffect(() => {
    fetchTree().then(setTree, (reason: Error) => setError(reason.message))
  }, [version])

  if (error) return <p className="caution" role="alert">{error}</p>
  if (!tree) return <p className="modal-copy">Загрузка…</p>
  if (!tree.edges.length) return <div className="empty-panel">
    <TreeStructureIcon size={22} aria-hidden />
    <p>Древо пока пустое. Подтвердите связь под ответом, и она появится здесь.</p>
  </div>

  const { width, height, points } = layout(tree)
  const names = new Map(tree.nodes.map(({ id, name }) => [id, name]))
  const edge = tree.edges.find(({ id }) => id === selected)
  return <div className="family-tree">
    <p className="modal-copy">Только связи, подтверждённые вами. Нажмите на линию, чтобы открыть источник.</p>
    <div className="tree-scroll">
      <svg width={width} height={height} role="group" aria-label="Семейное древо">
        {tree.edges.map((item) => {
          const from = points.get(item.parent)!
          const to = points.get(item.child)!
          const d = `M${from.x + NODE_W / 2},${from.y + NODE_H} C${from.x + NODE_W / 2},${from.y + NODE_H + GAP_Y / 2} `
            + `${to.x + NODE_W / 2},${to.y - GAP_Y / 2} ${to.x + NODE_W / 2},${to.y}`
          const toggle = () => setSelected(item.id === selected ? null : item.id)
          return <g key={item.id} className={`tree-edge${item.id === selected ? ' active' : ''}`}
            role="button" tabIndex={0} aria-expanded={item.id === selected}
            aria-label={`${names.get(item.parent)} — ${item.role} — ${names.get(item.child)}`}
            onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle() } }}
            onClick={toggle}>
            <path d={d} className="tree-edge-hit" />
            <path d={d} className="tree-edge-line" />
          </g>
        })}
        {tree.nodes.map(({ id, name }) => {
          const { x, y } = points.get(id)!
          return <g key={id} transform={`translate(${x},${y})`} className="tree-node">
            <rect width={NODE_W} height={NODE_H} rx={8} />
            <NodeLabel name={name} />
          </g>
        })}
      </svg>
    </div>
    {edge && <LinkCard edge={edge} parent={names.get(edge.parent)!} child={names.get(edge.child)!}
      onDelete={() => void onDeleteLink(edge.id).then((done) => done && setSelected(null))} />}
  </div>
}

function LinkCard({ edge, parent, child, onDelete }: {
  edge: TreeEdge; parent: string; child: string; onDelete: () => void
}) {
  return <section className="link-card">
    <h3>{parent} — {edge.role.toLowerCase()} — {child}</h3>
    <p className="modal-copy">Источник: {edge.locator}{edge.url && <> · <a href={edge.url} target="_blank"
      rel="noopener noreferrer">открыть скан <ArrowSquareOutIcon size={13} aria-hidden /></a></>}</p>
    <div className="link-evidence">
      <div><h4>Совпало</h4>{edge.matches.length ? <ul>{edge.matches.map((item) => <li key={item}>{item}</li>)}</ul>
        : <p className="modal-copy">Проверяющий агент не перечислил совпадений.</p>}</div>
      <div><h4>Противоречит</h4>{edge.conflicts.length
        ? <ul>{edge.conflicts.map((item) => <li key={item}>{item}</li>)}</ul>
        : <p className="modal-copy">Противоречий не найдено.</p>}</div>
    </div>
    <button className="button" onClick={onDelete}>Удалить связь из древа</button>
  </section>
}

const ELDER = ' (старший)'

// A namesake father keeps his "(старший)" mark on its own line, so truncating the name never hides it.
function NodeLabel({ name }: { name: string }) {
  const elder = name.endsWith(ELDER)
  const base = elder ? name.slice(0, -ELDER.length) : name
  const short = base.length > 22 ? `${base.slice(0, 21)}…` : base
  return <text x={NODE_W / 2} y={NODE_H / 2 + (elder ? -3 : 4)} textAnchor="middle">
    {short}{elder && <tspan x={NODE_W / 2} dy={15} className="tree-node-note">старший</tspan>}<title>{name}</title>
  </text>
}
