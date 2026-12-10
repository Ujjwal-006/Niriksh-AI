/**
 * Niriksh AI Browser AudioWorklet Processor
 * Resamples browser microphone AudioContext frames to 16 kHz mono Int16 PCM
 * and emits ~100 ms buffers (1600 samples) over MessagePort without blocking UI.
 */
class Pcm16kProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.chunkSamples = 1600;
    this.ring = new Float32Array(this.chunkSamples * 2);
    this.ringIndex = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channelData = input[0];
    const ratio = sampleRate / this.targetRate;

    if (ratio <= 1.01 && ratio >= 0.99) {
      for (let i = 0; i < channelData.length; i++) {
        this._pushSample(channelData[i]);
      }
    } else {
      const outLen = Math.max(1, Math.floor(channelData.length / ratio));
      for (let i = 0; i < outLen; i++) {
        const srcIdx = Math.min(channelData.length - 1, Math.floor(i * ratio));
        this._pushSample(channelData[srcIdx]);
      }
    }

    while (this.ringIndex >= this.chunkSamples) {
      const pcm = new Int16Array(this.chunkSamples);
      let sqSum = 0;
      for (let i = 0; i < this.chunkSamples; i++) {
        const s = Math.max(-1, Math.min(1, this.ring[i]));
        sqSum += s * s;
        pcm[i] = s < 0 ? Math.round(s * 32768) : Math.round(s * 32767);
      }
      const rms = Math.sqrt(sqSum / this.chunkSamples);
      const remaining = this.ringIndex - this.chunkSamples;
      if (remaining > 0) {
        this.ring.copyWithin(0, this.chunkSamples, this.ringIndex);
      }
      this.ringIndex = remaining;
      this.port.postMessage(
        { type: "pcm16", buffer: pcm.buffer, rms },
        [pcm.buffer]
      );
    }

    return true;
  }

  _pushSample(sample) {
    if (this.ringIndex >= this.ring.length) {
      // Shift half buffer if saturated
      this.ring.copyWithin(0, this.chunkSamples, this.ringIndex);
      this.ringIndex -= this.chunkSamples;
    }
    this.ring[this.ringIndex++] = sample;
  }
}

registerProcessor("pcm-16k-processor", Pcm16kProcessor);
