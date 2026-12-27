import { BleMidiDriver } from '../ble/bleMidi';
import { SongData } from '../midi/n20Specs';
import { MusicBoxSynth } from './musicBoxSynth';

export interface DuetDspSettings {
  vocalVolume: number;       // 0..1
  synthVolume: number;       // 0..1
  eqCutDb: number;           // -12..0 dB subtractive cut at 500 Hz (400-600 Hz boxy midrange)
  reverbMix: number;         // 0..0.6 wet room/spring reverb
  compressorEnabled: boolean;
  offsetMs: number;          // -500..+500 ms vocal sync offset vs Muro Box
  speedMultiplier: number;   // 0.5..1.5
  enableSynth: boolean;
  enableBle: boolean;
}

export const DEFAULT_DUET_DSP: DuetDspSettings = {
  vocalVolume: 0.85,
  synthVolume: 0.75,
  eqCutDb: -4.5,
  reverbMix: 0.22,
  compressorEnabled: true,
  offsetMs: 0,
  speedMultiplier: 1.0,
  enableSynth: true,
  enableBle: true,
};

/** Generate a warm procedural room/spring impulse response matching a wooden loudbox. */
function createRoomImpulse(ctx: AudioContext, durationSec = 1.1, decay = 2.6): AudioBuffer {
  const length = Math.floor(ctx.sampleRate * durationSec);
  const ir = ctx.createBuffer(2, length, ctx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const data = ir.getChannelData(ch);
    for (let i = 0; i < length; i++) {
      const env = Math.pow(1 - i / length, decay);
      data[i] = (Math.random() * 2 - 1) * env * 0.45;
    }
  }
  return ir;
}

export class DuetPlaybackEngine {
  private synth: MusicBoxSynth;
  private ble: BleMidiDriver;
  private song: SongData | null = null;
  private vocalBuffer: AudioBuffer | null = null;
  private vocalSource: AudioBufferSourceNode | null = null;

  // DSP nodes for Phase 3.3 vocal processing chain
  private eqNode: BiquadFilterNode | null = null;
  private compNode: DynamicsCompressorNode | null = null;
  private dryGain: GainNode | null = null;
  private wetGain: GainNode | null = null;
  private masterVocalGain: GainNode | null = null;

  private settings: DuetDspSettings = { ...DEFAULT_DUET_DSP };
  private isPlaying = false;
  private playStartPerfMs = 0;
  private pausedPositionMs = 0;
  private nextEventIndex = 0;
  private timerId: number | null = null;

  private onNotePluck?: (midiNote: number) => void;
  private onProgress?: (positionMs: number, isPlaying: boolean) => void;

  constructor(
    synth: MusicBoxSynth,
    ble: BleMidiDriver,
    callbacks?: {
      onNotePluck?: (midiNote: number) => void;
      onProgress?: (positionMs: number, isPlaying: boolean) => void;
    }
  ) {
    this.synth = synth;
    this.ble = ble;
    this.onNotePluck = callbacks?.onNotePluck;
    this.onProgress = callbacks?.onProgress;
  }

  setSong(song: SongData): void {
    this.stop();
    this.song = song;
    if (typeof song.offsetMs === 'number') {
      this.settings.offsetMs = song.offsetMs;
    }
  }

  async loadVocalFile(file: File): Promise<number> {
    const ctx = this.synth.getAudioContext();
    const arrayBuf = await file.arrayBuffer();
    this.vocalBuffer = await ctx.decodeAudioData(arrayBuf);
    return this.vocalBuffer.duration * 1000;
  }

  clearVocal(): void {
    this.stopVocalSource();
    this.vocalBuffer = null;
  }

  hasVocal(): boolean {
    return this.vocalBuffer !== null;
  }

  updateSettings(partial: Partial<DuetDspSettings>): void {
    this.settings = { ...this.settings, ...partial };
    this.synth.setVolume(this.settings.synthVolume);
    this.applyVocalDspParams();
  }

  private ensureVocalDspChain(): AudioNode {
    const ctx = this.synth.getAudioContext();
    if (!this.eqNode) {
      // Subtractive EQ: carve out boxy 400-600 Hz midrange
      this.eqNode = ctx.createBiquadFilter();
      this.eqNode.type = 'peaking';
      this.eqNode.frequency.value = 500;
      this.eqNode.Q.value = 1.4;

      // Optical-style soft-knee compressor (2.5:1 ratio)
      this.compNode = ctx.createDynamicsCompressor();
      this.compNode.threshold.value = -18;
      this.compNode.knee.value = 18;
      this.compNode.ratio.value = 2.5;
      this.compNode.attack.value = 0.015;
      this.compNode.release.value = 0.2;

      // Room/spring reverb parallel bus
      const convolver = ctx.createConvolver();
      convolver.buffer = createRoomImpulse(ctx);

      this.dryGain = ctx.createGain();
      this.wetGain = ctx.createGain();
      this.masterVocalGain = ctx.createGain();

      this.eqNode.connect(this.compNode);
      this.compNode.connect(this.dryGain);
      this.compNode.connect(convolver);
      convolver.connect(this.wetGain);

      this.dryGain.connect(this.masterVocalGain);
      this.wetGain.connect(this.masterVocalGain);
      this.masterVocalGain.connect(ctx.destination);

      this.applyVocalDspParams();
    }
    return this.eqNode;
  }

