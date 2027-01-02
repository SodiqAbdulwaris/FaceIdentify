// The operations the screens use, typed by the generated schema. One function per operation.

import type { ApiClient } from './client'
import type {
  BatchCounts,
  DeletionPending,
  DownloadProgress,
  FacesToName,
  ForgetPending,
  IdentitySummary,
  ExportResult,
  ImportRequest,
  OccurrenceSummary,
  ModelsState,
  ModeState,
  NameFacesRequest,
  NamedFaces,
  Page,
  FaceSearchResponse,
  CameraSession,
  CameraSummary,
  CaptureDevice,
  HistoryDeleted,
  SearchResponse,
  ShownFaces,
  ReprocessReview,
  UnresolvedFace,
  PersonSummary,
  ProcessingRun,
  Readiness,
  SourceDetail,
  SourceSummary,
} from './types'

const V1 = '/api/v1'

export const endpoints = (api: ApiClient) => ({
  readiness: () => api.get<Readiness>('/readiness'),

  models: () => api.get<ModelsState>(`${V1}/runtime/models`),
  installModels: (path: string) => api.post<ModelsState>(`${V1}/runtime/models/install`, { path }),
  downloadModels: () =>
    api.post<ModelsState>(`${V1}/runtime/models/download`, { accept_research_terms: true }),
  modelDownloadProgress: () => api.get<DownloadProgress>(`${V1}/runtime/models/download/progress`),
  retryFfmpeg: () => api.post<{ available: boolean }>(`${V1}/runtime/ffmpeg/retry`),
  recognitionMode: () => api.get<ModeState>(`${V1}/runtime/recognition-mode`),
  chooseRecognitionMode: (mode: string, shownVersion: string) =>
    api.put<ModeState>(`${V1}/runtime/recognition-mode`, { mode, shown_version: shownVersion }),

  listSources: (cursor?: string, state: 'ACTIVE' | 'RECYCLED' = 'ACTIVE') =>
    api.get<Page<SourceSummary>>(`${V1}/sources`, { state, cursor, limit: 50 }),
  getSource: (id: string) => api.get<SourceDetail>(`${V1}/sources/${id}`),
  recycleSource: (id: string) => api.delete(`${V1}/sources/${id}`),
  restoreSource: (id: string) => api.post<SourceDetail>(`${V1}/sources/${id}/restore`),
  deleteSourcePermanently: (id: string) =>
    api.command<DeletionPending>(`${V1}/sources/${id}/permanent-delete`),
  importSource: (request: ImportRequest) => api.post<SourceDetail>(`${V1}/sources/import`, request),
  /** A copy of the original in a folder of the user's; never over a file that is there. */
  exportSource: (id: string, folder: string) =>
    api.post<ExportResult>(`${V1}/sources/${id}/export`, { folder }),
  sourceMedia: (id: string) => api.blob(`${V1}/sources/${id}/media`),
  /** The same image, small: for a list of many. */
  sourcePreview: (id: string) => api.blob(`${V1}/sources/${id}/preview`),
  /** A picture the backend gave the address of (a face's). */
  media: (url: string) => api.blob(url),
  sourceOccurrences: (id: string, cursor?: string) =>
    api.get<Page<OccurrenceSummary>>(`${V1}/sources/${id}/occurrences`, { cursor, limit: 200 }),
  sourceRuns: (id: string, cursor?: string) =>
    api.get<Page<ProcessingRun>>(`${V1}/sources/${id}/processing-runs`, { cursor, limit: 50 }),
  processSource: (id: string) => api.post<ProcessingRun>(`${V1}/sources/${id}/process`),
  /** With `since`, also this batch: the pictures queued after that time. */
  batchCounts: (since?: string | null) =>
    api.get<BatchCounts>(`${V1}/processing/batch`, { since: since ?? undefined }),
  startBatch: () => api.post<BatchCounts>(`${V1}/processing/batch/start`),
  stopBatch: () => api.post<BatchCounts>(`${V1}/processing/batch/stop`),
  reprocessSource: (id: string) => api.post<ProcessingRun>(`${V1}/sources/${id}/reprocess`),
  reprocessReviews: (id: string) =>
    api.get<{ items: ReprocessReview[] }>(`${V1}/sources/${id}/reprocess-reviews`),
  recheckSource: (id: string) => api.post<SourceDetail>(`${V1}/sources/${id}/recheck`),
  relinkSource: (id: string, path: string) =>
    api.post<SourceDetail>(`${V1}/sources/${id}/relink`, { path }),

  search: (q: string, recycled: 'include' | 'exclude' = 'exclude') =>
    api.get<SearchResponse>(`${V1}/search`, { q, recycled }),
  searchPeople: (q: string) =>
    api.get<SearchResponse>(`${V1}/search`, { q, types: 'people,identities' }),

  /** Start what a face search needs, so that the first one does not wait for it. */
  warmFaceSearch: () => api.command<null>(`${V1}/search/face/warm`),
  searchFaceByPath: (path: string) =>
    api.post<FaceSearchResponse>(`${V1}/search/face?include_crops=true`, { path }),
  searchFace: (picture: Blob) =>
    api.upload<FaceSearchResponse>(`${V1}/search/face?include_crops=true`, picture),

  listRuns: (cursor?: string, limit = 50) =>
    api.get<Page<ProcessingRun>>(`${V1}/processing-runs`, { cursor, limit }),
  getRun: (id: string) => api.get<ProcessingRun>(`${V1}/processing-runs/${id}`),
  cancelRun: (id: string) => api.post<ProcessingRun>(`${V1}/processing-runs/${id}/cancel`),
  retryRun: (id: string) => api.post<ProcessingRun>(`${V1}/processing-runs/${id}/retry`),
  pauseJob: (id: string) => api.post<ProcessingRun>(`${V1}/jobs/${id}/pause`),
  resumeJob: (id: string) => api.post<ProcessingRun>(`${V1}/jobs/${id}/resume`),

  listIdentities: (cursor?: string) =>
    api.get<Page<IdentitySummary>>(`${V1}/identities`, { cursor, limit: 50 }),
  getIdentity: (id: string) => api.get<IdentitySummary>(`${V1}/identities/${id}`),
  unresolvedFaces: (sourceId: string) =>
    api.get<{ items: UnresolvedFace[] }>(`${V1}/sources/${sourceId}/unresolved-faces`),
  resolveFace: (representationId: string, identityId: string | null) =>
    api.post<OccurrenceSummary>(`${V1}/representations/${representationId}/resolve`, {
      identity_id: identityId,
    }),
  facesToName: (offset: number, limit: number, show: ShownFaces = 'clear') =>
    api.get<FacesToName>(`${V1}/faces-to-name`, { offset, limit, show }),
  ignoreFaces: (representationIds: string[], ignored: boolean) =>
    api.command<null>(`${V1}/faces-to-name/ignore`, {
      representation_ids: representationIds,
      ignored,
    }),
  nameFaces: (request: NameFacesRequest) =>
    api.post<NamedFaces>(`${V1}/faces-to-name/name`, request),
  mergeIdentities: (loser: IdentitySummary, survivor: IdentitySummary) =>
    api.post<IdentitySummary>(`${V1}/identities/merge`, {
      identities: [
        { id: loser.id, revision: loser.revision },
        { id: survivor.id, revision: survivor.revision },
      ],
      preferred_identity_id: survivor.id,
    }),
  splitFaces: (identity: IdentitySummary, occurrenceIds: string[]) =>
    api.post<IdentitySummary>(`${V1}/identities/${identity.id}/split`, {
      occurrence_ids: occurrenceIds,
      expected_revision: identity.revision,
    }),
  forgetIdentity: (identity: IdentitySummary) =>
    api.command<ForgetPending>(`${V1}/identities/${identity.id}/forget`, {
      expected_revision: identity.revision,
    }),
  forgetPerson: (personId: string) => api.command<ForgetPending>(`${V1}/people/${personId}/forget`),
  confirmFace: (occurrenceId: string, expectedIdentityId: string) =>
    api.post<OccurrenceSummary>(`${V1}/occurrences/${occurrenceId}/confirm`, {
      expected_identity_id: expectedIdentityId,
    }),
  moveFace: (occurrenceId: string, expectedIdentityId: string, identityId: string | null) =>
    api.post<OccurrenceSummary>(`${V1}/occurrences/${occurrenceId}/reassign`, {
      expected_identity_id: expectedIdentityId,
      identity_id: identityId,
    }),
  listPeople: (cursor?: string) =>
    api.get<Page<PersonSummary>>(`${V1}/people`, { cursor, limit: 50 }),
  // `allowSame`: a different person who shares a name with someone already in the library
  nameIdentity: (identityId: string, displayName: string, allowSame?: boolean) =>
    api.post<PersonSummary>(`${V1}/people`, {
      display_name: displayName,
      identity_id: identityId,
      ...(allowSame ? { allow_same_name: true } : {}),
    }),
  assignIdentity: (personId: string, identityId: string) =>
    api.post<PersonSummary>(`${V1}/people/${personId}/assign-identity`, {
      identity_id: identityId,
    }),
  renamePerson: (
    personId: string,
    displayName: string,
    expectedRevision: number,
    allowSame?: boolean,
  ) =>
    api.patch<PersonSummary>(`${V1}/people/${personId}`, {
      display_name: displayName,
      expected_revision: expectedRevision,
      ...(allowSame ? { allow_same_name: true } : {}),
    }),
  cameraDevices: () => api.get<CaptureDevice[]>(`${V1}/cameras/devices`),
  listCameras: () => api.get<CameraSummary[]>(`${V1}/cameras`),
  addCamera: (displayName: string, device: CaptureDevice) =>
    api.post<CameraSummary>(`${V1}/cameras`, {
      display_name: displayName,
      device_name: device.name,
      device_path: device.path,
    }),
  removeCamera: (id: string, withHistory: boolean) =>
    api.command<DeletionPending>(
      `${V1}/cameras/${id}${withHistory ? '?history=true' : ''}`,
      undefined,
      'DELETE',
    ),
  startCamera: (id: string) => api.post<CameraSession>(`${V1}/cameras/${id}/start`),
  stopCamera: (id: string) => api.post<CameraSession>(`${V1}/cameras/${id}/stop`),
  searchWithCamera: (id: string) =>
    api.post<FaceSearchResponse>(`${V1}/cameras/${id}/search?include_crops=true`),
  cameraPreview: (id: string) => api.blob(`${V1}/cameras/${id}/preview`),
  cameraFace: (id: string, observationId: string) =>
    api.blob(`${V1}/cameras/${id}/faces/${observationId}/crop`),
  deleteCameraHistory: (
    id: string,
    selection: { occurrence_ids?: string[]; start_ms?: number; end_ms?: number },
  ) => api.post<HistoryDeleted>(`${V1}/cameras/${id}/history/delete`, selection),
  identityOccurrences: (id: string, cursor?: string) =>
    api.get<Page<OccurrenceSummary>>(`${V1}/identities/${id}/occurrences`, { cursor, limit: 50 }),
})

export type Endpoints = ReturnType<typeof endpoints>
