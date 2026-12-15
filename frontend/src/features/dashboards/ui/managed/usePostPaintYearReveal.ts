/**
 * Post-paint structure-year presentation seam.
 *
 * A profile-year commit updates the control's applied state immediately but keeps
 * the chart presentation on the previously presented year until the committed
 * control DOM has had a paint opportunity. The default scheduler uses two
 * `requestAnimationFrame` callbacks: the first frame is scheduled from the
 * commit, the second only from the first, so the reveal state update runs after
 * the browser's paint opportunity rather than on the render-update frame. A
 * single rAF callback is deliberately not treated as a paint boundary.
 *
 * The hook owns the presented year and the lifecycle rules around it:
 * - a new sync key/token (initial/Apply/main-filter/generation/authority or a
 *   newly accepted response) cancels any pending reveal and presents the
 *   resolved active year synchronously;
 * - a target change within the same sync identity schedules one after-paint
 *   reveal; a newer target cancels and coalesces to the latest committed year;
 * - a target equal to the currently presented year cancels any pending reveal;
 * - unmount cancels the pending reveal and ignores late frames.
 *
 * While the document is hidden the browser pauses animation frames, so the
 * reveal simply waits without issuing any request and completes on the next
 * visible paint boundary.
 */

import { useEffect, useRef, useState } from 'react'

/** The injectable paint-boundary scheduler. */
export interface PostPaintFrameScheduler {
  /** Schedule `callback` after the next paint boundary; returns a cancel function. */
  scheduleAfterPaint(callback: () => void): () => void
}

/** The raw frame port a scheduler drives. */
export interface PostPaintFrames {
  requestFrame(callback: () => void): number
  cancelFrame(handle: number): void
}

/**
 * Build a double-frame after-paint scheduler over an injected frame port.
 *
 * The second frame is always requested from the first frame callback, so a
 * commit scheduled during a render update can never invoke the reveal before
 * that committed control state has had its paint frame.
 */
export function createPostPaintScheduler(frames: PostPaintFrames): PostPaintFrameScheduler {
  return {
    scheduleAfterPaint(callback: () => void): () => void {
      let cancelled = false
      let second: number | null = null
      const first = frames.requestFrame(() => {
        if (cancelled) return
        second = frames.requestFrame(() => {
          if (cancelled) return
          callback()
        })
      })
      return () => {
        cancelled = true
        frames.cancelFrame(first)
        if (second !== null) frames.cancelFrame(second)
      }
    },
  }
}

const browserFrames: PostPaintFrames =
  typeof window !== 'undefined' &&
  typeof window.requestAnimationFrame === 'function' &&
  typeof window.cancelAnimationFrame === 'function'
    ? {
        requestFrame: (callback) => window.requestAnimationFrame(() => callback()),
        cancelFrame: (handle) => window.cancelAnimationFrame(handle),
      }
    : {
        requestFrame: (callback) => Number(globalThis.setTimeout(callback, 16)),
        cancelFrame: (handle) => globalThis.clearTimeout(handle),
      }

/** The production after-paint scheduler (double requestAnimationFrame). */
export const managedPostPaintScheduler: PostPaintFrameScheduler =
  createPostPaintScheduler(browserFrames)

interface RevealState {
  syncKey: string
  syncToken: unknown
  presentedYear: number | null
}

export interface UsePostPaintYearRevealInput {
  /** The resolved active year the committed state should present. */
  targetYear: number | null
  /** The non-year identity (authority/generation/main-filter) of the data context. */
  syncKey: string
  /** Optional accepted-data identity, compared by reference. */
  syncToken?: unknown
  /** Injectable paint-boundary scheduler; defaults to the double-rAF scheduler. */
  scheduler?: PostPaintFrameScheduler
}

/**
 * Return the currently presented structure year for one committed target year.
 *
 * @param input - Target year, synchronous identity, optional data token and scheduler.
 * @returns The presented year: the committed target immediately on a sync
 * boundary, otherwise the previously presented year until the after-paint reveal.
 */
export function usePostPaintYearReveal(input: UsePostPaintYearRevealInput): number | null {
  const { targetYear, syncKey, syncToken = null, scheduler = managedPostPaintScheduler } = input
  const [state, setState] = useState<RevealState>(() => ({
    syncKey,
    syncToken,
    presentedYear: targetYear,
  }))
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const synced = state.syncKey === syncKey && Object.is(state.syncToken, syncToken)
  // A synchronous boundary (initial data, Apply, restore, generation/authority
  // or main-filter change) presents the resolved target on this very render.
  const presentedYear = synced ? state.presentedYear : targetYear

  /* eslint-disable react-hooks/set-state-in-effect -- a sync boundary commits the state this render already presented; the reveal itself runs from the scheduler callback */
  useEffect(() => {
    if (state.syncKey !== syncKey || !Object.is(state.syncToken, syncToken)) {
      // Commit the sync state after the render that already presented targetYear;
      // this keeps later target changes on the reveal path without a stale frame.
      setState({ syncKey, syncToken, presentedYear: targetYear })
      return undefined
    }
    if (targetYear === state.presentedYear) return undefined
    let active = true
    const cancel = scheduler.scheduleAfterPaint(() => {
      if (!active || !mounted.current) return
      setState((previous) => {
        if (previous.syncKey !== syncKey || !Object.is(previous.syncToken, syncToken)) return previous
        if (previous.presentedYear === targetYear) return previous
        return { ...previous, presentedYear: targetYear }
      })
    })
    return () => {
      active = false
      cancel()
    }
  }, [state.syncKey, state.syncToken, state.presentedYear, targetYear, syncKey, syncToken, scheduler])
  /* eslint-enable react-hooks/set-state-in-effect */

  return presentedYear
}
