class Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.size = Math.round(sampleRate * options.processorOptions.seconds);
    this.buffer = new Int16Array(this.size);
    this.pos = 0;
    this.done = false;
    this.port.onmessage = () => {
      this.done = true;
      if (this.pos)
        this.port.postMessage(this.buffer.slice(0, this.pos).buffer);
      this.port.postMessage("flushed");
    };
  }
  process(inputs) {
    if (this.done) return false;
    const channels = inputs[0];
    if (!channels?.length) return true;
    for (let i = 0; i < channels[0].length; i++) {
      let value = 0;
      for (const channel of channels) value += channel[i];
      this.buffer[this.pos++] =
        Math.max(-1, Math.min(1, value / channels.length)) * 32767;
      if (this.pos === this.size) {
        this.port.postMessage(this.buffer.buffer, [this.buffer.buffer]);
        this.buffer = new Int16Array(this.size);
        this.pos = 0;
      }
    }
    return true;
  }
}
registerProcessor("minute-capture", Capture);
