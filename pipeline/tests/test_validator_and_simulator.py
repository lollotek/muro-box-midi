"""Unit tests for Phase 1: N20 MIDI validator and acoustic simulator."""

from __future__ import annotations

from pathlib import Path

from scipy.io import wavfile

from pipeline.murobox.demo_songs import generate_demo_midis
from pipeline.murobox.simulator import simulate_midi
from pipeline.murobox.specs import N20_NOTES, is_n20_note, midi_to_name
from pipeline.murobox.validator import validate_midi_file


def test_n20_comb_has_exact_20_diatonic_notes() -> None:
    assert len(N20_NOTES) == 20
    assert midi_to_name(N20_NOTES[0]) == "C3"
    assert midi_to_name(N20_NOTES[-1]) == "A5"
    assert is_n20_note(60)  # C4
    assert not is_n20_note(61)  # C#4
    assert not is_n20_note(47)  # B2
    assert not is_n20_note(83)  # B5


def test_valid_demo_midi_passes_validation(tmp_path: Path) -> None:
    demos = generate_demo_midis(tmp_path)
    report = validate_midi_file(demos["valid"])
    assert report.is_valid is True
    assert len(report.errors) == 0
    assert len(report.warnings) == 0
    assert report.stats.total_notes == 22
    assert report.stats.valid_n20_notes == 22


def test_broken_demo_midi_catches_all_error_classes(tmp_path: Path) -> None:
    demos = generate_demo_midis(tmp_path)
    report = validate_midi_file(demos["broken"])
    assert report.is_valid is False
    codes = {e.code for e in report.errors}
    assert "OUT_OF_RANGE" in codes
    assert "NON_DIATONIC" in codes
    assert "SAME_TINE_COLLISION" in codes
    assert "POLYPHONY_EXCEEDED" in codes
    assert report.stats.long_duration_warning_count > 0


def test_builtin_simulator_renders_non_silent_wav(tmp_path: Path) -> None:
    demos = generate_demo_midis(tmp_path)
    wav_out = tmp_path / "twinkle.wav"
    out_path, engine = simulate_midi(demos["valid"], wav_out)
    assert out_path.exists()
    assert engine == "builtin_metallic_comb"
    sr, data = wavfile.read(out_path)
    assert sr == 44100
    assert len(data) > sr * 2  # at least 2 seconds of audio
    assert int(abs(data).max()) > 5000  # clearly audible signal
