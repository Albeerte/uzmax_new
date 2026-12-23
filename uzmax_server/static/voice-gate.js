// One gate per microphone: level-based onset and natural pause detection only.
class VoiceGate {
  constructor() {
    this.reset();
  }

  reset() {
    this.active = false;
    this.onset = this.quiet = this.elapsed = 0;
    this.recent = [];
    this.playback = false;
  }

  frame(level, ms, pcm, playing) {
    if (!this.active && this.playback !== playing) {
      this.reset();
      this.playback = playing;
    }
    if (!this.active) {
      const threshold = playing ? .028 : .008;
      this.recent.push(pcm);
      // The stricter interruption threshold takes longer to confirm speech.
      if (this.recent.length > Math.ceil((playing ? 520 : 280) / ms)) this.recent.shift();
      const voiced = level >= threshold;
      if (!voiced) {
        this.onset = 0;
        return null;
      }
      this.onset += ms;
      if (this.onset < (playing ? 160 : 80)) return null;
      this.active = true;
      this.elapsed = this.onset;
      const frames = this.recent;
      this.recent = [];
      return {start:true, frames};
    }
    this.elapsed += ms;
    if (level < .005) {
      this.quiet += ms;
    } else {
      this.quiet = 0;
    }
    // Give longer utterances room for a breath without delaying a short "ha".
    const pause = this.elapsed - this.quiet >= 2500 ? 960 : 720;
    const end = this.quiet >= pause || this.elapsed >= 24000;
    if (end) {
      this.reset();
    }
    return {frames:[pcm], end};
  }
}

if (typeof module !== 'undefined') module.exports = VoiceGate;
