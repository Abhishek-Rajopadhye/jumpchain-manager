import { create } from 'zustand'
import { jumpApi, JumpState, Violation } from '../api/jumpApi'

interface JumpStore {
  // State
  sessionId: string | null
  state: JumpState | null
  violations: Violation[]
  loading: boolean
  toggling: string | null   // option_id currently being toggled
  error: string | null

  // Actions
  loadSession: (sessionId: string) => Promise<void>
  toggleOption: (optionId: string) => Promise<void>
  setOrigin: (originOptionId: string) => Promise<void>
  checkViolations: () => Promise<void>
  completeSession: () => Promise<{ items_added: string[]; selections: number } | null>
  clearSession: () => void
}

export const useJumpStore = create<JumpStore>((set, get) => ({
  sessionId: null,
  state:     null,
  violations: [],
  loading:   false,
  toggling:  null,
  error:     null,

  loadSession: async (sessionId: string) => {
    set({ loading: true, error: null, sessionId })
    try {
      const state = await jumpApi.getState(sessionId)
      set({ state, loading: false })
    } catch (e: any) {
      set({ error: e.response?.data?.detail ?? 'Failed to load session', loading: false })
    }
  },

  toggleOption: async (optionId: string) => {
    const { sessionId } = get()
    if (!sessionId) return
    set({ toggling: optionId, error: null })
    try {
      await jumpApi.toggle(sessionId, optionId)
      // Refresh full state for consistency
      const state = await jumpApi.getState(sessionId)
      set({ state, toggling: null })
    } catch (e: any) {
      set({
        error: e.response?.data?.detail ?? 'Could not toggle option',
        toggling: null,
      })
    }
  },

  setOrigin: async (originOptionId: string) => {
    const { sessionId } = get()
    if (!sessionId) return
    set({ toggling: originOptionId, error: null })
    try {
      await jumpApi.setOrigin(sessionId, originOptionId)
      const state = await jumpApi.getState(sessionId)
      set({ state, toggling: null })
    } catch (e: any) {
      set({ error: e.response?.data?.detail ?? 'Could not set origin', toggling: null })
    }
  },

  checkViolations: async () => {
    const { sessionId } = get()
    if (!sessionId) return
    const result = await jumpApi.getViolations(sessionId)
    set({ violations: result.violations })
  },

  completeSession: async () => {
    const { sessionId } = get()
    if (!sessionId) return null
    set({ loading: true, error: null })
    try {
      const result = await jumpApi.complete(sessionId)
      set({ loading: false })
      return result
    } catch (e: any) {
      set({ error: e.response?.data?.detail ?? 'Could not complete session', loading: false })
      return null
    }
  },

  clearSession: () => set({
    sessionId: null, state: null, violations: [], error: null,
    loading: false, toggling: null,
  }),
}))