  private applyVocalDspParams(): void {
    const ctx = this.synth.getAudioContext();
    const now = ctx.currentTime;
    if (this.eqNode) {
      this.eqNode.gain.setTargetAtTime(this.settings.eqCutDb, now, 0.02);
    }
    if (this.compNode) {
      this.compNode.ratio.setTargetAtTime(this.settings.compressorEnabled ? 2.5 : 1.0, now, 0.02);
    }
    if (this.dryGain && this.wetGain) {
      const wet = Math.max(0, Math.min(0.6, this.settings.reverbMix));
      this.wetGain.gain.setTargetAtTime(wet, now, 0.02);
      this.dryGain.gain.setTargetAtTime(1 - wet * 0.4, now, 0.02);
    }
    if (this.masterVocalGain) {
      this.masterVocalGain.gain.setTargetAtTime(this.settings.vocalVolume, now, 0.02);
    }
  }

  private startVocalAt(positionMs: number): void {
    this.stopVocalSource();
    if (!this.vocalBuffer) return;

    const ctx = this.synth.getAudioContext();
    const entryNode = this.ensureVocalDspChain();
    const src = ctx.createBufferSource();
    src.buffer = this.vocalBuffer;
    src.playbackRate.value = this.settings.speedMultiplier;
    src.connect(entryNode);

    // Apply offsetMs: positive offset delays vocal slightly; negative advances vocal
    const effectiveSec = (positionMs - this.settings.offsetMs) / 1000;
    if (effectiveSec >= 0) {
      if (effectiveSec < this.vocalBuffer.duration) {
        src.start(ctx.currentTime, effectiveSec);
      }
    } else {
      src.start(ctx.currentTime + Math.abs(effectiveSec) / this.settings.speedMultiplier, 0);
    }
    this.vocalSource = src;
  }

  private stopVocalSource(): void {
    if (this.vocalSource) {
      try {
        this.vocalSource.stop();
        this.vocalSource.disconnect();
      } catch {
        // ignore if already ended
      }
      this.vocalSource = null;
    }
  }

  play(): void {
    if (!this.song || this.isPlaying) return;
    this.isPlaying = true;
    const speed = this.settings.speedMultiplier;
    this.playStartPerfMs = performance.now() - this.pausedPositionMs / speed;

    // Find next event index >= pausedPositionMs
    this.nextEventIndex = this.song.events.findIndex((e) => e.startMs >= this.pausedPositionMs);
    if (this.nextEventIndex === -1) {
      this.pausedPositionMs = 0;
      this.playStartPerfMs = performance.now();
      this.nextEventIndex = 0;
    }

    this.startVocalAt(this.pausedPositionMs);

    this.timerId = window.setInterval(() => this.tick(), 20);
    this.onProgress?.(this.pausedPositionMs, true);
  }

  pause(): void {
    if (!this.isPlaying) return;
    const speed = this.settings.speedMultiplier;
    this.pausedPositionMs = (performance.now() - this.playStartPerfMs) * speed;
    this.isPlaying = false;
    if (this.timerId !== null) {
      window.clearInterval(this.timerId);
      this.timerId = null;
    }
    this.stopVocalSource();
    this.ble.allNotesOff();
    this.onProgress?.(this.pausedPositionMs, false);
  }

  stop(): void {
    this.isPlaying = false;
    this.pausedPositionMs = 0;
    this.nextEventIndex = 0;
    if (this.timerId !== null) {
      window.clearInterval(this.timerId);
      this.timerId = null;
    }
    this.stopVocalSource();
    this.ble.allNotesOff();
    this.onProgress?.(0, false);
  }

  seek(positionMs: number): void {
    const wasPlaying = this.isPlaying;
    if (wasPlaying) this.pause();
    this.pausedPositionMs = Math.max(0, positionMs);
    this.onProgress?.(this.pausedPositionMs, false);
    if (wasPlaying) this.play();
  }

  private tick(): void {
    if (!this.song || !this.isPlaying) return;
    const speed = this.settings.speedMultiplier;
    const nowSongMs = (performance.now() - this.playStartPerfMs) * speed;
    const lookaheadMs = 35 * speed;

    while (
      this.nextEventIndex < this.song.events.length &&
      this.song.events[this.nextEventIndex].startMs <= nowSongMs + lookaheadMs
    ) {
      const ev = this.song.events[this.nextEventIndex];
      this.nextEventIndex++;

      if (this.settings.enableSynth) {
        this.synth.pluck(ev.note, ev.velocity);
      }
      if (this.settings.enableBle && this.ble.isReady()) {
        this.ble.pluckNote(ev.note, ev.velocity, Math.min(45, ev.durationMs));
      }
      this.onNotePluck?.(ev.note);
    }

    const totalMs = Math.max(
      this.song.durationMs,
      this.vocalBuffer ? this.vocalBuffer.duration * 1000 : 0
    );

    if (nowSongMs >= totalMs + 300) {
      this.stop();
      return;
    }

    this.onProgress?.(Math.min(nowSongMs, totalMs), true);
  }
}
