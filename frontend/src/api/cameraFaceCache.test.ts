import { QueryClient, QueryObserver } from '@tanstack/react-query'
import { describe, expect, it } from 'vitest'
import { clearCameraFaces } from './cameraFaceCache'

describe('camera face cache', () => {
  it('removes saved crops and prevents an in-flight crop from returning after deletion', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const kept = ['media', '/api/v1/cameras/c1/faces/o1/crop']
    const camera = ['cameras', 'c1', 'face', 'o2']
    client.setQueryData(kept, new Blob(['face']))
    let deleted = false
    const observer = new QueryObserver(client, { queryKey: kept, queryFn: async () => {
      if (deleted) throw new Error('deleted')
      return new Blob(['face'])
    }, staleTime: Infinity, retry: false })
    const unsubscribe = observer.subscribe(() => undefined)
    expect(observer.getCurrentResult().data).toBeInstanceOf(Blob)
    client.setQueryData(['cameras', 'c1', 'preview'], 'unrelated')
    let finish!: (blob: Blob) => void
    const result = client.fetchQuery({
      queryKey: camera,
      queryFn: () => new Promise<Blob>((resolve) => { finish = resolve }),
    }).catch(() => undefined)

    deleted = true
    await clearCameraFaces(client)
    finish(new Blob(['late face']))
    await result

    expect(client.getQueryData(kept)).toBeUndefined()
    expect(observer.getCurrentResult().data).toBeUndefined()
    unsubscribe()
    expect(client.getQueryData(camera)).toBeUndefined()
    expect(client.getQueryData(['cameras', 'c1', 'preview'])).toBe('unrelated')
  })
})
