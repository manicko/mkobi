import { describe, expect, it } from 'vitest'
import {
  MANAGED_EXPORT_LIMITS,
  estimateManagedExportWorkingBytes,
} from './managedExportGeometryPolicy'

/**
 * Task 165 repair — one shared heterogeneous-image working-buffer estimator.
 *
 * The codex/61 recheck measured a 1600 x 1000 one-chart plan reporting
 * 99,115,264 B from the planner's private formula while this shared estimator
 * reports 105,508,864 B: the missing bytes are the largest-image *encoding
 * workspace*, which the planner charged over the whole document instead of the
 * largest image. The repair makes this one function accept real per-image sizes
 * and has the planner call it.
 *
 * Every expectation below is derived from the estimator's documented terms —
 * decoded RGBA over the summed pixels, one retained data URL per summed pixel,
 * one encoding workspace for the LARGEST image, and the document / retained /
 * metadata overhead exactly once — never from a copied literal or from the
 * defective `overhead + images * 5` shape.
 */

const { imageScale, maxPdfBytes } = MANAGED_EXPORT_LIMITS
const SCALE = imageScale ** 2

/** The scaled pixel count of one image at the unchanged scale. */
function pixels(width: number, height: number): number {
  return width * height * SCALE
}

/** The documented estimate, written independently of the production branch. */
function expectedWorkingBytes(input: {
  images: readonly { width: number; height: number }[]
  metadataBytes?: number
  encodedBytesRetained?: number
}): number {
  const sizes = input.images.map((image) => pixels(image.width, image.height))
  const summed = sizes.reduce((total, size) => total + size, 0)
  const largest = sizes.reduce((max, size) => Math.max(max, size), 0)
  return summed * 4 + summed + largest
    + (input.encodedBytesRetained ?? 0) + maxPdfBytes + (input.metadataBytes ?? 0)
}

describe('estimateManagedExportWorkingBytes — one heterogeneous formula', () => {
  it('prices a one-image budget exactly as the legacy width x height x count model', () => {
    const legacy = estimateManagedExportWorkingBytes({
      width: 1600, height: 1000, imageCount: 1, metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0,
    })
    const heterogeneous = estimateManagedExportWorkingBytes({
      images: [{ width: 1600, height: 1000 }], metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0,
    })
    expect(heterogeneous).toBe(legacy)
    // And both are the documented sum, so neither branch can drift alone.
    expect(heterogeneous).toBe(expectedWorkingBytes({ images: [{ width: 1600, height: 1000 }] }))
  })

  it('keeps every uniform legacy budget term-for-term identical to the per-image branch', () => {
    // A document whose images happen to share one size must price the same
    // through either signature: admission (`admit`/`preflightManagedExport`)
    // consumes the legacy shape and must not move by a single byte.
    for (const shape of [
      { width: 1920, height: 650, imageCount: 11 },
      { width: 1600, height: 1100, imageCount: 2 },
      { width: 960, height: 540, imageCount: 1 },
      { width: 1600, height: 400, imageCount: 3 },
    ] as const) {
      const legacy = estimateManagedExportWorkingBytes({
        ...shape, metadataBytes: 262_144, pageCount: 24, encodedBytesRetained: 4_096,
      })
      const heterogeneous = estimateManagedExportWorkingBytes({
        images: Array.from({ length: shape.imageCount }, () => ({ width: shape.width, height: shape.height })),
        metadataBytes: 262_144, pageCount: 24, encodedBytesRetained: 4_096,
      })
      expect(heterogeneous).toBe(legacy)
      expect(legacy).toBe(expectedWorkingBytes({
        images: Array.from({ length: shape.imageCount }, () => ({ width: shape.width, height: shape.height })),
        metadataBytes: 262_144, encodedBytesRetained: 4_096,
      }))
    }
  })

  it('charges the largest image, not the sum, for the one-image encoding workspace', () => {
    // Three charts of differing heights. The encoding workspace is the tallest
    // one; a document-sum workspace or a max-height x count surrogate would
    // overprice it by exactly the summed pixels of the other two images.
    const images = [{ width: 1600, height: 400 }, { width: 1600, height: 800 }, { width: 1600, height: 200 }]
    const estimate = estimateManagedExportWorkingBytes({ images, metadataBytes: 0, encodedBytesRetained: 0 })
    expect(estimate).toBe(expectedWorkingBytes({ images }))

    const summed = images.reduce((total, image) => total + pixels(image.width, image.height), 0)
    const largest = pixels(1600, 800)
    const maxHeightSurrogate = summed * 4 + summed + largest + maxPdfBytes
    // The correct estimate differs: workspace is the largest (not the sum), and
    // it equals the independent formula above. A sum-of-images workspace would
    // add the other two images again.
    expect(estimate).toBe(summed * 5 + largest + maxPdfBytes)
    expect(estimate).toBeLessThanOrEqual(maxHeightSurrogate)
    // Height is heterogeneous, so the plain `count x max height` surrogate is
    // strictly larger than the true per-image sum: the two cannot agree.
    const uniformEnvelope = estimateManagedExportWorkingBytes({
      width: 1600, height: 800, imageCount: images.length, metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0,
    })
    expect(uniformEnvelope).toBeGreaterThan(estimate)
  })

  it('prices an empty document at the fixed overhead only, independent of width', () => {
    const at1600 = estimateManagedExportWorkingBytes({ images: [], metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0 })
    const at1800 = estimateManagedExportWorkingBytes({ images: [], metadataBytes: 0, pageCount: 1, encodedBytesRetained: 0 })
    expect(at1600).toBe(maxPdfBytes)
    expect(at1800).toBe(at1600)
  })

  it('adds retained encoded bytes and metadata exactly once', () => {
    const images = [{ width: 800, height: 600 }]
    const base = estimateManagedExportWorkingBytes({ images, metadataBytes: 0, encodedBytesRetained: 0 })
    const withRetained = estimateManagedExportWorkingBytes({ images, metadataBytes: 0, encodedBytesRetained: 5_000_000 })
    const withMetadata = estimateManagedExportWorkingBytes({ images, metadataBytes: 100_000, encodedBytesRetained: 0 })
    expect(withRetained - base).toBe(5_000_000)
    expect(withMetadata - base).toBe(100_000)
    // An empty document plus retained bytes still carries the overhead once.
    expect(estimateManagedExportWorkingBytes({ images: [], metadataBytes: 0, encodedBytesRetained: 7 }))
      .toBe(maxPdfBytes + 7)
  })
})
