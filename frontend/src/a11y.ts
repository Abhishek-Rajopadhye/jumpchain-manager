import type { KeyboardEvent } from 'react'

/**
 * Props that make a clickable non-button element reachable and operable by keyboard (Tab, Enter, Space).
 * Pass `nested: true` for cards that contain their own buttons: they stay focusable and respond to Enter,
 * but are not announced as a button themselves (a button inside a button is invalid).
 */
export function pressable(onActivate: () => void, opts: { nested?: boolean } = {}) {
  return {
    onClick: onActivate,
    tabIndex: 0,
    ...(opts.nested ? {} : { role: 'button' as const }),
    onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
      if (e.target !== e.currentTarget) return           // keys pressed on an inner button belong to that button
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onActivate() }
    },
  }
}
