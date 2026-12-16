/**
 * The managed upload dropzone.
 *
 * A presentation-only file picker for the managed batch dialog (020). It owns NO
 * batch state: the selected inventory, its order and every command belong to the
 * controller (015-019), which the dialog passes in. This component only reports
 * the exact files the user chose through {@link BatchFileDropzoneProps.onFilesSelected}
 * and lets the user pick a new list.
 *
 * It is deliberately separate from the legacy `FileDropzone`, which feeds the
 * legacy single-file upload API. Nothing here reads or calls that API.
 *
 * Accessibility: the dropzone is a labelled button, the native file input keeps
 * its own programmatic label (reachable by keyboard focus and by a test upload),
 * and the inactive state is expressed on both so a running admission cannot be
 * bypassed.
 */

import { useCallback, useRef, type ChangeEvent, type DragEvent, type KeyboardEvent } from 'react'
import { Box, Paper, Typography } from '@mui/material'
import { FileExtensionEnum } from '../../../shared/types/enums'

export interface BatchFileDropzoneProps {
  /** Whether the user may choose files right now (false during admission). */
  enabled: boolean
  /**
   * The effective member ceiling the producer advertises, or `null` before a
   * capability has been read. Only the advertised value is shown; the picker
   * never restates a deployment default of its own.
   */
  maxMembers: number | null
  /** Receives the exact File list the user selected, in picker order. */
  onFilesSelected: (files: readonly File[]) => void
  /** The host input's stable id, so the dialog can label the dropzone. */
  describedBy?: string
}

const ACCEPTED_EXTENSIONS: readonly FileExtensionEnum[] = [
  FileExtensionEnum.CSV,
  FileExtensionEnum.CSV_GZ,
]

/** The `<input accept>` value built from the shared extension mirror. */
const ACCEPT_VALUE = ACCEPTED_EXTENSIONS.map((extension) => `.${extension}`).join(',')

export function BatchFileDropzone({
  enabled, maxMembers, onFilesSelected, describedBy,
}: BatchFileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)

  const publish = useCallback((list: FileList | null) => {
    if (list === null || list.length === 0) return
    onFilesSelected(Array.from(list))
  }, [onFilesSelected])

  const handleChange = useCallback((event: ChangeEvent<HTMLInputElement>) => {
    publish(event.target.files)
    // Clear the native value so picking the same file again reports a new
    // selection instead of a silent no-op.
    event.target.value = ''
  }, [publish])

  const handleDrop = useCallback((event: DragEvent<HTMLDivElement>) => {
    if (!enabled) return
    event.preventDefault()
    publish(event.dataTransfer.files)
  }, [enabled, publish])

  const openPicker = useCallback(() => {
    if (!enabled) return
    inputRef.current?.click()
  }, [enabled])

  const handleKeyDown = useCallback((event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    openPicker()
  }, [openPicker])

  return (
    <Box>
      <input
        ref={inputRef}
        id="managed-batch-file-input"
        type="file"
        multiple
        accept={ACCEPT_VALUE}
        aria-label="File selection"
        aria-describedby={describedBy}
        disabled={!enabled}
        // The visible control below is the keyboard destination; the hidden
        // native input must not become an extra, invisible tab stop.
        tabIndex={-1}
        onChange={handleChange}
        style={{ display: 'none' }}
      />
      <Paper
        role="button"
        tabIndex={enabled ? 0 : -1}
        aria-label="Choose files"
        aria-describedby={describedBy}
        aria-disabled={!enabled}
        onClick={openPicker}
        onKeyDown={handleKeyDown}
        onDragOver={(event) => { if (enabled) event.preventDefault() }}
        onDrop={handleDrop}
        sx={{
          p: 3,
          border: '2px dashed',
          borderColor: 'grey.400',
          borderRadius: 1,
          textAlign: 'center',
          cursor: enabled ? 'pointer' : 'not-allowed',
          opacity: enabled ? 1 : 0.6,
          '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: 2 },
        }}
      >
        <Typography variant="h6" color="textSecondary">
          Drag &amp; drop files here, or press Enter to choose
        </Typography>
        <Typography id={describedBy} variant="body2" color="textSecondary" sx={{ mt: 1 }}>
          {maxMembers === null
            ? '.csv or .csv.gz files. Duplicate names are uploaded separately, in this order. Review, reorder or remove them in the file list before starting.'
            : `One to ${maxMembers} .csv or .csv.gz files. Duplicate names are uploaded separately, in this order. Review, reorder or remove them in the file list before starting.`}
        </Typography>
      </Paper>
    </Box>
  )
}
