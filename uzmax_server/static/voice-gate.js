// One gate per microphone. Keep ambient samples local until a voice onset.
class VoiceGate {
  constructor() {
    this.floor = 0.005;
    this.nearLevel = 0;
    this.reset();
  }

  reset() {
    this.active = false;
    this.onset = this.quiet = this.elapsed = 0;
    this.recent = [];
    this.playback = false;
    this.peak = 0;
    this.noisy = false;
    this.backgroundMs = 0;
  }

  // Reject broadband hiss, isolated clicks and steady motor tones. A single
  // microphone estimates prominence, never the actual distance to a speaker.
  speechLike(pcm) {
    if (!(pcm instanceof ArrayBuffer)) return true;
    const x = new Int16Array(pcm);
    let crossings = 0, energy = 0, peak = 0;
    for (let i = 1; i < x.length; i++) {
      if ((x[i] >= 0) !== (x[i-1] >= 0)) crossings++;
      energy += x[i] * x[i];
      peak = Math.max(peak, Math.abs(x[i]));
    }
    const crest = peak / Math.sqrt(energy / x.length || 1);
    return crossings > x.length * .012 && crossings < x.length * .32 && crest > 1.55 && crest < 13;
  }

  frame(level, ms, pcm, playing) {
    if (!this.active && this.playback !== playing) {
      this.reset();
      this.playback = playing;
    }
    if (!this.active) {
      this.nearLevel *= Math.exp(-ms / 7000);
      const threshold = Math.max(playing ? .028 : .008, this.floor * (playing ? 3 : 2.2),
                                 Math.min(.035, this.nearLevel * .28));
      this.recent.push(pcm);
      // The stricter interruption threshold takes longer to confirm speech.
      if (this.recent.length > Math.ceil((playing ? 520 : 280) / ms)) this.recent.shift();
      const voiced = level >= threshold && this.speechLike(pcm);
      if (!voiced) {
        this.onset = 0;
        if (!playing) {
          const rate = level < this.floor ? .12 : .045;
          this.floor += rate * (Math.min(.045, level) - this.floor);
        }
        return null;
      }
      this.onset += ms;
      if (this.onset < (playing ? 160 : 80)) return null;
      this.active = true;
      this.peak = level;
      this.noisy = this.floor >= .006 || level < this.floor * 3.5;
      this.elapsed = this.onset;
      const frames = this.recent;
      this.recent = [];
      return {start:true, frames};
    }
    this.elapsed += ms;
    const cutoff = Math.max(.005, this.floor * 1.55, Math.min(.025, this.peak * .14));
    if (level < cutoff || !this.speechLike(pcm)) {
      this.quiet += ms;
      this.backgroundMs = level > .004 ? this.backgroundMs + ms : 0;
      if (this.backgroundMs >= 300) this.noisy = true;
    } else {
      this.backgroundMs = 0;
      this.quiet = 0;
      this.peak = Math.max(this.peak, level);
    }
    // Give longer utterances room for a breath without delaying a short "ha".
    const pause = this.elapsed - this.quiet >= 2500 ? 960 : 720;
    const end = this.quiet >= pause || this.elapsed >= 24000;
    const noisy = this.noisy;
    if (end) {
      this.nearLevel = this.peak;
      this.reset();
    }
    return {frames:[pcm], end, noisy};
  }
}

if (typeof module !== 'undefined') module.exports = VoiceGate;
