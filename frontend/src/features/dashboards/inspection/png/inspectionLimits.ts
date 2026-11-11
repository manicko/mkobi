/**
 * The input ceilings the managed chart PNG inspector enforces (task 090).
 *
 * These are the export contract's own ceilings — one encoded PNG at 12 MiB, one
 * expected snapshot at 256 KiB, one decoded image at 16,777,216 pixels — and
 * they are **restated** here rather than imported from the production export
 * writer. The inspector is the writer's independent oracle: a shared constant
 * would let a symmetric defect pass unnoticed, which is the same reason
 * `pngChunks.ts` carries its own CRC table.
 *
 * The CLI entry imports this file too, so the identity of the value in the
 * callable and in the Node file port can never drift. The module has no import
 * of its own: it is the one leaf both halves share.
 */

/** The largest encoded PNG the export writer can produce. */
export const INSPECTED_MAX_ENCODED_BYTES = 12 * 1024 * 1024

/** The largest serialized snapshot the export writer can embed. */
export const INSPECTED_MAX_SNAPSHOT_BYTES = 256 * 1024

/** The largest decoded image the export writer can produce, in pixels. */
export const INSPECTED_MAX_DECODED_PIXELS = 16_777_216
