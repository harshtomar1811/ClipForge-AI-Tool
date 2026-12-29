import { createServer, request, type Server } from 'node:http'
import { connect, Socket, type AddressInfo } from 'node:net'

import { afterEach, beforeEach, expect, it } from 'vitest'

import { patientAgent } from '../dev/patientAgent.ts'

let server: Server
let asked: string[]

beforeEach(async () => {
  asked = []
  server = createServer((question, answer) => {
    let body = ''
    question.on('data', (part) => (body += part))
    question.on('end', () => {
      asked.push(`${question.method} ${body}`)
      answer.end('done')
    })
  })
  await new Promise<void>((ready) => server.listen(0, '127.0.0.1', ready))
})

afterEach(() => {
  server.closeAllConnections()
  server.close()
})

/** Fails like a busy Windows computer, some times, and then connects for real. */
function busy(times: number, code = 'ETIMEDOUT') {
  const tries = { count: 0 }
  const open = (options: object) => {
    tries.count += 1
    if (tries.count > times) return connect(options as never)
    const socket = new Socket()
    setImmediate(() => socket.destroy(Object.assign(new Error(`connect ${code}`), { code })))
    return socket
  }
  return { tries, open }
}

function post(open?: (options: object) => Socket) {
  const { port } = server.address() as AddressInfo
  return new Promise<string>((resolve, reject) => {
    const question = request(
      { host: '127.0.0.1', port, method: 'POST', agent: patientAgent(open) },
      (answer) => {
        let text = ''
        answer.on('data', (part) => (text += part))
        answer.on('end', () => resolve(text))
      },
    )
    question.on('error', reject)
    question.end('export this clip')
  })
}

it('connects at once when nothing is wrong', async () => {
  expect(await post()).toBe('done')
  expect(asked).toEqual(['POST export this clip'])
})

it('waits for a busy computer, and sends the request only once', async () => {
  const { open, tries } = busy(3)
  expect(await post(open)).toBe('done')
  expect(tries.count).toBe(4)
  expect(asked).toEqual(['POST export this clip'])
})

it('gives up in the end', async () => {
  const { open, tries } = busy(100)
  await expect(post(open)).rejects.toThrow('ETIMEDOUT')
  expect(tries.count).toBe(6)
  expect(asked).toEqual([])
})

it('reports a backend that is not running immediately', async () => {
  const { open, tries } = busy(100, 'ECONNREFUSED')
  await expect(post(open)).rejects.toThrow('ECONNREFUSED')
  expect(tries.count).toBe(1)
})

it('never repeats a request that was sent', async () => {
  server.removeAllListeners('request')
  server.on('request', (question) => {
    asked.push('sent')
    question.socket.destroy()
  })
  await expect(post()).rejects.toThrow()
  expect(asked).toEqual(['sent'])
})
