"""Tests for Phase 2 (MP3/MIDI -> N20 conversion) and Phase 3 (Unplugged Duet DTW packager)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from pipeline.murobox.adapter import adapt_events_to_n20
from pipeline.murobox.converter import adapt_midi_file_to_n20, convert_audio_to_n20
from pipeline.murobox.demo_songs import generate_demo_midis
from pipeline.murobox.duet import build_duet_pack
from pipeline.murobox.specs import midi_to_freq
from pipeline.murobox.validator import MidiNoteEvent


def test_optimal_transposition_d_major_to_c_major() -> None:
    # D Major scale: D4(62), E4(64), F#4(66), G4(67), A4(69), B4(71), C#5(73)
    d_major_notes = [62, 64, 66, 67, 69, 71, 73]
    events = [
        MidiNoteEvent(note=n, start_ms=i * 400.0, duration_ms=200.0, velocity=90)
        for i, n in enumerate(d_major_notes)
    ]
    adapted, summary = adapt_events_to_n20(events)
    assert summary.transposition_semitones == -2
    assert summary.diatonic_hit_ratio_after_transpose == 1.0
    assert summary.snapped_chromatic_count == 0
    assert [e.note for e in adapted] == [60, 62, 64, 65, 67, 69, 71]


def test_adapt_broken_midi_produces_100_percent_valid_n20_midi(tmp_path: Path) -> None:
    demos = generate_demo_midis(tmp_path / "demos")
    artifacts = adapt_midi_file_to_n20(
        input_midi=demos["broken"],
        output_dir=tmp_path / "adapted",
        render_preview=False,
    )
    assert artifacts.n20_midi_path.exists()
    assert artifacts.meta_json_path.exists()
    assert artifacts.validation.is_valid is True
    assert len(artifacts.validation.errors) == 0
    assert len(artifacts.validation.warnings) == 0


def test_audio_to_n20_midi_and_duet_pack_end_to_end(tmp_path: Path) -> None:
    # Synthesize a clean 4-note melody WAV (C4, E4, G4, C5)
    sr = 22050
    notes = [60, 64, 67, 72]
    chunks = []
    for n in notes:
        t = np.arange(int(0.45 * sr)) / sr
        env = np.minimum(1.0, t / 0.015) * np.exp(-t / 0.35)
        tone = 0.7 * np.sin(2.0 * np.pi * midi_to_freq(n) * t) * env
        silence = np.zeros(int(0.10 * sr))
        chunks.extend([tone, silence])
    audio = np.concatenate(chunks).astype(np.float32)

    src_wav = tmp_path / "melody_test.wav"
    sf.write(src_wav, audio, sr)

    artifacts = convert_audio_to_n20(
        input_audio=src_wav,
        output_dir=tmp_path / "converted",
        title="Test Melody",
        separation="hpss",
        pitch_engine="pyin",
        render_preview=True,
    )
    assert artifacts.n20_midi_path.exists()
    assert artifacts.preview_wav_path is not None and artifacts.preview_wav_path.exists()
    assert artifacts.validation.is_valid is True
    assert artifacts.validation.stats.total_notes >= 3

    # Phase 3: Build Duet Pack with DTW alignment
    meta_path = build_duet_pack(
        midi_path=artifacts.n20_midi_path,
        vocal_audio_path=src_wav,
        pack_dir=tmp_path / "duet_pack",
        title="Test Duet",
    )
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["duet"] is True
    assert "dtw_alignment" in meta
    assert -500.0 <= meta["offset_ms"] <= 500.0
    assert (tmp_path / "duet_pack" / "song.mid").exists()
    assert (tmp_path / "duet_pack" / "vocals.wav").exists()
