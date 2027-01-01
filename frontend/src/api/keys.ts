// One place for query keys, so what an event invalidates and what a screen reads cannot drift.

export const keys = {
  readiness: ['readiness'] as const,
  models: ['runtime', 'models'] as const,
  recognitionMode: ['runtime', 'recognition-mode'] as const,
  sources: ['sources'] as const,
  recycledSources: ['sources', 'recycled'] as const, // under `sources`: one invalidation covers both
  batch: ['sources', 'batch'] as const, // under `sources`: an event that refreshes the list does it
  source: (id: string) => ['source', id] as const,
  sourceRuns: (id: string) => ['source', id, 'runs'] as const,
  sourceUnresolved: (id: string) => ['source', id, 'unresolved'] as const,
  sourceReviews: (id: string) => ['source', id, 'reviews'] as const,
  sourceOccurrences: (id: string) => ['source', id, 'occurrences'] as const,
  sourceMedia: (id: string) => ['source', id, 'media'] as const,
  sourcePreview: (id: string) => ['source', id, 'preview'] as const,
  run: (id: string) => ['run', id] as const,
  runs: ['runs'] as const,
  latestRun: ['runs', 'latest'] as const,
  facesToName: ['faces-to-name'] as const,
  facesShown: (show: string) => ['faces-to-name', show] as const, // (one invalidation covers all)
  identities: ['identities'] as const,
  people: ['people'] as const,
  faceSearch: (id: number) => ['search', 'face', id] as const, // (under `search`: events refresh it)
  peopleSearch: (q: string) => ['search', 'people', q] as const,
  search: (q: string, recycled: string) => ['search', q, recycled] as const,
  identity: (id: string) => ['identity', id] as const,
  identityOccurrences: (id: string) => ['identity', id, 'occurrences'] as const,
  cameras: ['cameras'] as const,
  cameraDevices: ['cameras', 'devices'] as const,
  cameraPreview: (id: string) => ['cameras', id, 'preview'] as const,
  cameraFace: (id: string, observationId: string) =>
    ['cameras', id, 'face', observationId] as const,
}
