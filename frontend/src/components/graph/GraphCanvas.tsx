import { useEffect, useMemo, useRef, useState } from 'react'
import { Box, IconButton, Stack, Tooltip } from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import RemoveIcon from '@mui/icons-material/Remove'
import CenterFocusStrongIcon from '@mui/icons-material/CenterFocusStrong'
import { GraphEdgeData, GraphNodeData } from '../../api/jumpApi'
import { edgeStyle, sectionColors, signal, surface } from '../../tokens'
import { computeLayout, Point, radiusFor } from './layout'

interface Props {
  nodes: GraphNodeData[]
  edges: GraphEdgeData[]
  selectedId: string | null
  /** Nodes to emphasise (search matches, a focused neighbourhood); others are dimmed. Empty = no emphasis. */
  highlight: Set<string>
  onSelect: (id: string | null) => void
  height?: number
}

const W = 1000
const H = 640

/**
 * Zoomable, pannable, draggable SVG drawing of a knowledge graph. Nodes are keyboard-focusable (Enter selects).
 * The inner component is re-created whenever the set of nodes/edges changes, which resets zoom, panning and
 * dragged positions without any state-resetting effects.
 */
export default function GraphCanvas(props: Props) {
  const signature = props.nodes.map(n => n.id).join('|') + '#' + props.edges.map(e => `${e.source}>${e.target}:${e.type}`).join('|')
  return <CanvasInner key={signature} {...props} />
}

