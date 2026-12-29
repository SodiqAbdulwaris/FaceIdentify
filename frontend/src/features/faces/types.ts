import type { FaceToName, Lookalikes } from '@/api/types'

export type Suggested = NonNullable<Lookalikes['suggested']>

/** What is drawn: a group of lookalikes, or one face on its own (a face taken out of a group). */
export interface Card {
  id: string
  suggested: Suggested | null
  faces: FaceToName[]
}
