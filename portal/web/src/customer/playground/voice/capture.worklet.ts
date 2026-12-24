/** Runs beside the page, and hands it what the microphone hears. */

declare class AudioWorkletProcessor {
  readonly port: MessagePort
}
declare function registerProcessor(name: string, kind: typeof AudioWorkletProcessor): void

/** As many samples as a browser hands over at once. */
const BLOCK = 128

class Capture extends AudioWorkletProcessor {
  process([input]: Float32Array[][]): boolean {
    // Some browsers give nothing at all while the microphone is off. A model needs to hear the
    // silence, or it goes on waiting for the end of a sentence.
    const heard = input?.[0]?.slice() ?? new Float32Array(BLOCK)
    this.port.postMessage(heard, [heard.buffer])
    return true
  }
}

registerProcessor('capture', Capture)
