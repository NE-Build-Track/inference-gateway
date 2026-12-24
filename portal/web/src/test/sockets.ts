import { vi } from 'vitest'

/** The portal's end of a call. A test says what arrives, and reads what was sent. */
export class Socket extends EventTarget {
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSING = 2
  static readonly CLOSED = 3
  readonly OPEN = 1
  readyState = 0
  readonly sent: Record<string, unknown>[] = []
  readonly url: URL
  readonly protocols: string[]

  constructor(url: string | URL, protocols: string[]) {
    super()
    this.url = new URL(url)
    this.protocols = protocols
    calls.push(this)
  }

  send(text: string) {
    if (this.readyState !== this.OPEN) throw new Error('Sent through a socket that is not open')
    this.sent.push(JSON.parse(text))
  }

  /** What was sent of one kind. */
  of(type: string) {
    return this.sent.filter((event) => event.type === type)
  }

  tell(...events: { type: string }[]) {
    if (this.readyState === 0) {
      this.readyState = 1
      this.dispatchEvent(new Event('open'))
    }
    for (const event of events) {
      this.dispatchEvent(new MessageEvent('message', { data: JSON.stringify(event) }))
    }
  }

  close(code = 1000, reason = '') {
    if (this.readyState === 3) return
    this.readyState = 3
    this.dispatchEvent(new CloseEvent('close', { code, reason, wasClean: true }))
  }
}

const calls: Socket[] = []

/** Puts these in place of the browser's sockets, and gives the last one that was opened. */
export function sockets(): { last: () => Socket; count: () => number } {
  calls.length = 0
  vi.stubGlobal('WebSocket', Socket)
  return {
    count: () => calls.length,
    last: () => {
      const last = calls.at(-1)
      if (!last) throw new Error('No call was made')
      return last
    },
  }
}
