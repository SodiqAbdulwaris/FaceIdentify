import type { FaceToName, Lookalikes } from '@/api/types'

export type Suggested = NonNullable<Lookalikes['suggested']>

/** What is drawn: a group of lookalikes, or one face on its own (a face taken out of a group). */
export interface Card {
  id: string
  suggested: Suggested | null
  faces: FaceToName[]
  /** The faces this card shows before any is taken out: when they change on a reload (a face the
   * server added, or one an overlap between pages stopped hiding) it is a new card. */
  origin: string
}

/** What a pick and a React key stand for: this card, with these faces. */
export const cardKey = (card: Card) => `${card.id}@${card.origin}`
