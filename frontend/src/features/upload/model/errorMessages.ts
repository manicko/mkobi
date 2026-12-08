import { ErrorCode } from '../../../shared/types/enums'
import { getErrorMessage } from '../../../shared/api/errorMessages'

/**
 * Upload feature error message map with English strings.
 *
 * Contains error codes specific to file upload and processing. Deliberately
 * absent: ``FILE_TOO_LARGE``. A size limit is deployment policy, so the copy
 * must never claim a number of its own — the reviewed server detail is shown
 * where it exists, and the neutral shared fallback ("File too large") is used
 * where it does not. The effective size bounds are read from the capability
 * and shown beside the file picker.
 *
 * The pure map is registered under the `upload` scope by the upload API
 * boundary (`api/uploadApi.ts`), so it is present exactly when the feature
 * loads.
 */
export const uploadErrorMessages: Partial<Record<ErrorCode, string>> = {
  [ErrorCode.FILE_UPLOAD_ERROR]: 'Failed to upload file. Please try again.',
  [ErrorCode.INVALID_FILE_TYPE]: 'Invalid file type. Only CSV and GZIP files are allowed.',
  [ErrorCode.FILE_PROCESSING_ERROR]: 'File processing error. Please check the data format.',
  [ErrorCode.PROCESSING_FAILED]: 'Failed to process file. Please contact the administrator.',
  [ErrorCode.PROCESSING_IN_PROGRESS]: 'File is already being processed. Please wait for completion.',
  [ErrorCode.UPLOAD_STORAGE_UNAVAILABLE]:
    'Server storage is temporarily unavailable. Wait a moment, then retry the upload.',
  [ErrorCode.UPLOAD_QUEUE_UNAVAILABLE]:
    'The server is busy processing uploads. Wait a moment, then retry the upload.',
}

/**
 * The sentence one failed upload renders.
 *
 * A size refusal names deployment policy, so only the reviewed server detail
 * may state it; the neutral shared fallback is used when the producer published
 * none. Every other code keeps the feature sentence, with the server detail as
 * the last resort.
 */
export function uploadErrorCopy(code: ErrorCode, detail?: string | null): string {
  const reviewed = typeof detail === 'string' && detail.trim().length > 0 ? detail.trim() : null
  if (code === ErrorCode.FILE_TOO_LARGE) {
    return reviewed ?? getErrorMessage(code)
  }
  return getErrorMessage(code, uploadErrorMessages, reviewed ?? undefined)
}
