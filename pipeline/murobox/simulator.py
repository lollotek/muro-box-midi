"""Acoustic MIDI simulator for Muro Box N20 (FluidSynth SF2 + Built-in Metallic Comb Synth)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import mido
import numpy as np
from scipy.io import wavfile

from .specs import is_n20_note, midi_to_freq
from .validator import extract_note_events


def synthesize_tine(
    freq_hz: float,
    velocity: int,
    sample_rate: int = 44100,
    ring_sec: float = 2.4,
) -> np.ndarray:
    """
    Physically-inspired steel music-box tine synthesis.

    Models a cantilevered steel blade coupled to a wooden resonant box:
    - Brief metallic pluck click transient (~3.5 ms)
    - Fundamental + cantilevered beam overtones (2.0x body, 2.756x 2nd mode, 5.404x 3rd mode)
    - Pitch-dependent exponential decay (lower tines ring longer than higher tines)
    """
    n_samples = int(ring_sec * sample_rate)
    t = np.arange(n_samples, dtype=np.float64) / sample_rate

    # Higher notes decay faster, lower notes ring longer
    pitch_factor = np.clip(440.0 / max(freq_hz, 80.0), 0.45, 1.8)
    tau_fund = 0.75 * pitch_factor
    tau_body = 0.35 * pitch_factor
    tau_m2 = 0.14 * pitch_factor
    tau_m3 = 0.045 * pitch_factor

    # Smooth 1.2 ms attack to avoid digital clicking
    attack = 1.0 - np.exp(-t / 0.0012)

    signal = (
        1.00 * np.sin(2.0 * np.pi * freq_hz * t) * np.exp(-t / tau_fund)
        + 0.24 * np.sin(2.0 * np.pi * (2.0 * freq_hz) * t) * np.exp(-t / tau_body)
        + 0.18 * np.sin(2.0 * np.pi * (2.756 * freq_hz) * t) * np.exp(-t / tau_m2)
        + 0.08 * np.sin(2.0 * np.pi * (5.404 * freq_hz) * t) * np.exp(-t / tau_m3)
    ) * attack

    # Subtle metallic pluck transient (deterministic seed per frequency)
    click_len = min(int(0.004 * sample_rate), n_samples)
    rng = np.random.default_rng(int(freq_hz * 100))
    click = rng.normal(0.0, 0.12, size=click_len) * np.exp(
        -np.arange(click_len) / (0.001 * sample_rate)
    )
    signal[:click_len] += click

    gain = 0.18 * (max(1, min(127, velocity)) / 127.0)
    return signal * gain


def render_midi_builtin(
    midi_path: str | Path,
    wav_path: str | Path,
    sample_rate: int = 44100,
    strict_n20_only: bool = False,
) -> Path:
    """
    Render a MIDI file to a 16-bit PCM WAV using the built-in metallic music-box synth.

    Args:
        midi_path: Input .mid file path.
        wav_path: Output .wav file path.
        sample_rate: Output sample rate (default 44100 Hz).
        strict_n20_only: If True, mute notes that do not exist on the N20 comb.
    """
    mid = mido.MidiFile(midi_path)
    events, _, total_duration_ms = extract_note_events(mid)

    ring_sec = 2.6
    total_sec = (total_duration_ms / 1000.0) + ring_sec + 0.2
    mix = np.zeros(int(total_sec * sample_rate), dtype=np.float64)

    # Cache synthesized tine waveforms per (note, velocity_bucket)
    tine_cache: dict[tuple[int, int], np.ndarray] = {}

    for ev in events:
        if strict_n20_only and not is_n20_note(ev.note):
            continue
        vel_bucket = max(8, (ev.velocity // 8) * 8)
        cache_key = (ev.note, vel_bucket)
        if cache_key not in tine_cache:
            tine_cache[cache_key] = synthesize_tine(
                freq_hz=midi_to_freq(ev.note),
                velocity=ev.velocity,
                sample_rate=sample_rate,
                ring_sec=ring_sec,
            )
        wave = tine_cache[cache_key]
        start_idx = int((ev.start_ms / 1000.0) * sample_rate)
        end_idx = min(start_idx + len(wave), len(mix))
        if start_idx < len(mix):
            mix[start_idx:end_idx] += wave[: end_idx - start_idx]

    # Soft normalize with gentle tanh headroom to preserve warm box dynamics
    peak = float(np.max(np.abs(mix))) if mix.size > 0 else 0.0
    if peak > 0.0:
        mix = np.tanh(mix / max(peak, 0.85) * 1.15) * 0.88

    pcm16 = np.clip(mix * 32767.0, -32768, 32767).astype(np.int16)
    out = Path(wav_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(out, sample_rate, pcm16)
    return out


def render_midi_fluidsynth(
    midi_path: str | Path,
    wav_path: str | Path,
    soundfont_path: str | Path,
    sample_rate: int = 44100,
) -> Path:
    """Render a MIDI file using external FluidSynth CLI with a music-box SoundFont (.sf2)."""
    fs_bin = shutil.which("fluidsynth")
    if not fs_bin:
        raise RuntimeError(
            "FluidSynth CLI ('fluidsynth') not found on PATH. "
            "Use the built-in synth engine or install FluidSynth."
        )
    sf2 = Path(soundfont_path)
    if not sf2.exists():
        raise FileNotFoundError(f"SoundFont file not found: {sf2}")

    out = Path(wav_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        fs_bin,
        "-ni",
        "-F",
        str(out),
        "-r",
        str(sample_rate),
        str(sf2),
        str(midi_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out


def simulate_midi(
    midi_path: str | Path,
    wav_path: str | Path,
    soundfont_path: str | Path | None = None,
    sample_rate: int = 44100,
    strict_n20_only: bool = False,
) -> tuple[Path, str]:
    """
    Simulate a MIDI file as a Muro Box N20 WAV recording.

    Automatically uses FluidSynth if a SoundFont path is provided and FluidSynth is installed;
    otherwise uses the built-in metallic comb synthesizer.

    Returns:
        (output_wav_path, engine_used)
    """
    if soundfont_path and shutil.which("fluidsynth"):
        out = render_midi_fluidsynth(midi_path, wav_path, soundfont_path, sample_rate)
        return out, "fluidsynth"
    out = render_midi_builtin(midi_path, wav_path, sample_rate, strict_n20_only)
    return out, "builtin_metallic_comb"
