import type { Query, QueryClient } from '@tanstack/react-query'

export function isCameraFaceQuery(query: Pick<Query, 'queryKey'>): boolean {
  return (
    query.queryKey[0] === 'media' ||
    (query.queryKey[0] === 'cameras' && query.queryKey[2] === 'face')
  )
}

export async function clearCameraFaces(client: QueryClient): Promise<void> {
  await client.cancelQueries({ predicate: isCameraFaceQuery })
  for (const query of client.getQueryCache().findAll({ predicate: isCameraFaceQuery })) {
    query.reset()
  }
  client.removeQueries({ predicate: (query) => isCameraFaceQuery(query) && query.getObserversCount() === 0 })
  void client.refetchQueries({ predicate: isCameraFaceQuery, type: 'active' })
}
