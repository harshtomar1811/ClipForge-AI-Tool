import type { components } from '@/api/schema'

/** Every data type of the API, generated from the backend. */
export type Schemas = components['schemas']

/** A failed request, with the message the backend wrote for people. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null
  readonly details: Record<string, unknown>

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string | null = null,
    details: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
    this.details = details
  }

  /** True when the backend itself could not be reached. */
  get isOffline() {
    return this.code === 'offline'
  }
}

const OFFLINE_MESSAGE =
  'The backend is not answering. Check the terminal where you started ClipForge.'

function isErrorBody(body: unknown): body is Schemas['ErrorBody'] {
  return typeof body === 'object' && body !== null && 'error' in body
}

/** Turns a failed answer into an error with the backend's own message. */
export function toApiError(status: number, body: unknown) {
  if (isErrorBody(body)) {
    const { code, message, request_id, details } = body.error
    return new ApiError(status, code, message, request_id, details)
  }
  // An answer without our error shape comes from Vite, which could not reach the API.
  return new ApiError(status, 'offline', OFFLINE_MESSAGE)
}

/** Calls the API and returns the parsed answer, or throws an ApiError. */
export async function request<Result>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
    body?: unknown
    signal?: AbortSignal
    keepalive?: boolean
  } = {},
): Promise<Result> {
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method: options.method ?? 'GET',
      headers: options.body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
      keepalive: options.keepalive,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'offline', OFFLINE_MESSAGE)
  }

  const body: unknown = await response.json().catch(() => null)
  if (response.ok) return body as Result
  throw toApiError(response.status, body)
}
