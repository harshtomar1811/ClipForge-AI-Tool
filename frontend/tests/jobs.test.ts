import { describe, expect, it } from 'vitest'

import { pollingInterval } from '@/api/jobs'

import { makeJob } from './helpers'

describe('pollingInterval', () => {
  it('stops asking when nothing is running', () => {
    expect(pollingInterval(undefined)).toBe(false)
    expect(pollingInterval([])).toBe(false)
    expect(pollingInterval([makeJob({ status: 'completed' })])).toBe(false)
  })

  it('asks every 2 seconds while a job is waiting or running', () => {
    expect(pollingInterval([makeJob({ status: 'pending' })])).toBe(2_000)
    expect(pollingInterval([makeJob({ status: 'processing' })])).toBe(2_000)
  })

  it('asks faster while a job is stopping', () => {
    const stopping = makeJob({ status: 'processing', cancel_requested: true })
    expect(pollingInterval([makeJob({ status: 'pending' }), stopping])).toBe(500)
  })
})
