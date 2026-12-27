"""Phase 3: Unplugged Duet temporal alignment (DTW) and Duet Pack generator."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

import librosa
import mido
import numpy as np

from .validator import extract_note_events


@dataclass
class DtwAlignmentResult:
    """Temporal alignment metrics between a vocal audio stem and an N20 MIDI track."""

    recommended_offset_ms: float
    median_drift_ms: float
    max_abs_drift_ms: float
    frame_step_ms: float
    warping_cost: float


def compute_vocal_midi_alignment(
    vocal_audio_path: str | Path,
    midi_path: str | Path,
    sample_rate: int = 22050,
    hop_length: int = 512,
) -> DtwAlignmentResult:
    """
    Step 3.2: Compute RMS energy + spectral flux envelope of the vocal stem and
    align against a synthetic impulse envelope of the N20 MIDI pluck points via DTW.

    Returns a recommended global offset (ms) to synchronize vocal playback with
    the mechanical Muro Box performance, plus drift statistics.
    """
    y, sr = librosa.load(str(vocal_audio_path), sr=sample_rate, mono=True)
    frame_step_ms = (hop_length / sr) * 1000.0

    # Vocal feature envelope: normalized RMS energy + spectral flux onset strength
    rms = librosa.feature.rms(y=y, hop_length=hop_length)[0]
    flux = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length)
    n_frames = min(len(rms), len(flux))
    rms = rms[:n_frames]
    flux = flux[:n_frames]

    rms_norm = rms / max(float(np.max(rms)), 1e-6)
    flux_norm = flux / max(float(np.max(flux)), 1e-6)
    vocal_feat = np.vstack([rms_norm, flux_norm])

    # MIDI impulse envelope aligned to the same frame rate
    mid = mido.MidiFile(midi_path)
    events, _, midi_dur_ms = extract_note_events(mid)
    midi_frames = max(n_frames, int(np.ceil(midi_dur_ms / frame_step_ms)) + 1)
    midi_env = np.zeros(midi_frames, dtype=np.float64)
    midi_onset = np.zeros(midi_frames, dtype=np.float64)

    for ev in events:
        f_idx = int(round(ev.start_ms / frame_step_ms))
        if 0 <= f_idx < midi_frames:
            vel_w = ev.velocity / 127.0
            midi_onset[f_idx] = max(midi_onset[f_idx], vel_w)
            # Short exponentially decaying energy envelope for ~300 ms
            decay_frames = min(15, midi_frames - f_idx)
            for k in range(decay_frames):
                midi_env[f_idx + k] = max(midi_env[f_idx + k], vel_w * np.exp(-k / 5.0))

    midi_env = midi_env[:n_frames]
    midi_onset = midi_onset[:n_frames]
    midi_feat = np.vstack([midi_env, midi_onset])

    if n_frames < 4 or float(np.max(midi_onset)) < 1e-6 or float(np.max(rms_norm)) < 1e-6:
        return DtwAlignmentResult(
            recommended_offset_ms=0.0,
            median_drift_ms=0.0,
            max_abs_drift_ms=0.0,
            frame_step_ms=round(frame_step_ms, 2),
            warping_cost=0.0,
        )

    # Subsequence-friendly DTW on the 2D (RMS, Onset Flux) feature matrices
    D, wp = librosa.sequence.dtw(X=vocal_feat, Y=midi_feat, metric="euclidean")
    # wp rows are (vocal_frame, midi_frame); positive delta means vocal leads MIDI
    deltas_ms = (wp[:, 1] - wp[:, 0]) * frame_step_ms
    median_drift = float(np.median(deltas_ms))
    max_abs_drift = float(np.max(np.abs(deltas_ms)))
    cost = float(D[-1, -1]) / max(len(wp), 1)

    # Clamp recommended global offset to sane range [-500, +500] ms
    recommended_offset = float(np.clip(median_drift, -500.0, 500.0))

    return DtwAlignmentResult(
        recommended_offset_ms=round(recommended_offset, 1),
        median_drift_ms=round(median_drift, 1),
        max_abs_drift_ms=round(max_abs_drift, 1),
        frame_step_ms=round(frame_step_ms, 2),
        warping_cost=round(cost, 4),
    )


def build_duet_pack(
    midi_path: str | Path,
    vocal_audio_path: str | Path,
    pack_dir: str | Path,
    title: str | None = None,
) -> Path:
    """
    Create a standardized Unplugged Duet Pack directory containing:
      - song.mid
      - vocals.wav (or copied audio extension)
      - meta.json (with DTW-computed offset_ms & duet=True)
    Ready to drag-and-drop directly into the Web App Duet Player.
    """
    midi_src = Path(midi_path)
    vocal_src = Path(vocal_audio_path)
    out = Path(pack_dir)
    out.mkdir(parents=True, exist_ok=True)

    dest_midi = out / "song.mid"
    if midi_src.resolve() != dest_midi.resolve():
        shutil.copy2(midi_src, dest_midi)

    dest_vocal = out / f"vocals{vocal_src.suffix.lower()}"
    if vocal_src.resolve() != dest_vocal.resolve():
        shutil.copy2(vocal_src, dest_vocal)

    alignment = compute_vocal_midi_alignment(dest_vocal, dest_midi)

    meta_path = out / "meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        mid = mido.MidiFile(dest_midi)
        _, bpm, _ = extract_note_events(mid)
        meta = {
            "title": title or midi_src.stem,
            "bpm": round(bpm, 2),
            "files": {},
        }

    meta["title"] = title or meta.get("title", midi_src.stem)
    meta["duet"] = True
    meta["offset_ms"] = alignment.recommended_offset_ms
    meta["dtw_alignment"] = asdict(alignment)
    meta.setdefault("files", {})
    meta["files"]["midi"] = dest_midi.name
    meta["files"]["vocals"] = dest_vocal.name

    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta_path
