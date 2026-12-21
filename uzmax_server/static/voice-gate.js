// One gate per microphone. Keep ambient samples local until a voice onset.
class VoiceGate {
  constructor() {
    this.floor = 0.005;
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
      const threshold = playing ? Math.max(.028, this.floor * 3) : Math.max(.008, this.floor * 2.2);
      this.recent.push(pcm);
      if (this.recent.length > Math.ceil(280 / ms)) this.recent.shift();
      if (level < threshold) {
        this.onset = 0;
        if (!playing) this.floor = this.floor * .97 + level * .03;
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
    this.quiet = level < Math.max(.005, this.floor * 1.55) ? this.quiet + ms : 0;
    // Give longer utterances room for a breath without delaying a short "ha".
    const pause = this.elapsed - this.quiet >= 2500 ? 960 : 720;
    const end = this.quiet >= pause || this.elapsed >= 24000;
    if (end) this.reset();
    return {frames:[pcm], end};
  }
}

if (typeof module !== 'undefined') module.exports = VoiceGate;
