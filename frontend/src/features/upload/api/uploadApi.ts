import { useQuery } from '@tanstack/react-query'
import axiosInstance from '../../../shared/api/axiosInstance'
import { registerFeatureErrorMessages } from '../../../shared/api/errorSurfaces'
import type { UploadResponse, ProcessingStatusResponse, ProcessingResult } from '../../../shared/types/api.types'
import { UploadMode, ProcessingStatus } from '../../../shared/types/enums'
import { uploadErrorMessages } from '../model/errorMessages'

// The upload feature owns its error wording: register the pure map at this API
// boundary so it is present exactly when the feature loads, never as a global
// side effect. Every request below carries the same scope for the interceptor.
registerFeatureErrorMessages('upload', uploadErrorMessages)

export const uploadApi = {
  uploadFile: async (
    dashboardId: string,
    file: File,
    mode: UploadMode = UploadMode.OVERWRITE,
    onProgress?: (percent: number) => void
  ): Promise<UploadResponse> => {
    const formData = new FormData()
    formData.append('file', file)

    const response = await axiosInstance.post<UploadResponse>(
      `/upload/${dashboardId}`,
      formData,
      {
        params: { mode },
        headers: { 'Content-Type': 'multipart/form-data' },
        errorScope: 'upload',
        onUploadProgress: (progressEvent: { loaded: number; total?: number }) => {
          if (onProgress && progressEvent.total) {
            const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total)
            onProgress(percent)
          }
        },
      }
    )
    return response.data
  },

  getProcessingStatus: async (logId: string): Promise<ProcessingStatusResponse> => {
    const response = await axiosInstance.get<ProcessingStatusResponse>(
      `/upload/status/${logId}`, { errorScope: 'upload' },
    )
    return response.data
  },

  getProcessingResult: async (logId: string): Promise<ProcessingResult> => {
    const response = await axiosInstance.get<ProcessingResult>(
      `/upload/result/${logId}`, { errorScope: 'upload' },
    )
    return response.data
  },
}

// Hook for polling processing status
export function useProcessingStatus(logId: string | null, enabled: boolean = true) {
  return useQuery({
    queryKey: ['processingStatus', logId],
    queryFn: () => uploadApi.getProcessingStatus(logId!),
    enabled: enabled && !!logId,
    refetchInterval: (query) => {
      // Stop polling when processing is complete or failed
      const data = query.state.data
      if (data?.status === ProcessingStatus.COMPLETED || data?.status === ProcessingStatus.FAILED) {
        return false
      }
      return 2000 // Poll every 2 seconds
    },
  })
}
