import { describe, expect, it, vi } from 'vitest'

import { ApiError, request } from '@/api/client'

function answer(body: string, status: number) {
  vi.stubGlobal('fetch', async () => new Response(body, { status }))
}

describe('request', () => {
  it('returns the parsed answer', async () => {
    answer('{"status":"ok"}', 200)
    await expect(request('/health')).resolves.toEqual({ status: 'ok' })
  })

  it('passes on the message and request ID from the backend', async () => {
    const error = { code: 'not_found', message: 'No such job.', details: {}, request_id: 'abc' }
    answer(JSON.stringify({ error }), 404)
    const failure = await request('/jobs/1').catch((reason: unknown) => reason)
    expect(failure).toBeInstanceOf(ApiError)
    expect(failure).toMatchObject({ status: 404, code: 'not_found', requestId: 'abc' })
    expect((failure as ApiError).message).toBe('No such job.')
  })

  it.each([
    ['the connection fails', () => vi.stubGlobal('fetch', () => Promise.reject(new TypeError()))],
    ['Vite cannot reach the API', () => answer('', 500)],
  ])('says the backend is away when %s', async (_, prepare) => {
    prepare()
    await expect(request('/health')).rejects.toMatchObject({ isOffline: true })
  })
})