function CanvasInner({ nodes, edges, selectedId, highlight, onSelect, height = 640 }: Props) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [view, setView] = useState({ k: 1, x: 0, y: 0 })
  const [moved, setMoved] = useState<Record<string, Point>>({})
  const [hover, setHover] = useState<string | null>(null)
  const drag = useRef<{ kind: 'pan' | 'node'; id?: string; sx: number; sy: number; ox: number; oy: number; moved: boolean } | null>(null)

  const degree = useMemo(() => {
    const d = new Map<string, number>()
    for (const e of edges) { d.set(e.source, (d.get(e.source) ?? 0) + 1); d.set(e.target, (d.get(e.target) ?? 0) + 1) }
    return d
  }, [edges])

  const base = useMemo(
    () => computeLayout(nodes.map(n => ({ id: n.id, group: n.section_type, degree: degree.get(n.id) ?? 0 })),
      edges.map(e => ({ source: e.source, target: e.target, type: e.type })), W, H),
    [nodes, edges, degree],
  )

  const pos = (id: string): Point => moved[id] ?? base.get(id) ?? { x: W / 2, y: H / 2 }

  // wheel zoom needs a non-passive listener to stop the page from scrolling
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const rect = svg.getBoundingClientRect()
      const px = ((e.clientX - rect.left) / (rect.width || W)) * W
      const py = ((e.clientY - rect.top) / (rect.height || H)) * H
      setView(v => {
        const k = Math.min(4, Math.max(0.3, v.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)))
        return { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k }
      })
    }
    svg.addEventListener('wheel', onWheel, { passive: false })
    return () => svg.removeEventListener('wheel', onWheel)
  }, [])

  const toSvg = (e: React.PointerEvent) => {
    const rect = svgRef.current!.getBoundingClientRect()
    return { x: ((e.clientX - rect.left) / (rect.width || W)) * W, y: ((e.clientY - rect.top) / (rect.height || H)) * H }
  }
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current
    if (!d) return
    const p = toSvg(e)
    if (Math.abs(p.x - d.sx) + Math.abs(p.y - d.sy) > 3) d.moved = true
    if (d.kind === 'pan') setView(v => ({ ...v, x: d.ox + (p.x - d.sx), y: d.oy + (p.y - d.sy) }))
    else if (d.id) setMoved(m => ({ ...m, [d.id!]: { x: (p.x - view.x) / view.k, y: (p.y - view.y) / view.k } }))
  }
  const endDrag = () => { drag.current = null }

  const emphasised = (id: string) => highlight.size === 0 || highlight.has(id)
  const showLabel = (n: GraphNodeData) =>
    nodes.length <= 45 || n.id === selectedId || n.id === hover || (degree.get(n.id) ?? 0) >= 4 || (highlight.size > 0 && highlight.has(n.id) && highlight.size <= 30)

  return (
    <Box sx={{ position: 'relative', border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: surface.page, overflow: 'hidden' }}>
      <svg
        ref={svgRef} role="img" aria-label={`Knowledge graph with ${nodes.length} options and ${edges.length} relations`}
        viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height, display: 'block', touchAction: 'none', cursor: 'grab' }}
        onPointerDown={e => {
          if (e.target !== e.currentTarget && (e.target as Element).getAttribute('data-bg') !== '1') return
          const p = toSvg(e)
          drag.current = { kind: 'pan', sx: p.x, sy: p.y, ox: view.x, oy: view.y, moved: false }
          ;(e.currentTarget as Element).setPointerCapture?.(e.pointerId)
        }}
        onPointerMove={onPointerMove} onPointerUp={e => { if (drag.current && !drag.current.moved && drag.current.kind === 'pan') onSelect(null); endDrag(); (e.currentTarget as Element).releasePointerCapture?.(e.pointerId) }}
        onPointerLeave={endDrag}
      >
        <defs>
          {Object.entries(edgeStyle).map(([t, s]) => (
            <marker key={t} id={`arrow-${t}`} viewBox="0 0 10 10" refX="10" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M0,0 L10,5 L0,10 z" fill={s.color} />
            </marker>
          ))}
        </defs>
        <rect data-bg="1" x={0} y={0} width={W} height={H} fill="transparent" />
        <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
          {edges.map((e, i) => {
            const a = pos(e.source), b = pos(e.target), st = edgeStyle[e.type]
            if (!st) return null
            const active = emphasised(e.source) && emphasised(e.target)
            const touching = selectedId && (e.source === selectedId || e.target === selectedId)
            const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy) || 1
            const rt = radiusFor(degree.get(e.target) ?? 0) + 2
            const x2 = st.directed ? b.x - (dx / len) * rt : b.x, y2 = st.directed ? b.y - (dy / len) * rt : b.y
            return (
              <line key={i} x1={a.x} y1={a.y} x2={x2} y2={y2} stroke={st.color} strokeDasharray={st.dash}
                strokeWidth={touching ? 2.4 : 1.3} opacity={touching ? 1 : active ? 0.55 : 0.08}
                markerEnd={st.directed ? `url(#arrow-${e.type})` : undefined} pointerEvents="none" data-edge={e.type} />
            )
          })}
          {nodes.map(n => {
            const p = pos(n.id), r = radiusFor(degree.get(n.id) ?? 0), selected = n.id === selectedId
            const color = sectionColors[n.section_type] ?? sectionColors.general
            return (
              <g key={n.id} transform={`translate(${p.x} ${p.y})`} opacity={emphasised(n.id) || selected ? 1 : 0.18}
                tabIndex={0} role="button" aria-label={`${n.label}, ${n.section_title}${n.is_free ? ', free' : n.is_drawback ? `, gives ${n.cost} ${n.currency}` : `, ${n.cost} ${n.currency}`}`}
                aria-pressed={selected} style={{ cursor: 'pointer', outline: 'none' }}
                onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(h => (h === n.id ? null : h))}
                onFocus={() => setHover(n.id)} onBlur={() => setHover(h => (h === n.id ? null : h))}
                onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(n.id) } }}
                onPointerDown={e => {
                  e.stopPropagation()
                  const pt = toSvg(e)
                  drag.current = { kind: 'node', id: n.id, sx: pt.x, sy: pt.y, ox: p.x, oy: p.y, moved: false }
                  ;(e.currentTarget as Element).setPointerCapture?.(e.pointerId)
                }}
                onPointerUp={e => { if (drag.current && !drag.current.moved) onSelect(n.id); endDrag(); (e.currentTarget as Element).releasePointerCapture?.(e.pointerId) }}
              >
                <circle r={r + (selected ? 4 : 0)} fill={color} fillOpacity={n.is_drawback ? 0.35 : 0.9}
                  stroke={selected ? '#fff' : n.is_drawback ? signal.error : surface.page} strokeWidth={selected ? 2.5 : n.is_drawback ? 2 : 1} data-node={n.id} />
                {showLabel(n) && (
                  <text y={-r - 5} textAnchor="middle" fontSize={11} fill="#e8eaf0" stroke={surface.page} strokeWidth={3} paintOrder="stroke" pointerEvents="none">
                    {n.label.length > 26 ? n.label.slice(0, 25) + '…' : n.label}
                  </text>
                )}
              </g>
            )
          })}
        </g>
      </svg>
      <Stack sx={{ position: 'absolute', right: 8, top: 8, bgcolor: surface.chrome, borderRadius: 1, border: '1px solid', borderColor: 'divider' }}>
        <Tooltip title="Zoom in" placement="left"><IconButton size="small" aria-label="Zoom in" onClick={() => setView(v => ({ ...v, k: Math.min(4, v.k * 1.25) }))}><AddIcon fontSize="small" /></IconButton></Tooltip>
        <Tooltip title="Zoom out" placement="left"><IconButton size="small" aria-label="Zoom out" onClick={() => setView(v => ({ ...v, k: Math.max(0.3, v.k / 1.25) }))}><RemoveIcon fontSize="small" /></IconButton></Tooltip>
        <Tooltip title="Reset view and layout" placement="left"><IconButton size="small" aria-label="Reset view" onClick={() => { setView({ k: 1, x: 0, y: 0 }); setMoved({}) }}><CenterFocusStrongIcon fontSize="small" /></IconButton></Tooltip>
      </Stack>
    </Box>
  )
}
