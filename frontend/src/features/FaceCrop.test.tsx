import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { crop } from '@/test/fixtures'
import { renderWithBackend } from '@/test/harness'
import { CroppedImage, ObservationFace } from './FaceCrop'

const middle = { x: 0.25, y: 0.5, width: 0.25, height: 0.25 }

function faceImage(box = middle) {
  render(<CroppedImage url="blob:one" box={box} label="face" />)
  return screen.getByRole('img', { name: 'face' })
}

function loaded(image: HTMLElement, width: number, height: number) {
  Object.defineProperty(image, 'naturalWidth', { value: width, configurable: true })
  Object.defineProperty(image, 'naturalHeight', { value: height, configurable: true })
  fireEvent.load(image)
}

describe('CroppedImage', () => {
  it('shows the plain image, undistorted, until it knows the image size', () => {
    const image = faceImage()

    expect(image).toHaveStyle({ width: '96px', height: '96px', objectFit: 'cover' })
  })

  it('scales and shifts the image so the box fills the tile, in proportion', () => {
    const image = faceImage()

    loaded(image, 1000, 800) // the box is 250 x 200 px: the 96 px tile is filled by its longer side

    const scale = 96 / 250
    const px = (value: string) => Number.parseFloat(value)
    expect(px(image.style.width)).toBeCloseTo(1000 * scale)
    expect(px(image.style.height)).toBeCloseTo(800 * scale)
    expect(px(image.style.marginLeft)).toBeCloseTo(-(0.25 * 1000 * scale) + (96 - 250 * scale) / 2)
    expect(px(image.style.marginTop)).toBeCloseTo(-(0.5 * 800 * scale) + (96 - 200 * scale) / 2)
  })

  it('stays plain when the browser reports no size', () => {
    const image = faceImage()

    loaded(image, 0, 0)

    expect(image).toHaveStyle({ width: '96px', height: '96px', objectFit: 'cover' })
    expect(image.style.maxWidth).toBe('') // none of the crop's styling was applied
    expect(image.style.marginLeft).toBe('')
  })

  it('centres a face that is taller than it is wide', () => {
    const image = faceImage({ x: 0.5, y: 0.25, width: 0.1, height: 0.25 })

    loaded(image, 1000, 800) // the face is 100 x 200 px: the tile is filled by its height

    const scale = 96 / 200
    const px = (value: string) => Number.parseFloat(value)
    expect(px(image.style.marginLeft)).toBeCloseTo(-(0.5 * 1000 * scale) + (96 - 100 * scale) / 2)
    expect(px(image.style.marginTop)).toBeCloseTo(-(0.25 * 800 * scale))
  })

  it("does not apply one image's size to another when the tile is reused", () => {
    const { rerender } = render(<CroppedImage url="blob:one" box={middle} label="face" />)
    const image = screen.getByRole('img', { name: 'face' })
    loaded(image, 1000, 800)
    expect(image.style.maxWidth).toBe('none') // sized for the first image

    rerender(<CroppedImage url="blob:two" box={middle} label="face" />)

    expect(image.style.maxWidth).toBe('') // not sized until it has been measured itself
    expect(image).toHaveStyle({ width: '96px', height: '96px' })
  })
})

describe('ObservationFace', () => {
  it('loads the face alone, never the whole picture it is in', async () => {
    const { calls } = renderWithBackend(
      <ObservationFace face={{ face_crop: crop('s1', 'ob1') }} label="face" />,
      [],
    )

    expect(await screen.findByRole('img', { name: 'face' })).toBeInTheDocument()
    expect(calls.map((call) => call.path)).toEqual(['/api/v1/sources/s1/faces/ob1/crop'])
  })
})
