import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it } from 'vitest'
import { clearCameraFaces } from './cameraFaceCache'

describe('camera face cache', () => {
  it('removes saved crops and prevents an in-flight crop from returning after deletion', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const kept = ['media', '/api/v1/cameras/c1/faces/o1/crop']
    const camera = ['cameras', 'c1', 'face', 'o2']
    client.setQueryData(kept, new Blob(['face']))
    client.setQueryData(['cameras', 'c1', 'preview'], 'unrelated')
    let finish!: (blob: Blob) => void
    const result = client.fetchQuery({
      queryKey: camera,
      queryFn: () => new Promise<Blob>((resolve) => { finish = resolve }),
    }).catch(() => undefined)

    await clearCameraFaces(client)
    finish(new Blob(['late face']))
    await result

    expect(client.getQueryData(kept)).toBeUndefined()
    expect(client.getQueryData(camera)).toBeUndefined()
    expect(client.getQueryData(['cameras', 'c1', 'preview'])).toBe('unrelated')
  })
})
