"""Mechanical and musical validator for Muro Box N20 MIDI files."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import mido

from .specs import (
    DEFAULT_CONSTRAINTS,
    N20Constraints,
    is_c_major_diatonic,
    is_in_n20_range,
    midi_to_name,
)


@dataclass(frozen=True)
class MidiNoteEvent:
    """Flattened note event with absolute start/end timestamps in milliseconds."""

    note: int
    start_ms: float
    duration_ms: float
    velocity: int
    track_index: int = 0


@dataclass(frozen=True)
class ValidationIssue:
    """Single error or warning discovered during N20 validation."""

    code: str
    severity: str  # "error" | "warning"
    time_ms: float
    message: str
    note: int | None = None
    note_name: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationStats:
    """Summary statistics of the inspected MIDI file."""

    file_name: str
    midi_format: int
    track_count: int
    ticks_per_beat: int
    estimated_bpm: float
    duration_ms: float
    total_notes: int
    valid_n20_notes: int
    out_of_range_count: int
    non_diatonic_count: int
    same_note_collision_count: int
    polyphony_violation_count: int
    long_duration_warning_count: int
    max_polyphony_observed: int
    min_same_note_interval_observed_ms: float | None
    pitch_histogram: dict[str, int] = field(default_factory=dict)


@dataclass
class ValidationReport:
    """Complete validation output for a MIDI file against N20 constraints."""

    is_valid: bool
    stats: ValidationStats
    errors: list[ValidationIssue] = field(default_factory=list)
    warnings: list[ValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    def format_summary(self) -> str:
        status = "PASS (N20-Compliant)" if self.is_valid else "FAIL (Requires Adaptation)"
        s = self.stats
        lines = [
            f"=== Muro Box N20 Validation Report: {s.file_name} ===",
            f"Status:       {status}",
            f"Format:       MIDI Type {s.midi_format} ({s.track_count} track(s), {s.ticks_per_beat} PPQN)",
            f"Tempo / Len:  {s.estimated_bpm:.1f} BPM | {s.duration_ms / 1000.0:.2f} s",
            f"Notes:        {s.total_notes} total ({s.valid_n20_notes} N20-valid)",
            f"Max Polyph.:  {s.max_polyphony_observed}",
            (
                f"Min SameGap:  {s.min_same_note_interval_observed_ms:.1f} ms"
                if s.min_same_note_interval_observed_ms is not None
                else "Min SameGap:  N/A"
            ),
            f"Errors:       {len(self.errors)} (range={s.out_of_range_count}, "
            f"chromatic={s.non_diatonic_count}, same_tine={s.same_note_collision_count}, "
            f"polyphony={s.polyphony_violation_count})",
            f"Warnings:     {len(self.warnings)}",
        ]
        if self.errors:
            lines.append("\nTop Errors:")
            for issue in self.errors[:10]:
                lines.append(f"  [ERROR] @{issue.time_ms:8.1f}ms ({issue.code}): {issue.message}")
            if len(self.errors) > 10:
                lines.append(f"  ... and {len(self.errors) - 10} more error(s).")
        if self.warnings:
            lines.append("\nTop Warnings:")
            for issue in self.warnings[:5]:
                lines.append(f"  [WARN ] @{issue.time_ms:8.1f}ms ({issue.code}): {issue.message}")
            if len(self.warnings) > 5:
                lines.append(f"  ... and {len(self.warnings) - 5} more warning(s).")
        return "\n".join(lines)


def extract_note_events(
    mid: mido.MidiFile,
    ignore_drums: bool = False,
) -> tuple[list[MidiNoteEvent], float, float]:
    """
    Extract note events with accurate absolute timestamps (ms) across all tracks,
    accounting for tempo changes.

    Args:
        mid: Parsed mido.MidiFile.
        ignore_drums: If True, skip General MIDI percussion channel 9 (Channel 10).

    Returns:
        (events, initial_bpm, total_duration_ms)
    """
    merged = mido.merge_tracks(mid.tracks)
    tempo = 500_000  # Default 120 BPM
    initial_bpm: float | None = None
    current_sec = 0.0

    # Active notes keyed by (channel, note) -> list of (start_ms, velocity)
    active: dict[tuple[int, int], list[tuple[float, int]]] = {}
    events: list[MidiNoteEvent] = []

    for msg in merged:
        if msg.time > 0:
            current_sec += mido.tick2second(msg.time, mid.ticks_per_beat, tempo)

        if msg.type == "set_tempo":
            tempo = msg.tempo
            if initial_bpm is None:
                initial_bpm = mido.tempo2bpm(tempo)
            continue

        ch = getattr(msg, "channel", 0)
        if ignore_drums and ch == 9:
            continue

        now_ms = current_sec * 1000.0
        if msg.type == "note_on" and msg.velocity > 0:
            key = (ch, msg.note)
            active.setdefault(key, []).append((now_ms, msg.velocity))
        elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
            key = (ch, msg.note)
            stack = active.get(key)
            if stack:
                start_ms, vel = stack.pop(0)
                events.append(
                    MidiNoteEvent(
                        note=msg.note,
                        start_ms=start_ms,
                        duration_ms=max(0.0, now_ms - start_ms),
                        velocity=vel,
                    )
                )

    # Close any hanging notes at file end
    end_ms = current_sec * 1000.0
    for (_, note), stack in active.items():
        for start_ms, vel in stack:
            events.append(
                MidiNoteEvent(
                    note=note,
                    start_ms=start_ms,
                    duration_ms=max(0.0, end_ms - start_ms),
                    velocity=vel,
                )
            )

    events.sort(key=lambda e: (e.start_ms, e.note))
    bpm = initial_bpm if initial_bpm is not None else 120.0
    total_duration_ms = max((e.start_ms + e.duration_ms for e in events), default=end_ms)
    return events, bpm, total_duration_ms


def validate_midi_file(
    midi_path: str | Path,
    constraints: N20Constraints = DEFAULT_CONSTRAINTS,
) -> ValidationReport:
    """Validate a MIDI file against Muro Box N20 physical and musical constraints."""
    path = Path(midi_path)
    mid = mido.MidiFile(path)
    return validate_midi_object(mid, file_name=path.name, constraints=constraints)


def validate_midi_object(
    mid: mido.MidiFile,
    file_name: str = "<memory>",
    constraints: N20Constraints = DEFAULT_CONSTRAINTS,
) -> ValidationReport:
    """Validate an in-memory mido.MidiFile object against Muro Box N20 constraints."""
    events, bpm, total_duration_ms = extract_note_events(mid)

    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    if mid.type != 0:
        warnings.append(
            ValidationIssue(
                code="NON_FORMAT_0",
                severity="warning",
                time_ms=0.0,
                message=(
                    f"MIDI file is Type {mid.type} ({len(mid.tracks)} tracks); "
                    "Muro Box N20 recommends single-track Format 0."
                ),
            )
        )

    out_of_range = 0
    non_diatonic = 0
    same_note_collisions = 0
    polyphony_violations = 0
    long_duration_warnings = 0
    valid_n20_notes = 0

    last_onset_by_note: dict[int, float] = {}
    min_same_gap: float | None = None
    pitch_counter: Counter[str] = Counter()

    for ev in events:
        name = midi_to_name(ev.note)
        pitch_counter[name] += 1

        in_range = is_in_n20_range(ev.note)
        diatonic = is_c_major_diatonic(ev.note)

        if not in_range:
            out_of_range += 1
            errors.append(
                ValidationIssue(
                    code="OUT_OF_RANGE",
                    severity="error",
                    time_ms=ev.start_ms,
                    note=ev.note,
                    note_name=name,
                    message=(
                        f"Note {name} ({ev.note}) outside N20 range "
                        f"[{midi_to_name(constraints.min_note)}, {midi_to_name(constraints.max_note)}]."
                    ),
                )
            )
        elif not diatonic:
            non_diatonic += 1
            errors.append(
                ValidationIssue(
                    code="NON_DIATONIC",
                    severity="error",
                    time_ms=ev.start_ms,
                    note=ev.note,
                    note_name=name,
                    message=f"Chromatic note {name} ({ev.note}) does not exist on the C Major N20 comb.",
                )
            )
        else:
            valid_n20_notes += 1

        # Same-tine mechanical recovery check
        if ev.note in last_onset_by_note:
            gap_ms = ev.start_ms - last_onset_by_note[ev.note]
            if min_same_gap is None or gap_ms < min_same_gap:
                min_same_gap = gap_ms
            if gap_ms < constraints.min_same_note_interval_ms:
                same_note_collisions += 1
                errors.append(
                    ValidationIssue(
                        code="SAME_TINE_COLLISION",
                        severity="error",
                        time_ms=ev.start_ms,
                        note=ev.note,
                        note_name=name,
                        message=(
                            f"Tine {name} struck again after {gap_ms:.1f} ms "
                            f"(< {constraints.min_same_note_interval_ms:.1f} ms recovery threshold)."
                        ),
                        details={"gap_ms": round(gap_ms, 2)},
                    )
                )
        last_onset_by_note[ev.note] = ev.start_ms

        # Duration recommendation (warning only)
        if ev.duration_ms > constraints.recommended_max_duration_ms:
            long_duration_warnings += 1

    if long_duration_warnings > 0:
        warnings.append(
            ValidationIssue(
                code="LONG_NOTE_DURATIONS",
                severity="warning",
                time_ms=0.0,
                message=(
                    f"{long_duration_warnings} note(s) exceed recommended impulse length "
                    f"({constraints.recommended_max_duration_ms:.0f} ms). "
                    "Mechanical tines ignore sustained note-off; truncate for clean BLE streaming."
                ),
                details={"count": long_duration_warnings},
            )
        )

    # Sliding window polyphony check (concurrent strikes within concurrent_window_ms)
    max_polyphony_observed = 0
    window_ms = constraints.concurrent_window_ms
    n = len(events)
    left = 0
    last_reported_window_end = -1.0

    for right in range(n):
        while events[right].start_ms - events[left].start_ms > window_ms:
            left += 1
        concurrent_count = right - left + 1
        if concurrent_count > max_polyphony_observed:
            max_polyphony_observed = concurrent_count
        if (
            concurrent_count > constraints.max_polyphony
            and events[left].start_ms > last_reported_window_end
        ):
            polyphony_violations += 1
            last_reported_window_end = events[right].start_ms
            notes_in_chord = [midi_to_name(e.note) for e in events[left : right + 1]]
            errors.append(
                ValidationIssue(
                    code="POLYPHONY_EXCEEDED",
                    severity="error",
                    time_ms=events[right].start_ms,
                    message=(
                        f"{concurrent_count} simultaneous notes within {window_ms:.0f} ms "
                        f"(max {constraints.max_polyphony}): {', '.join(notes_in_chord)}."
                    ),
                    details={"count": concurrent_count, "notes": notes_in_chord},
                )
            )

    stats = ValidationStats(
        file_name=file_name,
        midi_format=mid.type,
        track_count=len(mid.tracks),
        ticks_per_beat=mid.ticks_per_beat,
        estimated_bpm=round(bpm, 2),
        duration_ms=round(total_duration_ms, 2),
        total_notes=len(events),
        valid_n20_notes=valid_n20_notes,
        out_of_range_count=out_of_range,
        non_diatonic_count=non_diatonic,
        same_note_collision_count=same_note_collisions,
        polyphony_violation_count=polyphony_violations,
        long_duration_warning_count=long_duration_warnings,
        max_polyphony_observed=max_polyphony_observed,
        min_same_note_interval_observed_ms=(
            round(min_same_gap, 2) if min_same_gap is not None else None
        ),
        pitch_histogram=dict(sorted(pitch_counter.items())),
    )

    return ValidationReport(
        is_valid=(len(errors) == 0),
        stats=stats,
        errors=errors,
        warnings=warnings,
    )
