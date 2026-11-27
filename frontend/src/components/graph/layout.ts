import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from 'd3-force'

export interface LayoutNode { id: string; group: string; degree: number }
export interface LayoutEdge { source: string; target: string; type: string }
export interface Point { x: number; y: number }

/** Node radius grows with how connected the option is, so hubs stand out without labels. */
export const radiusFor = (degree: number) => 5 + Math.min(Math.sqrt(degree) * 2.4, 12)

const LINK_DISTANCE: Record<string, number> = { requires: 46, incompatible_with: 90, restricted_to: 70, free_for: 70, discounted_for: 70, mentions: 110 }

/**
 * Static force-directed layout, computed synchronously (no animation, so it is fast, deterministic and testable).
 * Nodes of the same section type are pulled toward a shared anchor on a ring, which keeps perks, items and
 * origins in recognisable regions instead of one hairball.
 */
export function computeLayout(nodes: LayoutNode[], edges: LayoutEdge[], width: number, height: number): Map<string, Point> {
  const groups = [...new Set(nodes.map(n => n.group))].sort()
  const ring = Math.min(width, height) * 0.28
  const anchor = new Map(groups.map((g, i) => {
    const a = (2 * Math.PI * i) / Math.max(groups.length, 1) - Math.PI / 2
    return [g, { x: width / 2 + (groups.length > 1 ? Math.cos(a) * ring : 0), y: height / 2 + (groups.length > 1 ? Math.sin(a) * ring : 0) }]
  }))
  type N = LayoutNode & { x?: number; y?: number }
  const sim = forceSimulation<N>(nodes.map(n => ({ ...n })))
    .force('link', forceLink<N, { source: string; target: string; type: string }>(edges.map(e => ({ ...e })))
      .id(d => d.id).distance(l => LINK_DISTANCE[l.type] ?? 80).strength(0.5))
    .force('charge', forceManyBody().strength(-110))
    .force('center', forceCenter(width / 2, height / 2).strength(0.02))
    .force('x', forceX<N>(d => anchor.get(d.group)?.x ?? width / 2).strength(0.07))
    .force('y', forceY<N>(d => anchor.get(d.group)?.y ?? height / 2).strength(0.07))
    .force('collide', forceCollide<N>(d => radiusFor(d.degree) + 3))
    .stop()
  const ticks = Math.min(320, 120 + nodes.length)
  for (let i = 0; i < ticks; i++) sim.tick()
  const out = new Map<string, Point>()
  for (const n of sim.nodes()) out.set(n.id, { x: n.x ?? width / 2, y: n.y ?? height / 2 })
  return out
}
