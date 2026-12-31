import { describe, expect, it } from 'vitest'
import { appearanceLink, personLabel } from './label'

describe('personLabel', () => {
  it('is the start of the identity id, in capitals, without dashes', () => {
    expect(personLabel('3f9a2c1d-0000-4000-8000-000000000000')).toBe('Person 3F9A2C')
    expect(personLabel('i1')).toBe('Person I1')
  })

  it('is the name once the person has one, whatever the id', () => {
    expect(personLabel('i1', { display_name: 'Alice' })).toBe('Alice')
    expect(personLabel('i1', null)).toBe('Person I1')
  })

  it('differs between identities and is the same for the same identity', () => {
    const a = '3f9a2c1d-0000-4000-8000-000000000000'
    const b = '8e11b0aa-0000-4000-8000-000000000000'

    expect(personLabel(a)).toBe(personLabel(a))
    expect(personLabel(a)).not.toBe(personLabel(b))
  })
})

describe('appearanceLink', () => {
  it('leads to the image or the video, or to the camera for a camera face', () => {
    expect(appearanceLink({ source_id: 's1', source_type: 'IMAGE' })).toBe('/library/source/s1')
    expect(appearanceLink({ source_id: 'v1', source_type: 'VIDEO' })).toBe('/library/source/v1')
    expect(appearanceLink({ source_id: 'cam1', source_type: 'CAMERA' })).toBe('/cameras/cam1')
  })
})
