import type { Query, QueryClient } from '@tanstack/react-query'

export function isCameraFaceQuery(query: Pick<Query, 'queryKey'>): boolean {
  return (
    query.queryKey[0] === 'media' ||
    (query.queryKey[0] === 'cameras' && query.queryKey[2] === 'face')
  )
}

export async function clearCameraFaces(client: QueryClient): Promise<void> {
  await client.cancelQueries({ predicate: isCameraFaceQuery })
  client.removeQueries({ predicate: isCameraFaceQuery })
}
