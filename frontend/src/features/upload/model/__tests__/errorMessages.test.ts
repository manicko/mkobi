import { describe, it, expect } from 'vitest'
import { ErrorCode } from '../../../../shared/types/enums'
import { getErrorMessage, sharedErrorMessages } from '../../../../shared/api/errorMessages'
import { getFeatureErrorMessage } from '../../../../shared/api/errorSurfaces'
import { uploadErrorCopy, uploadErrorMessages } from '../errorMessages'
// Side-effect import: the upload API boundary registers the pure map under the
// `upload` scope, which is the path production uses.
import '../../api/uploadApi'

/**
 * The upload feature names its own context, never a deployment limit.
 *
 * A size bound is policy: the effective one is read from the capability, and a
 * refusal is rendered from the reviewed server detail where one is published.
 * The feature map therefore must not fabricate a number of its own.
 */
describe('uploadErrorMessages', () => {
  it('contains the upload error codes that have a fixed sentence', () => {
    expect(uploadErrorMessages[ErrorCode.FILE_UPLOAD_ERROR]).toBe('Failed to upload file. Please try again.')
    expect(uploadErrorMessages[ErrorCode.INVALID_FILE_TYPE]).toBe('Invalid file type. Only CSV and GZIP files are allowed.')
    expect(uploadErrorMessages[ErrorCode.FILE_PROCESSING_ERROR]).toBe('File processing error. Please check the data format.')
    expect(uploadErrorMessages[ErrorCode.PROCESSING_FAILED]).toBe('Failed to process file. Please contact the administrator.')
    expect(uploadErrorMessages[ErrorCode.PROCESSING_IN_PROGRESS]).toBe('File is already being processed. Please wait for completion.')
    expect(uploadErrorMessages[ErrorCode.UPLOAD_STORAGE_UNAVAILABLE]).toBe(
      'Server storage is temporarily unavailable. Wait a moment, then retry the upload.',
    )
    expect(uploadErrorMessages[ErrorCode.UPLOAD_QUEUE_UNAVAILABLE]).toBe(
      'The server is busy processing uploads. Wait a moment, then retry the upload.',
    )
  })

  it('claims no size limit of its own for FILE_TOO_LARGE', () => {
    expect(uploadErrorMessages[ErrorCode.FILE_TOO_LARGE]).toBeUndefined()
    for (const message of Object.values(uploadErrorMessages)) {
      expect(message).not.toMatch(/\d+\s*(MB|MiB|GB|GiB)/i)
    }
  })

  it('falls back to the neutral shared sentence, which distinguishes no observed cap', () => {
    expect(getErrorMessage(ErrorCode.FILE_TOO_LARGE)).toBe(sharedErrorMessages[ErrorCode.FILE_TOO_LARGE])
    expect(getErrorMessage(ErrorCode.FILE_TOO_LARGE)).toBe('File too large')
    expect(uploadErrorCopy(ErrorCode.FILE_TOO_LARGE, null)).toBe('File too large')
    expect(uploadErrorCopy(ErrorCode.FILE_TOO_LARGE, '   ')).toBe('File too large')
  })

  it('uses the reviewed server detail as the observed cap when one is published', () => {
    expect(uploadErrorCopy(ErrorCode.FILE_TOO_LARGE, ' Compressed member limit exceeded. '))
      .toBe('Compressed member limit exceeded.')
  })

  it('keeps the feature sentence for codes that are not a policy refusal', () => {
    expect(uploadErrorCopy(ErrorCode.INVALID_FILE_TYPE, 'Server detail')).toBe(
      'Invalid file type. Only CSV and GZIP files are allowed.',
    )
  })

  it('is registered under the upload scope at the upload API boundary', () => {
    expect(getFeatureErrorMessage(ErrorCode.FILE_PROCESSING_ERROR, 'upload'))
      .toBe('File processing error. Please check the data format.')
  })
})
