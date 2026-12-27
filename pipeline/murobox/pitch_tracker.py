"""Step 2.2: Pitch tracking and raw note transcription (Basic Pitch or librosa pYIN)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np

from .validator import MidiNoteEvent


@dataclass
class TranscriptionResult:
    """Raw transcribed note events and tempo estimate before N20 adaptation."""

    events: list[MidiNoteEvent]
    estimated_bpm: float
    engine_used: str  # "basic_pitch" | "cqt_poly" | "librosa_pyin"


def estimate_tempo_bpm(y: np.ndarray, sr: int) -> float:
    """Estimate global song tempo in BPM using librosa beat tracking."""
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    if isinstance(tempo, np.ndarray):
        bpm = float(tempo.flat[0]) if tempo.size > 0 else 100.0
    else:
        bpm = float(tempo)
    if not np.isfinite(bpm) or bpm < 45.0 or bpm > 210.0:
        bpm = 100.0
    return round(bpm, 2)


def _try_basic_pitch(audio_path: Path) -> list[MidiNoteEvent] | None:
    """Run Spotify Basic Pitch polyphonic transcription if installed."""
    try:
        from basic_pitch.inference import predict
    except ImportError:
        return None

    _, _, note_events = predict(str(audio_path))
    events: list[MidiNoteEvent] = []
    for start_s, end_s, pitch, amplitude, _ in note_events:
        vel = int(np.clip(round(float(amplitude) * 127.0), 32, 127))
        events.append(
            MidiNoteEvent(
                note=int(round(pitch)),
                start_ms=float(start_s) * 1000.0,
                duration_ms=max(20.0, float(end_s - start_s) * 1000.0),
                velocity=vel,
            )
        )
    events.sort(key=lambda e: (e.start_ms, e.note))
    return events


def transcribe_pyin(
    y: np.ndarray,
    sr: int,
    fmin_note: str = "C2",
    fmax_note: str = "C6",
    min_note_duration_ms: float = 80.0,
) -> list[MidiNoteEvent]:
    """
    Transcribe dominant melodic topline using librosa pYIN pitch tracking
    combined with onset-guided note segmentation.
    """
    hop_length = 512
    f0, voiced_flag, voiced_probs = librosa.pyin(
        y,
        fmin=librosa.note_to_hz(fmin_note),
        fmax=librosa.note_to_hz(fmax_note),
        sr=sr,
        hop_length=hop_length,
    )
    times_ms = librosa.frames_to_time(np.arange(len(f0)), sr=sr, hop_length=hop_length) * 1000.0
    rms = librosa.feature.rms(y=y, hop_length=hop_length)[0]
    rms_max = float(np.max(rms)) if rms.size > 0 else 1.0
    rms_norm = rms / max(rms_max, 1e-6)

    # Detect musical onsets to split repeated pitches cleanly
    onset_frames = set(
        librosa.onset.onset_detect(y=y, sr=sr, hop_length=hop_length, backtrack=True).tolist()
    )

    events: list[MidiNoteEvent] = []
    current_pitch: int | None = None
    seg_start_idx: int = 0
    seg_rms_values: list[float] = []

    def flush_segment(end_idx: int) -> None:
        nonlocal current_pitch, seg_rms_values
        if current_pitch is None or end_idx <= seg_start_idx:
            return
        start_ms = float(times_ms[seg_start_idx])
        end_ms = float(times_ms[min(end_idx, len(times_ms) - 1)])
        dur_ms = end_ms - start_ms
        if dur_ms >= min_note_duration_ms:
            avg_rms = float(np.mean(seg_rms_values)) if seg_rms_values else 0.5
            vel = int(np.clip(round(48 + avg_rms * 79), 40, 127))
            events.append(
                MidiNoteEvent(
                    note=current_pitch,
                    start_ms=start_ms,
                    duration_ms=dur_ms,
                    velocity=vel,
                )
            )

    for idx in range(len(f0)):
        is_voiced = bool(voiced_flag[idx]) and np.isfinite(f0[idx]) and float(voiced_probs[idx]) >= 0.35
        midi_pitch = int(round(float(librosa.hz_to_midi(f0[idx])))) if is_voiced else None
        is_onset = idx in onset_frames

        if not is_voiced:
            flush_segment(idx)
            current_pitch = None
            seg_rms_values = []
            continue

        if current_pitch is None:
            current_pitch = midi_pitch
            seg_start_idx = idx
            seg_rms_values = [float(rms_norm[idx])]
        elif midi_pitch != current_pitch or (is_onset and (idx - seg_start_idx) >= 3):
            flush_segment(idx)
            current_pitch = midi_pitch
            seg_start_idx = idx
            seg_rms_values = [float(rms_norm[idx])]
        else:
            seg_rms_values.append(float(rms_norm[idx]))

    flush_segment(len(f0) - 1)
    events.sort(key=lambda e: (e.start_ms, e.note))
    return events


def transcribe_cqt_poly(
    y: np.ndarray,
    sr: int,
    bpm: float,
    min_midi: int = 48,  # C3
    n_bins: int = 36,    # C3..B5 (3 octaves)
    max_notes_per_onset: int = 2,
    db_threshold: float = -32.0,
) -> list[MidiNoteEvent]:
    """
    Attack-driven Polyphonic Constant-Q Transform (CQT) transcriber (v2).

    Improvements over naive magnitude CQT:
    - Computes semitone-aligned log-CQT (dB) across C3..B5
    - Attenuates 2nd/3rd harmonic overtones to prevent octave/fifth ghost notes
    - Uses positive log-spectral attack flux (newly struck notes) rather than
      raw sustained energy, preventing piano sustain-pedal / pad drone re-triggering
    - Applies gentle melodic register tilt favoring C4..A5 melody over low-mid mud
    - Triggers cleanly on detected musical onsets + active rhythmic anchors
    """
    hop_length = 512
    C = np.abs(
        librosa.cqt(
            y,
            sr=sr,
            hop_length=hop_length,
            fmin=float(librosa.midi_to_hz(min_midi)),
            n_bins=n_bins,
            bins_per_octave=12,
        )
    )
    if C.size == 0:
        return []

    n_frames = C.shape[1]
    frame_times_ms = librosa.frames_to_time(np.arange(n_frames), sr=sr, hop_length=hop_length) * 1000.0

    # Mild harmonic overtone suppression (2nd harmonic = +12 st, 3rd harmonic = +19 st)
    M = C.copy()
    for b in range(n_bins):
        if b + 12 < n_bins:
            M[b + 12] = np.maximum(0.0, M[b + 12] - 0.35 * C[b])
        if b + 19 < n_bins:
            M[b + 19] = np.maximum(0.0, M[b + 19] - 0.20 * C[b])

    M_max = float(np.max(M))
    if M_max < 1e-8:
        return []

    # Gentle melodic register tilt: boost upper midrange / treble (C4..A5) so
    # piano riffs and lead melodies are not drowned out by low-mid bass/pads.
    bin_indices = np.arange(n_bins, dtype=np.float64)
    register_tilt = 0.72 + 0.58 * (bin_indices / max(1, n_bins - 1))  # 0.72 at C3 -> 1.30 at B5
    M_tilted = M * register_tilt[:, None]
    M_tilted_max = float(np.max(M_tilted))
    M_db = librosa.amplitude_to_db(M_tilted, ref=M_tilted_max)
    M_norm = M_tilted / max(M_tilted_max, 1e-8)

    # Positive dB attack flux (2-frame lookback catches crisp piano/string attacks
    # while ignoring already-ringing sustained notes!)
    M_db_clamped = np.maximum(M_db, -60.0)
    db_flux = np.zeros_like(M_db_clamped)
    db_flux[:, 1:] = np.maximum(0.0, M_db_clamped[:, 1:] - M_db_clamped[:, :-1])
    db_flux[:, 2:] = np.maximum(db_flux[:, 2:], M_db_clamped[:, 2:] - M_db_clamped[:, :-2])
    # Normalize dB flux to [0..1] (a +12 dB jump = full attack)
    flux_norm = np.clip(db_flux / 12.0, 0.0, 1.0)

    # Active energy mask (reject quiet ambient/crowd intros)
    rms = librosa.feature.rms(y=y, hop_length=hop_length)[0][:n_frames]
    rms_med = float(np.median(rms[rms > 1e-5])) if np.any(rms > 1e-5) else 0.0
    active_rms_floor = rms_med * 0.18

    # Primary trigger points: real musical onsets (super-flux style via CQT flux!)
    onset_env = np.mean(flux_norm, axis=0)
    onset_frames = librosa.onset.onset_detect(
        onset_envelope=onset_env,
        sr=sr,
        hop_length=hop_length,
        delta=0.035,
        wait=3,
    )
    eighth_ms = (60_000.0 / max(50.0, min(200.0, bpm))) / 2.0
    duration_ms = float(frame_times_ms[-1]) if n_frames > 0 else 0.0

    sample_times_ms: list[float] = [float(frame_times_ms[f]) for f in onset_frames if f < n_frames]
    sample_times_ms.sort()

    # Fill long legato gaps (> 1.4 * eighth_ms) in active regions with 1/8th anchors
    t = 0.0
    merged_times: list[float] = list(sample_times_ms)
    while t < duration_ms:
        f_idx = int(np.argmin(np.abs(frame_times_ms - t)))
        if rms[f_idx] >= active_rms_floor * 1.4:
            if not any(abs(existing - t) < eighth_ms * 0.70 for existing in sample_times_ms):
                merged_times.append(t)
        t += eighth_ms
    merged_times.sort()

    events: list[MidiNoteEvent] = []
    min_spacing_ms = max(95.0, eighth_ms * 0.48)
    last_sample_ms = -1e9
    last_pitch_time: dict[int, float] = {}

    for t_ms in merged_times:
        if t_ms - last_sample_ms < min_spacing_ms:
            continue
        f_idx = int(np.argmin(np.abs(frame_times_ms - t_ms)))
        if f_idx >= n_frames or rms[f_idx] < active_rms_floor:
            continue

        f_start = max(0, f_idx - 1)
        f_end = min(n_frames, f_idx + 2)
        mag_win = np.max(M_norm[:, f_start:f_end], axis=1)
        flux_win = np.max(flux_norm[:, f_start:f_end], axis=1)
        db_win = np.max(M_db[:, f_start:f_end], axis=1)

        # Attack-dominant scoring: newly struck notes strongly outscore sustained drones
        score = flux_win * (0.35 + 0.65 * mag_win) + 0.14 * mag_win
        peak_score = float(np.max(score))
        if peak_score < 0.09:
            continue

        # Local spectral peak-picking across semitone bins
        candidates: list[tuple[float, int, float, float]] = []
        for b in range(n_bins):
            if db_win[b] < db_threshold:
                continue
            left_ok = (b == 0) or (score[b] >= score[b - 1])
            right_ok = (b == n_bins - 1) or (score[b] >= score[b + 1])
            if not (left_ok and right_ok):
                continue

            midi_note = min_midi + b
            # Require a genuine attack if this same pitch was recently struck (kills sustain drone)
            prev_t = last_pitch_time.get(midi_note, -1e9)
            if (t_ms - prev_t) < 420.0 and flux_win[b] < 0.22:
                continue

            if score[b] >= peak_score * 0.62:
                candidates.append((float(score[b]), midi_note, float(mag_win[b]), float(flux_win[b])))

        if not candidates:
            continue

        candidates.sort(key=lambda item: item[0], reverse=True)
        chosen = candidates[:max_notes_per_onset]
        last_sample_ms = t_ms

        for sc, midi_note, mag, flx in chosen:
            vel = int(np.clip(round(58 + (0.5 * mag + 0.5 * flx) * 62), 54, 122))
            last_pitch_time[midi_note] = t_ms
            events.append(
                MidiNoteEvent(
                    note=midi_note,
                    start_ms=t_ms,
                    duration_ms=120.0,
                    velocity=vel,
                )
            )

    events.sort(key=lambda e: (e.start_ms, e.note))
    return events


def transcribe_audio(
    audio_path: str | Path,
    engine: str = "auto",  # "auto" | "basic_pitch" | "cqt_poly" | "pyin"
    sample_rate: int = 22050,
) -> TranscriptionResult:
    """
    Step 2.2: Transcribe an audio stem into raw MidiNoteEvents and estimate BPM.
    """
    path = Path(audio_path)
    y, sr = librosa.load(str(path), sr=sample_rate, mono=True)
    bpm = estimate_tempo_bpm(y, sr)

    if engine in ("auto", "basic_pitch"):
        bp_events = _try_basic_pitch(path)
        if bp_events is not None:
            return TranscriptionResult(
                events=bp_events,
                estimated_bpm=bpm,
                engine_used="basic_pitch",
            )
        if engine == "basic_pitch":
            raise RuntimeError(
                "Basic Pitch requested explicitly, but 'basic-pitch' is not installed. "
                "Install pipeline/requirements-ml.txt or use engine='auto'/'cqt_poly'/'pyin'."
            )

    if engine in ("auto", "cqt_poly"):
        events = transcribe_cqt_poly(y, sr, bpm=bpm)
        return TranscriptionResult(
            events=events,
            estimated_bpm=bpm,
            engine_used="cqt_poly",
        )

    events = transcribe_pyin(y, sr)
    return TranscriptionResult(
        events=events,
        estimated_bpm=bpm,
        engine_used="librosa_pyin",
    )
