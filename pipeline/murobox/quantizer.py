"""Step 2.4: Rhythmic grid quantization, impulse truncation, collision filtering & Format-0 MIDI export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import mido

from .specs import DEFAULT_CONSTRAINTS, N20Constraints
from .validator import MidiNoteEvent


@dataclass
class QuantizationSummary:
    """Statistics for Step 2.4 quantization and mechanical collision filtering."""

    input_notes: int
    output_notes: int
    bpm: float
    grid_subdivision: int  # e.g. 8 for 1/8 note, 16 for 1/16 note
    grid_step_ms: float
    impulse_duration_ms: float
    dropped_same_tine_collisions: int
    dropped_polyphony_excess: int


def quantize_and_filter_events(
    events: list[MidiNoteEvent],
    bpm: float = 100.0,
    grid_subdivision: int = 16,
    impulse_duration_ms: float = 40.0,
    constraints: N20Constraints = DEFAULT_CONSTRAINTS,
) -> tuple[list[MidiNoteEvent], QuantizationSummary]:
    """
    Quantize note onsets to a rhythmic grid, truncate durations to short mechanical
    impulses (< 50 ms), and resolve same-tine recovery & polyphony violations.
    """
    bpm = max(40.0, min(220.0, float(bpm)))
    # Quarter note = 60000 / bpm; 1/16 note = quarter / 4; 1/8 note = quarter / 2
    subdivisions_per_beat = max(1, grid_subdivision // 4)
    grid_step_ms = (60_000.0 / bpm) / subdivisions_per_beat
    impulse_ms = min(impulse_duration_ms, constraints.recommended_max_duration_ms - 5.0)
    impulse_ms = max(15.0, impulse_ms)

    if not events:
        return [], QuantizationSummary(0, 0, bpm, grid_subdivision, grid_step_ms, impulse_ms, 0, 0)

    # 1. Quantize onset times and truncate duration
    quantized: list[MidiNoteEvent] = []
    for ev in events:
        q_start = round(ev.start_ms / grid_step_ms) * grid_step_ms
        quantized.append(
            MidiNoteEvent(
                note=ev.note,
                start_ms=max(0.0, q_start),
                duration_ms=impulse_ms,
                velocity=max(1, min(127, ev.velocity)),
                track_index=0,
            )
        )

    # Sort by time, then highest pitch / velocity first (protects topline melody)
    quantized.sort(key=lambda e: (e.start_ms, -e.velocity, -e.note))

    # 2. Enforce same-tine minimum recovery interval (deduplicating simultaneous same notes too)
    after_tine_filter: list[MidiNoteEvent] = []
    last_onset_by_note: dict[int, float] = {}
    dropped_same_tine = 0

    for ev in quantized:
        prev_t = last_onset_by_note.get(ev.note)
        if prev_t is not None and (ev.start_ms - prev_t) < constraints.min_same_note_interval_ms:
            dropped_same_tine += 1
            continue
        last_onset_by_note[ev.note] = ev.start_ms
        after_tine_filter.append(ev)

    # 3. Enforce max polyphony within concurrent_window_ms
    # Group notes that fall within the concurrent window and keep melody (highest),
    # bass (lowest), and loudest inner voices up to max_polyphony.
    after_tine_filter.sort(key=lambda e: (e.start_ms, e.note))
    final_events: list[MidiNoteEvent] = []
    dropped_polyphony = 0
    window_ms = constraints.concurrent_window_ms

    i = 0
    n = len(after_tine_filter)
    while i < n:
        cluster = [after_tine_filter[i]]
        j = i + 1
        while j < n and (after_tine_filter[j].start_ms - cluster[0].start_ms) <= window_ms:
            cluster.append(after_tine_filter[j])
            j += 1

        if len(cluster) <= constraints.max_polyphony:
            final_events.extend(cluster)
        else:
            # Always keep highest note (melody) and lowest note (bass), then by velocity
            highest = max(cluster, key=lambda e: (e.note, e.velocity))
            lowest = min(cluster, key=lambda e: (e.note, -e.velocity))
            selected = [highest]
            if lowest is not highest:
                selected.append(lowest)
            remaining = [e for e in cluster if e not in selected]
            remaining.sort(key=lambda e: (-e.velocity, -e.note))
            slots_left = constraints.max_polyphony - len(selected)
            selected.extend(remaining[: max(0, slots_left)])
            dropped_polyphony += len(cluster) - len(selected)
            selected.sort(key=lambda e: (e.start_ms, e.note))
            final_events.extend(selected)

        i = j

    final_events.sort(key=lambda e: (e.start_ms, e.note))

    summary = QuantizationSummary(
        input_notes=len(events),
        output_notes=len(final_events),
        bpm=round(bpm, 2),
        grid_subdivision=grid_subdivision,
        grid_step_ms=round(grid_step_ms, 2),
        impulse_duration_ms=round(impulse_ms, 2),
        dropped_same_tine_collisions=dropped_same_tine,
        dropped_polyphony_excess=dropped_polyphony,
    )
    return final_events, summary


def export_format0_midi(
    events: list[MidiNoteEvent],
    output_path: str | Path,
    bpm: float = 100.0,
    ticks_per_beat: int = 480,
    track_name: str = "Muro Box N20",
) -> Path:
    """Serialize N20-compliant note events into a Format 0 (single-track) Standard MIDI file."""
    mid = mido.MidiFile(type=0, ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack()
    mid.tracks.append(track)

    tempo = mido.bpm2tempo(bpm)
    track.append(mido.MetaMessage("track_name", name=track_name, time=0))
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

    raw_msgs: list[tuple[int, int, mido.Message]] = []
    for ev in events:
        start_tick = int(round(mido.second2tick(ev.start_ms / 1000.0, ticks_per_beat, tempo)))
        end_tick = int(
            round(mido.second2tick((ev.start_ms + ev.duration_ms) / 1000.0, ticks_per_beat, tempo))
        )
        end_tick = max(start_tick + 1, end_tick)
        raw_msgs.append((start_tick, 1, mido.Message("note_on", note=ev.note, velocity=ev.velocity, time=0)))
        raw_msgs.append((end_tick, 0, mido.Message("note_off", note=ev.note, velocity=0, time=0)))

    raw_msgs.sort(key=lambda item: (item[0], item[1]))
    prev_tick = 0
    for tick, _, msg in raw_msgs:
        msg.time = max(0, tick - prev_tick)
        prev_tick = tick
        track.append(msg)

    track.append(mido.MetaMessage("end_of_track", time=0))
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    mid.save(out)
    return out
