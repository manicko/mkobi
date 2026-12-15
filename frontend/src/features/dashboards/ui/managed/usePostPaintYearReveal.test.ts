import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import {
  createPostPaintScheduler,
  usePostPaintYearReveal,
  type PostPaintFrames,
} from './usePostPaintYearReveal'

interface FrameQueue {
  frames: PostPaintFrames
  pending: () => number[]
  flushNext: () => void
  flushAll: () => void
}

function frameQueue(): FrameQueue {
  let next = 1
  const callbacks = new Map<number, () => void>()
  const frames: PostPaintFrames = {
    requestFrame: (callback) => {
      const handle = next
      next += 1
      callbacks.set(handle, callback)
      return handle
    },
    cancelFrame: (handle) => {
      callbacks.delete(handle)
    },
  }
  const flushNext = () => {
    const first = callbacks.entries().next()
    if (first.done) return
    const [handle, callback] = first.value
    callbacks.delete(handle)
    callback()
  }
  return {
    frames,
    pending: () => [...callbacks.keys()],
    flushNext,
    flushAll: () => {
      while (callbacks.size > 0) flushNext()
    },
  }
}

describe('usePostPaintYearReveal', () => {
  it('reveals only after the second paint-boundary frame, never on the commit frame', () => {
    const queue = frameQueue()
    const scheduler = createPostPaintScheduler(queue.frames)
    const token = {}
    const { result, rerender } = renderHook(
      ({ targetYear, syncKey }: { targetYear: number | null; syncKey: string }) =>
        usePostPaintYearReveal({ targetYear, syncKey, syncToken: token, scheduler }),
      { initialProps: { targetYear: 2025, syncKey: 'accepted' } },
    )
    expect(result.current).toBe(2025)

    rerender({ targetYear: 2026, syncKey: 'accepted' })
    // The control commit render still presents the old year and schedules one frame.
    expect(result.current).toBe(2025)
    expect(queue.pending()).toHaveLength(1)

    // The first frame is the commit frame; it may only schedule the paint frame.
    act(() => { queue.flushNext() })
    expect(result.current).toBe(2025)
    expect(queue.pending()).toHaveLength(1)

    act(() => { queue.flushNext() })
    expect(result.current).toBe(2026)
  })

  it('cancels and coalesces rapid commits to the latest committed year', () => {
    const queue = frameQueue()
    const scheduler = createPostPaintScheduler(queue.frames)
    const token = {}
    const { result, rerender } = renderHook(
      ({ targetYear }: { targetYear: number | null }) =>
        usePostPaintYearReveal({ targetYear, syncKey: 'accepted', syncToken: token, scheduler }),
      { initialProps: { targetYear: 2026 } },
    )
    rerender({ targetYear: 2024 })
    const first = queue.pending()
    expect(first).toHaveLength(1)
    rerender({ targetYear: 2025 })
    const second = queue.pending()
    expect(second).toHaveLength(1)
    expect(second).not.toEqual(first)
    // Returning to the presented year before paint cancels the no-op reveal.
    rerender({ targetYear: 2026 })
    expect(queue.pending()).toHaveLength(0)
    // A later commit still reveals once after its own paint boundary.
    rerender({ targetYear: 2025 })
    expect(queue.pending()).toHaveLength(1)
    act(() => { queue.flushAll() })
    expect(result.current).toBe(2025)
  })

  it('cancels a pending reveal when the committed target equals the presented year', () => {
    const queue = frameQueue()
    const scheduler = createPostPaintScheduler(queue.frames)
    const { result, rerender } = renderHook(
      ({ targetYear }: { targetYear: number | null }) =>
        usePostPaintYearReveal({ targetYear, syncKey: 'accepted', syncToken: null, scheduler }),
      { initialProps: { targetYear: 2026 } },
    )
    rerender({ targetYear: 2025 })
    expect(queue.pending()).toHaveLength(1)
    rerender({ targetYear: 2026 })
    expect(queue.pending()).toHaveLength(0)
    act(() => { queue.flushAll() })
    expect(result.current).toBe(2026)
  })

  it('presents the resolved target synchronously on a sync-boundary change', () => {
    const queue = frameQueue()
    const scheduler = createPostPaintScheduler(queue.frames)
    const first = {}
    const { result, rerender } = renderHook(
      ({ targetYear, syncKey, syncToken }: { targetYear: number | null; syncKey: string; syncToken: unknown }) =>
        usePostPaintYearReveal({ targetYear, syncKey, syncToken, scheduler }),
      { initialProps: { targetYear: 2026, syncKey: 'context-a', syncToken: first } },
    )
    rerender({ targetYear: 2025, syncKey: 'context-a', syncToken: first })
    expect(queue.pending()).toHaveLength(1)
    // A main-filter/generation/authority change cancels the pending reveal and
    // presents the new accepted data's resolved year on the same render.
    rerender({ targetYear: 2024, syncKey: 'context-b', syncToken: {} })
    expect(result.current).toBe(2024)
    expect(queue.pending()).toHaveLength(0)
    act(() => { queue.flushAll() })
    expect(result.current).toBe(2024)
  })

  it('cancels the pending reveal on unmount without any late state update', () => {
    const queue = frameQueue()
    const scheduler = createPostPaintScheduler(queue.frames)
    const { rerender, unmount } = renderHook(
      ({ targetYear }: { targetYear: number | null }) =>
        usePostPaintYearReveal({ targetYear, syncKey: 'accepted', syncToken: null, scheduler }),
      { initialProps: { targetYear: 2026 } },
    )
    rerender({ targetYear: 2025 })
    expect(queue.pending()).toHaveLength(1)
    unmount()
    expect(queue.pending()).toHaveLength(0)
    act(() => { queue.flushAll() })
  })

  it('waits for the next visible paint boundary without firing while frames are withheld', () => {
    const queue = frameQueue()
    const scheduler = createPostPaintScheduler(queue.frames)
    const { result, rerender } = renderHook(
      ({ targetYear }: { targetYear: number | null }) =>
        usePostPaintYearReveal({ targetYear, syncKey: 'accepted', syncToken: null, scheduler }),
      { initialProps: { targetYear: 2026 } },
    )
    rerender({ targetYear: 2025 })
    // A hidden tab leaves animation frames queued: no frame runs and the reveal stays pending.
    expect(result.current).toBe(2026)
    expect(queue.pending()).toHaveLength(1)
    act(() => { queue.flushNext() })
    expect(result.current).toBe(2026)
    // Once the tab is visible and the paint boundary completes, the reveal lands.
    act(() => { queue.flushNext() })
    expect(result.current).toBe(2025)
  })
})
