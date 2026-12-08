class MicrophoneProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Float32Array(2048);
    this.offset = 0;
  }

  process(inputs) {
    const channel = inputs[0][0];
    if (!channel) return true;
    for (let position = 0; position < channel.length;) {
      const length = Math.min(channel.length - position, this.buffer.length - this.offset);
      this.buffer.set(channel.subarray(position, position + length), this.offset);
      this.offset += length;
      position += length;
      if (this.offset === this.buffer.length) {
        this.port.postMessage(this.buffer, [this.buffer.buffer]);
        this.buffer = new Float32Array(2048);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor("microphone-capture", MicrophoneProcessor);
