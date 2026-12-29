import type { FaceToName, Lookalikes } from '@/api/types'

export type Suggested = NonNullable<Lookalikes['suggested']>

/** What is drawn: a group of lookalikes, or one face on its own (a face taken out of a group). */
export interface Card {
  id: string
  suggested: Suggested | null
  faces: FaceToName[]
  /** Names this card and what a person has done in it (typed name, pick). It changes when a face
   * the card did not show appears in it, and not when a face is taken out. */
  key: string
}
