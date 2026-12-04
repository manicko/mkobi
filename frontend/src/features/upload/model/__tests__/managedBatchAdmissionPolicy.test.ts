import { describe, expect, it } from 'vitest'
import {
  ADMISSION_TRAVEL_ALLOWANCE_MS,
  admissionBudgetMs,
  anchoredAdmissionDeadline,
} from '../managedBatchAdmissionPolicy'
import { OBSERVATION_LIMITS } from '../useManagedBatchController'

/**
 * The local admission window is derived, never fixed.
 *
 * The producer's advertised duration is the authority; the local window closes
 * one travel allowance earlier so the last request still lands inside it, and
 * the client's own ceiling clamps an oversized advertisement exactly as the
 * observation window does.
 */
describe('admissionBudgetMs', () => {
  it('subtracts exactly one travel allowance from the advertised duration', () => {
    expect(admissionBudgetMs(120_000)).toBe(120_000 - ADMISSION_TRAVEL_ALLOWANCE_MS)
    expect(admissionBudgetMs(300_000)).toBe(300_000 - ADMISSION_TRAVEL_ALLOWANCE_MS)
  })

  it('scales with the advertisement instead of a fixed window', () => {
    expect(admissionBudgetMs(300_000)).toBeGreaterThan(admissionBudgetMs(120_000))
  })

  it('clamps an advertisement beyond the client ceiling', () => {
    const ceiling = OBSERVATION_LIMITS.maxAdvertisedWindowMs
    expect(admissionBudgetMs(ceiling * 10)).toBe(ceiling - ADMISSION_TRAVEL_ALLOWANCE_MS)
    expect(admissionBudgetMs(ceiling)).toBe(ceiling - ADMISSION_TRAVEL_ALLOWANCE_MS)
  })

  it('yields a spent window, never an unlimited one, for an unusable advertisement', () => {
    expect(admissionBudgetMs(0)).toBe(0)
    expect(admissionBudgetMs(-1)).toBe(0)
    expect(admissionBudgetMs(Number.NaN)).toBe(0)
    expect(admissionBudgetMs(Number.POSITIVE_INFINITY)).toBe(0)
    // A duration shorter than the allowance closes immediately rather than
    // running past the producer's own deadline.
    expect(admissionBudgetMs(1_000)).toBe(0)
  })
})

describe('anchoredAdmissionDeadline', () => {
  const base = Date.UTC(2026, 0, 1)
  const at = (seconds: number): string => new Date(base + seconds * 1000).toISOString()

  it('anchors the producer remaining window on the arrival reading', () => {
    const observedAt = 5_000
    const anchored = anchoredAdmissionDeadline({
      serverTime: at(0),
      admissionDeadline: at(30),
      observedAt,
    })

    // 30 s remain on the producer's clock, minus one travel allowance.
    expect(anchored).toBe(observedAt + 30_000 - ADMISSION_TRAVEL_ALLOWANCE_MS)
  })

  it('uses only the producer pair, so a skew between the two clocks cancels out', () => {
    // The absolute instants are far from the arrival reading; only the
    // difference between them contributes.
    const anchored = anchoredAdmissionDeadline({
      serverTime: '2031-06-01T00:00:00.000Z',
      admissionDeadline: '2031-06-01T00:01:00.000Z',
      observedAt: 10,
    })

    expect(anchored).toBe(10 + 60_000 - ADMISSION_TRAVEL_ALLOWANCE_MS)
  })

  it('anchors an already-past deadline at the arrival instant', () => {
    expect(anchoredAdmissionDeadline({
      serverTime: at(30),
      admissionDeadline: at(0),
      observedAt: 5_000,
    })).toBe(5_000)
  })

  it('refuses to anchor an unparseable or absent pair', () => {
    expect(anchoredAdmissionDeadline({
      serverTime: null,
      admissionDeadline: at(30),
      observedAt: 5_000,
    })).toBeNull()
    expect(anchoredAdmissionDeadline({
      serverTime: at(0),
      admissionDeadline: 'not-a-date',
      observedAt: 5_000,
    })).toBeNull()
    expect(anchoredAdmissionDeadline({
      serverTime: at(0),
      admissionDeadline: at(30),
      observedAt: Number.NaN,
    })).toBeNull()
  })
})
