import { midiToFreq } from '../midi/n20Specs';

/**
 * Real-time Web Audio API acoustic simulator for the Muro Box N20 steel comb.
 * Models a plucked cantilevered steel tine with warm wooden loudbox decay.
 */
export class MusicBoxSynth {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private volume = 0.75;

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new AudioCtx();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = this.volume;
      this.masterGain.connect(this.ctx.destination);
    }
    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }
    return this.ctx;
  }

  getAudioContext(): AudioContext {
    return this.ensureContext();
  }

  setVolume(vol: number): void {
    this.volume = Math.max(0, Math.min(1, vol));
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.02);
    }
  }

  pluck(midiNote: number, velocity = 96, atTime?: number): void {
    const ctx = this.ensureContext();
    if (!this.masterGain) return;

    const now = atTime ?? ctx.currentTime;
    const freq = midiToFreq(midiNote);
    const velGain = 0.22 * (Math.max(1, Math.min(127, velocity)) / 127);

    // Higher tines decay faster, lower tines ring longer
    const pitchFactor = Math.max(0.45, Math.min(1.8, 440 / Math.max(freq, 80)));
    const decayFund = 1.45 * pitchFactor;
    const decayOver = 0.28 * pitchFactor;

    const noteGain = ctx.createGain();
    noteGain.gain.setValueAtTime(0.0001, now);
    noteGain.gain.linearRampToValueAtTime(velGain, now + 0.003);
    noteGain.gain.exponentialRampToValueAtTime(0.0001, now + decayFund);
    noteGain.connect(this.masterGain);

    // 1. Fundamental steel tine vibration
    const osc1 = ctx.createOscillator();
    osc1.type = 'sine';
    osc1.frequency.setValueAtTime(freq, now);
    osc1.connect(noteGain);

    // 2. Warm wooden box 2nd harmonic
    const osc2 = ctx.createOscillator();
    osc2.type = 'triangle';
    osc2.frequency.setValueAtTime(freq * 2, now);
    const g2 = ctx.createGain();
    g2.gain.setValueAtTime(velGain * 0.22, now);
    g2.gain.exponentialRampToValueAtTime(0.0001, now + decayFund * 0.5);
    osc2.connect(g2);
    g2.connect(this.masterGain);

    // 3. Characteristic metallic beam overtone (~2.756x)
    const osc3 = ctx.createOscillator();
    osc3.type = 'sine';
    osc3.frequency.setValueAtTime(freq * 2.756, now);
    const g3 = ctx.createGain();
    g3.gain.setValueAtTime(velGain * 0.16, now);
    g3.gain.exponentialRampToValueAtTime(0.0001, now + decayOver);
    osc3.connect(g3);
    g3.connect(this.masterGain);

    osc1.start(now);
    osc2.start(now);
    osc3.start(now);

    osc1.stop(now + decayFund + 0.05);
    osc2.stop(now + decayFund * 0.55 + 0.05);
    osc3.stop(now + decayOver + 0.05);
  }
}
