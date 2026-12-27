"""Step 2.3: Key transposition to C Major, range clamping (C3-A5), and diatonic snapping."""

from __future__ import annotations

from dataclasses import dataclass

from .specs import (
    C_MAJOR_PITCH_CLASSES,
    DEFAULT_CONSTRAINTS,
    MAX_N20_NOTE,
    MIN_N20_NOTE,
    N20_NOTES,
    N20Constraints,
    is_c_major_diatonic,
)
from .validator import MidiNoteEvent


@dataclass
class AdaptationSummary:
    """Statistics describing how a raw note sequence was adapted for the N20 comb."""

    input_notes: int
    output_notes: int
    transposition_semitones: int
    diatonic_hit_ratio_before: float
    diatonic_hit_ratio_after_transpose: float
    octave_clamped_count: int
    snapped_chromatic_count: int


def find_optimal_c_major_transposition(events: list[MidiNoteEvent]) -> tuple[int, float, float]:
    """
    Find the global transposition in semitones [-6, +5] that maximizes weighted
    natural C Major diatonic hits, breaking ties by preferring smaller shifts
    and better centering inside [C3, A5].

    Returns:
        (best_shift_semitones, ratio_before, ratio_after)
    """
    if not events:
        return 0, 1.0, 1.0

    total_weight = sum(max(1, ev.velocity) for ev in events)

    def score_shift(shift: int) -> tuple[float, float, int]:
        diatonic_w = 0.0
        in_range_w = 0.0
        for ev in events:
            w = float(max(1, ev.velocity))
            n = ev.note + shift
            if (n % 12) in C_MAJOR_PITCH_CLASSES:
                diatonic_w += w
            if MIN_N20_NOTE <= n <= MAX_N20_NOTE:
                in_range_w += w
        return (diatonic_w / total_weight, in_range_w / total_weight, -abs(shift))

    ratio_before = score_shift(0)[0]
    best_shift = max(range(-6, 6), key=score_shift)
    ratio_after = score_shift(best_shift)[0]
    return best_shift, ratio_before, ratio_after


def clamp_to_n20_range(note: int, min_note: int = MIN_N20_NOTE, max_note: int = MAX_N20_NOTE) -> tuple[int, bool]:
    """Iteratively shift a MIDI pitch by octaves until it lies within [C3, A5]."""
    original = note
    while note < min_note:
        note += 12
    while note > max_note:
        note -= 12
    # Edge case: if note was in a gap (shouldn't happen for >= 12-semitone span), clamp
    note = max(min_note, min(max_note, note))
    return note, (note != original)


def snap_to_c_major_diatonic(note: int, prev_note: int | None = None) -> tuple[int, bool]:
    """
    Deterministically snap a chromatic note inside [C3, A5] to the nearest
    natural C Major N20 tine. Uses previous melodic note as tie-breaker to
    preserve melodic contour.
    """
    if is_c_major_diatonic(note) and MIN_N20_NOTE <= note <= MAX_N20_NOTE:
        return note, False

    best_candidates: list[int] = []
    min_dist = 999
    for candidate in N20_NOTES:
        dist = abs(candidate - note)
        if dist < min_dist:
            min_dist = dist
            best_candidates = [candidate]
        elif dist == min_dist:
            best_candidates.append(candidate)

    if len(best_candidates) == 1 or prev_note is None:
        return best_candidates[0], True

    # Prefer the candidate closer to the previous melodic note (smoother voice leading)
    chosen = min(best_candidates, key=lambda c: (abs(c - prev_note), c))
    return chosen, True


def adapt_events_to_n20(
    events: list[MidiNoteEvent],
    constraints: N20Constraints = DEFAULT_CONSTRAINTS,
    force_transpose: int | None = None,
) -> tuple[list[MidiNoteEvent], AdaptationSummary]:
    """
    Run Step 2.3 adaptation on raw note events:
    1. Global optimal transposition to C Major (unless force_transpose is set)
    2. Iterative octave range clamping to [C3, A5]
    3. Deterministic nearest-neighbor diatonic snapping
    """
    if not events:
        return [], AdaptationSummary(0, 0, 0, 1.0, 1.0, 0, 0)

    if force_transpose is not None:
        shift = force_transpose
        _, ratio_before, _ = find_optimal_c_major_transposition(events)
        diat_after = sum(1 for e in events if is_c_major_diatonic(e.note + shift)) / len(events)
    else:
        shift, ratio_before, diat_after = find_optimal_c_major_transposition(events)

    adapted: list[MidiNoteEvent] = []
    clamped_count = 0
    snapped_count = 0
    prev_adapted_note: int | None = None

    for ev in sorted(events, key=lambda e: (e.start_ms, e.note)):
        transposed = ev.note + shift
        clamped, was_clamped = clamp_to_n20_range(
            transposed, constraints.min_note, constraints.max_note
        )
        if was_clamped:
            clamped_count += 1

        snapped, was_snapped = snap_to_c_major_diatonic(clamped, prev_adapted_note)
        if was_snapped:
            snapped_count += 1

        prev_adapted_note = snapped
        adapted.append(
            MidiNoteEvent(
                note=snapped,
                start_ms=ev.start_ms,
                duration_ms=ev.duration_ms,
                velocity=ev.velocity,
                track_index=0,
            )
        )

    summary = AdaptationSummary(
        input_notes=len(events),
        output_notes=len(adapted),
        transposition_semitones=shift,
        diatonic_hit_ratio_before=round(ratio_before, 4),
        diatonic_hit_ratio_after_transpose=round(diat_after, 4),
        octave_clamped_count=clamped_count,
        snapped_chromatic_count=snapped_count,
    )
    return adapted, summary
