// Friendly names for the generated schema (schema.d.ts is generated from the backend; never edit it).

import type { components } from './schema'

type Schemas = components['schemas']

export type SourceSummary = Schemas['SourceSummary']
export type BatchCounts = Schemas['BatchCounts']
export type SourceDetail = Schemas['SourceDetail']
export type DeletionPending = Schemas['DeletionPending']
export type ForgetPending = Schemas['ForgetPending']
export type ProcessingRun = Schemas['ProcessingRunDetail']
export type JobBrief = Schemas['JobBrief']
export type PolicyProvenance = Schemas['PolicyProvenance']
export type IdentitySummary = Schemas['IdentitySummary']
export type PersonSummary = Schemas['PersonSummary']
export type PersonReference = Schemas['PersonReference']
export type UnresolvedFace = Schemas['UnresolvedFace']
export type FacesToName = Schemas['FacesToName']
/** Which of the faces to name: the ones clear enough to recognise, the others, the ones put aside. */
export type ShownFaces = 'clear' | 'unclear' | 'ignored'
export type Lookalikes = Schemas['Lookalikes']
export type FaceToName = Schemas['FaceToName']
export type NameFacesRequest = Omit<Schemas['NameFaces'], 'allow_same_name'> & {
  allow_same_name?: boolean // (it has a default)
}
export type NamedFaces = Schemas['Named']
export type ReprocessReview = Schemas['ReprocessReview']
export type OccurrenceSummary = Schemas['OccurrenceSummary']
export type ObservationBrief = Schemas['ObservationBrief']
export type BoundingBox = Schemas['BoundingBox']
export type SearchResponse = Schemas['SearchResponse']
export type FaceSearchResponse = Schemas['FaceSearchResponse']
export type SearchCrop = Schemas['SearchCrop']
export type FaceAnswer = Schemas['FaceAnswer']
export type ExportResult = Schemas['ExportResult']
export type ImportRequest = Schemas['ImportRequest']
export type CameraSummary = Schemas['CameraSummary']
export type CameraSession = Schemas['SessionStatus']
export type CaptureDevice = Schemas['CaptureDeviceModel']
export type HistoryDeleted = Schemas['HistoryDeleted']
export type DownloadProgress = Schemas['DownloadProgress']

export interface Page<T> {
  items: T[]
  page: { next_cursor: string | null; has_more: boolean }
}

export interface ModelFile {
  name: string
  size_bytes: number
  sha256: string
}

/** The face models the app needs and whether they are installed (`/runtime/models`). */
export interface ModelsState {
  package_key: string
  installed: boolean
  licence: string
  source_url: string
  files: ModelFile[]
}

export interface ModeOption {
  mode: 'ASSISTED' | 'AUTOMATIC'
  description: string
  policy: Record<string, unknown>
}

/** How automatic recognition is: NONE before a choice, CUSTOM for a policy the owner made. */
export interface ModeState {
  mode: 'NONE' | 'ASSISTED' | 'AUTOMATIC' | 'CUSTOM'
  options: ModeOption[]
}

export interface Readiness {
  state: string
  capabilities?: Record<string, string>
  failure?: string
}

/** The one error shape every failing request returns (`ErrorEnvelope`). */
export interface ErrorBody {
  code: string
  message: string
  details: Record<string, unknown> | null
  retryable: boolean
  diagnostic_id: string | null
}
