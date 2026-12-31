import { ApiError } from '@/api/client'

/** Someone who already has the typed name: `identity_id` is null when no face is remembered. */
export type Found = { person_id: string; identity_id: string | null }

/** Who already has the name, when that is why a name was not saved; else null. */
export const nameInUse = (error: unknown): Found[] | null =>
  error instanceof ApiError && error.code === 'PERSON_NAME_IN_USE'
    ? ((error.details?.people as Found[] | undefined) ?? [])
    : null
