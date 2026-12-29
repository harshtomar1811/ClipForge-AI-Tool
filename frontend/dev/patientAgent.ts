import { Agent } from 'node:http'
import { connect, type Socket } from 'node:net'

const BREAKS_MS = [50, 100, 200, 400, 800]

/**
 * Opens the connections from Vite to the backend, and tries again when Windows is too busy.
 *
 * On Windows, Node.js tries a connection to this computer only once and gives up after about
 * a third of a second. While ClipForge looks for faces with all processors, that can be too
 * short, although the backend is fine. Trying again is safe for every request, also for
 * "export" or "approve": without a connection, nothing was sent yet.
 *
 * A backend that is not running refuses at once (ECONNREFUSED). That is reported immediately.
 */
export function patientAgent(open: (options: object) => Socket = connect as never): Agent {
  const agent = new Agent()
  agent.createConnection = (options, callback) => {
    const attempt = (number: number) => {
      const socket = open(options)
      const fail = (error: NodeJS.ErrnoException) => {
        const pause = BREAKS_MS[number]
        if (error.code === 'ETIMEDOUT' && pause !== undefined) {
          setTimeout(attempt, pause, number + 1)
        } else {
          callback?.(error, socket)
        }
      }
      socket.once('error', fail)
      socket.once('connect', () => {
        // From here on, errors belong to the request.
        socket.off('error', fail)
        callback?.(null, socket)
      })
    }
    attempt(0)
    return undefined
  }
  return agent
}
