/**
 * Public surface of the upload feature.
 *
 * The managed-ingestion controller (015) and the state/persistence cores it
 * builds on are the Agent-First parity anchor for the batch workflow: the
 * dashboard host (024), the managed dialog (020/021) and any programmatic
 * caller import the same commands from here.
 *
 * This module is the only static entry the dashboard feature may import from:
 * `shared/__tests__/layering.test.ts` rejects any dashboards → upload import
 * that bypasses it, and rejects every upload → dashboards import. The standalone
 * legacy `UploadModal` is intentionally not re-exported here — it is loaded via
 * a lazy dynamic import so its chunk stays narrow and never pulls the managed
 * dialog in; the layering test sanctions exactly that one lazy boundary.
 */

export {
  ADMISSION_LIMITS,
  ADMISSION_TRAVEL_ALLOWANCE_MS,
  COMMAND_TIMEOUTS,
  OBSERVATION_LIMITS,
  activeManagedBatchLaneCount,
  admissionBudgetMs,
  anchoredAdmissionDeadline,
  createManagedBatchController,
  managedBatchStatusKey,
  type ManagedBatchApiPort,
  type ManagedBatchCapabilityAnnouncement,
  type ManagedBatchCapabilityView,
  type ManagedBatchClearedCommand,
  type ManagedBatchClearCommands,
  type ManagedBatchClearConfirmation,
  type ManagedBatchClearEvent,
  type ManagedBatchClearRequest,
  type ManagedBatchCommandReason,
  type ManagedBatchCommandResult,
  type ManagedBatchCommandTimeouts,
  type ManagedBatchConfirmationCommands,
  type ManagedBatchController,
  type ManagedBatchControllerIdentity,
  type ManagedBatchControllerPorts,
  type ManagedBatchCreateRefused,
  type ManagedBatchCreated,
  type ManagedBatchCreateResult,
  type ManagedBatchDraftSuccess,
  type ManagedBatchFailure,
  type ManagedBatchFailureKind,
  type ManagedBatchFaultKind,
  type ManagedBatchLoadedCommand,
  type ManagedBatchLoadOptions,
  type ManagedBatchMemberTransfer,
  type ManagedBatchMemberTransferState,
  type ManagedBatchObservationCommands,
  type ManagedBatchObservationSignal,
  type ManagedBatchObservationSnapshot,
  type ManagedBatchObservationStop,
  type ManagedBatchPhase,
  type ManagedBatchReconciliationCommands,
  type ManagedBatchRefusalReason,
  type ManagedBatchRequestOptions,
  type ManagedBatchSnapshot,
  type ManagedBatchStatusKey,
  type ManagedBatchStoppedCommand,
  type ManagedBatchStopOutcome,
  type ManagedBatchUploadProgress,
} from './model/useManagedBatchController'

export {
  MAX_BATCH_FILENAME_LENGTH,
  batchInputs,
  decodeBatchStatusCode,
  decodeMemberStatusCode,
  draftFileMember,
  draftMemberId,
  draftMembersFromFiles,
  isBatchTerminal,
  isDraftReadyToStart,
  isFileExtension,
  isLoadEnabled,
  isStopEnabled,
  isTransferred,
  resolveBatchInventory,
  resolveBatchView,
  resolveOverlapReport,
  type BatchClock,
  type BatchDraftMember,
  type BatchDraftRefusalReason,
  type BatchDraftResult,
  type BatchInventoryResult,
  type BatchOverlapLevel,
  type BatchOverlapView,
  type BatchPhase,
  type BatchStatusCode,
  type BatchViewResult,
  type BatchViewSuccess,
  type ManagedBatchUploadPolicy,
} from './model/managedBatchState'

export {
  BatchCapabilityContractError,
  batchCapabilitiesApi,
  batchCapabilitiesPath,
  capabilityCacheKey,
  capabilityPolicy,
  parseBatchCapabilities,
  readBatchCapabilities,
  type BatchCapabilities,
  type BatchCapabilityReadResult,
  type BatchCapabilityRequestOptions,
} from './api/batchCapabilitiesApi'

export {
  BATCH_WRITE_INTENT_VERSION,
  BATCH_WRITE_STAGES,
  BatchWriteIntentStorageError,
  BatchWriteIntentValidationError,
  batchWriteIntentStorageKey,
  clearBatchWriteIntent,
  pendingWriteStages,
  readBatchWriteIntent,
  recordBatchWriteIntent,
  recordBatchWriteStage,
  resolveBatchWriteIntent,
  type BatchWriteIntentIdentity,
  type BatchWriteIntentRead,
  type BatchWriteIntentRecord,
  type BatchWriteIntentResolution,
  type BatchWriteStage,
  type BatchWriteUncertain,
} from './model/managedBatchPersistence'

// ---------------------------------------------------------------------------
// Managed UI (020/021). Presentation over the controller above; no component
// creates a controller or imports the batch API layer.
// ---------------------------------------------------------------------------

export { BatchFileDropzone, type BatchFileDropzoneProps } from './ui/BatchFileDropzone'
export { BatchProgress, type BatchProgressProps } from './ui/BatchProgress'
export {
  filterImportMonitorRows,
  importMonitorRowHasError,
  importMonitorStatusTitle,
  isManagedDraftFrozen,
} from './ui/importMonitorFormat'
export {
  ManagedBatchUploadModal,
  type ManagedBatchUploadModalProps,
} from './ui/ManagedBatchUploadModal'
