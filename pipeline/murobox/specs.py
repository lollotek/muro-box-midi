"""Muro Box N20 physical specification and musical comb constants."""

from __future__ import annotations

from dataclasses import dataclass

# Muro Box N20: 20 diatonic steel blades in C Major natural scale, C3 (48) to A5 (81).
N20_NOTES: tuple[int, ...] = (
    48, 50, 52, 53, 55, 57, 59,  # C3, D3, E3, F3, G3, A3, B3
    60, 62, 64, 65, 67, 69, 71,  # C4, D4, E4, F4, G4, A4, B4
    72, 74, 76, 77, 79, 81,      # C5, D5, E5, F5, G5, A5
)

N20_NOTE_SET: frozenset[int] = frozenset(N20_NOTES)
C_MAJOR_PITCH_CLASSES: frozenset[int] = frozenset({0, 2, 4, 5, 7, 9, 11})

MIN_N20_NOTE: int = N20_NOTES[0]   # 48 (C3)
MAX_N20_NOTE: int = N20_NOTES[-1]  # 81 (A5)

_NOTE_NAMES: tuple[str, ...] = (
    "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"
)


@dataclass(frozen=True)
class N20Constraints:
    """Physical mechanical constraints of the Muro Box N20 comb."""

    min_note: int = MIN_N20_NOTE
    max_note: int = MAX_N20_NOTE
    min_same_note_interval_ms: float = 180.0
    max_polyphony: int = 6
    concurrent_window_ms: float = 20.0
    recommended_max_duration_ms: float = 50.0


DEFAULT_CONSTRAINTS = N20Constraints()


def midi_to_name(midi_note: int) -> str:
    """Convert MIDI note number (0-127) to scientific pitch name (e.g. 60 -> C4)."""
    octave = (midi_note // 12) - 1
    name = _NOTE_NAMES[midi_note % 12]
    return f"{name}{octave}"


def midi_to_freq(midi_note: int) -> float:
    """Convert MIDI note number to frequency in Hz (A4 = 440 Hz)."""
    return 440.0 * (2.0 ** ((midi_note - 69) / 12.0))


def is_n20_note(midi_note: int) -> bool:
    """Return True if the MIDI note exists on the Muro Box N20 20-tine comb."""
    return midi_note in N20_NOTE_SET


def is_in_n20_range(midi_note: int) -> bool:
    """Return True if the MIDI note lies within [C3, A5] inclusive."""
    return MIN_N20_NOTE <= midi_note <= MAX_N20_NOTE


def is_c_major_diatonic(midi_note: int) -> bool:
    """Return True if the pitch class belongs to natural C Major."""
    return (midi_note % 12) in C_MAJOR_PITCH_CLASSES
