"""Generate sample MIDI files (valid N20 + intentionally invalid) for testing Phase 1."""

from __future__ import annotations

from pathlib import Path

import mido


def _write_events_format0(
    events: list[tuple[float, int, float, int]],
    output_path: Path,
    bpm: float = 100.0,
    ticks_per_beat: int = 480,
) -> Path:
    """
    Write (start_beats, note, duration_beats, velocity) events to a Format 0 MIDI file.
    """
    mid = mido.MidiFile(type=0, ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack()
    mid.tracks.append(track)

    tempo = mido.bpm2tempo(bpm)
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

    raw_msgs: list[tuple[int, int, mido.Message]] = []
    for start_b, note, dur_b, vel in events:
        start_tick = int(round(start_b * ticks_per_beat))
        end_tick = max(start_tick + 1, int(round((start_b + dur_b) * ticks_per_beat)))
        # Priority 0 for note_off before note_on at same tick
        raw_msgs.append((start_tick, 1, mido.Message("note_on", note=note, velocity=vel, time=0)))
        raw_msgs.append((end_tick, 0, mido.Message("note_off", note=note, velocity=0, time=0)))

    raw_msgs.sort(key=lambda item: (item[0], item[1]))
    prev_tick = 0
    for tick, _, msg in raw_msgs:
        msg.time = tick - prev_tick
        prev_tick = tick
        track.append(msg)

    track.append(mido.MetaMessage("end_of_track", time=0))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mid.save(output_path)
    return output_path


def generate_demo_midis(output_dir: str | Path) -> dict[str, Path]:
    """Generate a compliant N20 demo song and a deliberately broken stress-test MIDI."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Valid N20 Format-0 song: Twinkle Twinkle Little Star with simple C Major bass
    # Impulse duration ~0.07 beats at 100 BPM = 42 ms (< 50 ms recommendation!)
    imp = 0.07
    melody = [
        (0.0, 60), (1.0, 60), (2.0, 67), (3.0, 67),
        (4.0, 69), (5.0, 69), (6.0, 67),
        (8.0, 65), (9.0, 65), (10.0, 64), (11.0, 64),
        (12.0, 62), (13.0, 62), (14.0, 60),
    ]
    bass = [
        (0.0, 48), (2.0, 52), (4.0, 53), (6.0, 52),
        (8.0, 53), (10.0, 48), (12.0, 55), (14.0, 48),
    ]
    valid_events = [(t, n, imp, 96) for t, n in melody] + [(t, n, imp, 72) for t, n in bass]
    valid_path = _write_events_format0(valid_events, out_dir / "twinkle_n20_valid.mid", bpm=100.0)

    # 2. Broken test MIDI: out-of-range, sharps, rapid same-tine collision, >6 polyphony
    broken_events = [
        (0.0, 40, 0.5, 90),    # E2 -> OUT_OF_RANGE
        (0.5, 61, 0.5, 90),    # C#4 -> NON_DIATONIC
        (1.0, 60, 0.05, 90),
        (1.1, 60, 0.05, 90),   # 60ms later at 100 BPM -> SAME_TINE_COLLISION
        # 7 simultaneous notes at beat 2.0 -> POLYPHONY_EXCEEDED
        (2.0, 48, 0.4, 90),
        (2.0, 52, 0.4, 90),
        (2.0, 55, 0.4, 90),
        (2.0, 60, 0.4, 90),
        (2.0, 64, 0.4, 90),
        (2.0, 67, 0.4, 90),
        (2.0, 72, 0.4, 90),
    ]
    broken_path = _write_events_format0(broken_events, out_dir / "broken_n20_test.mid", bpm=100.0)

    return {"valid": valid_path, "broken": broken_path}
