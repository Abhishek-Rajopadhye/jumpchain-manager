/**
 * Design tokens: the one place raw colour values live. Components import these (or use theme palette
 * keys such as 'primary.main', 'text.secondary', 'divider'); theme.ts is built from the same values.
 */
export const brand = {
  primary: '#7c4dff',
  primaryLight: '#b47cff',
  primaryDark: '#4d2fb3',
  secondary: '#00bcd4',
} as const

/** Meaning-carrying colours: success / warning / error / neutral. */
export const signal = {
  ok: '#4caf50',
  warn: '#ff9800',
  error: '#f44336',
  idle: '#8892a4',
} as const

export const surface = {
  page: '#080b10',
  card: '#0f1318',
  chrome: 'rgba(8,11,16,0.9)',        // translucent app bar / sidebar
  hairline: 'rgba(255,255,255,0.07)',  // borders and dividers
  faint: 'rgba(255,255,255,0.04)',     // raised panels
  hover: 'rgba(255,255,255,0.05)',
  track: 'rgba(255,255,255,0.08)',     // empty part of a progress bar
} as const

/** Tints used on dark tooltips (price breakdown). */
export const tint = { gain: '#81c784', discount: '#80deea', muted: '#9e9e9e', stipend: '#a5d6a7' } as const

export const avatarColors = [brand.primary, brand.secondary, signal.ok, signal.warn, signal.error, '#e91e63']

export const docStatusColor: Record<string, string> = {
  parsed: signal.ok, parsing: signal.warn, pending: signal.idle, failed: signal.error,
}

export const sectionColors: Record<string, string> = {
  origins: brand.primary,
  perks: brand.secondary,
  items: signal.ok,
  companions: signal.warn,
  drawbacks: signal.error,
  warehouse: '#607d8b',
  transport: '#26a69a',
  scenarios: '#ab47bc',
  general: '#9e9e9e',
}

/** How each knowledge-graph relation is drawn: colour, dash pattern, label and whether it points one way. */
export const edgeStyle: Record<string, { color: string; dash?: string; label: string; directed: boolean }> = {
  requires:          { color: '#b47cff', label: 'requires',          directed: true },
  incompatible_with: { color: '#f44336', label: 'incompatible with', directed: false, dash: '6 4' },
  restricted_to:     { color: '#ff9800', label: 'only for',          directed: true,  dash: '2 4' },
  free_for:          { color: '#4caf50', label: 'free for',          directed: true },
  discounted_for:    { color: '#26a69a', label: 'discounted for',    directed: true,  dash: '6 3' },
  mentions:          { color: '#6b7488', label: 'mentions',          directed: true,  dash: '1 3' },
}
