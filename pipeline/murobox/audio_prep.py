"""Step 2.1: Audio ingestion, -1.0 dBFS normalization, mono conversion & source separation."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf


TARGET_PEAK_LINEAR = 10.0 ** (-1.0 / 20.0)  # -1.0 dBFS (~0.89125)


@dataclass
class PreparedAudio:
    """Outputs from Step 2.1 audio preparation and demixing."""

    source_path: Path
    sample_rate: int
    duration_sec: float
    separator_used: str  # "htdemucs" | "hpss_harmonic" | "none"
    melodic_stem_path: Path
    vocal_stem_path: Path | None
    normalized_mono_path: Path


def peak_normalize(audio: np.ndarray, target_peak: float = TARGET_PEAK_LINEAR) -> np.ndarray:
    """Peak-normalize waveform to target linear peak (-1.0 dBFS by default)."""
    if audio.size == 0:
        return audio
    peak = float(np.max(np.abs(audio)))
    if peak < 1e-9:
        return audio
    return (audio / peak) * target_peak


def _try_demucs_separate(audio_path: Path, work_dir: Path, model: str = "htdemucs") -> tuple[Path, Path] | None:
    """
    Attempt 4-stem source separation with Demucs (HTDemucs v4) if installed.
    Separates into drums, bass, vocals, and other (piano/strings/guitars).
    Returns (melodic_other_path, vocal_stem_path) or None if demucs is unavailable.
    """
    demucs_bin = shutil.which("demucs")
    cmd_base: list[str] | None = None
    if demucs_bin:
        cmd_base = [demucs_bin]
    else:
        try:
            import demucs  # noqa: F401
            cmd_base = [sys.executable, "-m", "demucs"]
        except ImportError:
            return None

    demucs_out = work_dir / "demucs_out"
    demucs_out.mkdir(parents=True, exist_ok=True)
    # Full 4-stem separation isolates 'other.wav' (pure piano/strings/lead,
    # zero drums/bass/vocals) AND 'vocals.wav' for Unplugged Duet Mode!
    cmd = [
        *cmd_base,
        "-n",
        model,
        "-o",
        str(demucs_out),
        str(audio_path),
    ]
    subprocess.run(cmd, check=True)

    stem_dir = demucs_out / model / audio_path.stem
    vocals = stem_dir / "vocals.wav"
    other = stem_dir / "other.wav"
    no_vocals = stem_dir / "no_vocals.wav"
    melodic = other if other.exists() else no_vocals
    if vocals.exists() and melodic.exists():
        return melodic, vocals
    return None


def prepare_audio(
    input_path: str | Path,
    work_dir: str | Path,
    sample_rate: int = 22050,
    separation: str = "auto",  # "auto" | "demucs" | "hpss" | "none"
    lead_source: str = "harmonic",  # "harmonic" | "vocals"
) -> PreparedAudio:
    """
    Step 2.1: Load MP3/WAV, peak-normalize to -1.0 dBFS, downmix to mono,
    and run source separation (HTDemucs if installed, otherwise HPSS harmonic isolation).
    """
    src = Path(input_path)
    out_dir = Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Load and normalize mono
    y, sr = librosa.load(str(src), sr=sample_rate, mono=True)
    y = peak_normalize(y, TARGET_PEAK_LINEAR)
    duration_sec = float(len(y) / sr)

    norm_path = out_dir / "normalized_mono.wav"
    sf.write(norm_path, y, sr, subtype="PCM_16")

    vocal_stem_path: Path | None = None
    melodic_stem_path = norm_path
    separator_used = "none"

    if separation in ("auto", "demucs"):
        demucs_result = _try_demucs_separate(src, out_dir)
        if demucs_result is not None:
            no_vocals_path, vocals_path = demucs_result
            # Downmix & normalize stems to consistent SR
            y_voc, _ = librosa.load(str(vocals_path), sr=sample_rate, mono=True)
            y_voc = peak_normalize(y_voc, TARGET_PEAK_LINEAR)
            vocal_stem_path = out_dir / "vocals.wav"
            sf.write(vocal_stem_path, y_voc, sample_rate, subtype="PCM_16")

            y_inst, _ = librosa.load(str(no_vocals_path), sr=sample_rate, mono=True)
            y_inst = peak_normalize(y_inst, TARGET_PEAK_LINEAR)
            inst_path = out_dir / "melodic_stem.wav"
            sf.write(inst_path, y_inst, sample_rate, subtype="PCM_16")

            melodic_stem_path = vocal_stem_path if lead_source == "vocals" else inst_path
            separator_used = "htdemucs"
            return PreparedAudio(
                source_path=src,
                sample_rate=sample_rate,
                duration_sec=round(duration_sec, 3),
                separator_used=separator_used,
                melodic_stem_path=melodic_stem_path,
                vocal_stem_path=vocal_stem_path,
                normalized_mono_path=norm_path,
            )
        elif separation == "demucs":
            raise RuntimeError(
                "Demucs requested explicitly, but 'demucs' is not installed. "
                "Install pipeline/requirements-ml.txt or use separation='auto'/'hpss'."
            )

    if separation in ("auto", "hpss"):
        # Fast CPU-friendly Harmonic-Percussive Source Separation:
        # strips drums/transients and isolates tonal melodic content.
        y_harmonic, _ = librosa.effects.hpss(y, margin=2.0)
        y_harmonic = peak_normalize(y_harmonic, TARGET_PEAK_LINEAR)
        melodic_stem_path = out_dir / "melodic_stem.wav"
        sf.write(melodic_stem_path, y_harmonic, sr, subtype="PCM_16")
        separator_used = "hpss_harmonic"

    return PreparedAudio(
        source_path=src,
        sample_rate=sr,
        duration_sec=round(duration_sec, 3),
        separator_used=separator_used,
        melodic_stem_path=melodic_stem_path,
        vocal_stem_path=vocal_stem_path,
        normalized_mono_path=norm_path,
    )
