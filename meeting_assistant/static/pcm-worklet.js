class PcmWorkletProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    const pcm = this.resampleTo16k(channel, sampleRate);
    this.port.postMessage(pcm.buffer, [pcm.buffer]);
    return true;
  }

  resampleTo16k(input, sourceRate) {
    const targetRate = 16000;
    const ratio = sourceRate / targetRate;
    const length = Math.floor(input.length / ratio);
    const output = new Int16Array(length);

    for (let i = 0; i < length; i += 1) {
      const sourceIndex = Math.floor(i * ratio);
      const sample = Math.max(-1, Math.min(1, input[sourceIndex] || 0));
      output[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
    }

    return output;
  }
}

registerProcessor("pcm-worklet", PcmWorkletProcessor);
