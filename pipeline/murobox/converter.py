"""End-to-end Phase 2 orchestrator: MP3/WAV -> N20 Format-0 MIDI and Raw MIDI -> N20 Format-0 MIDI."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import mido

from .adapter import AdaptationSummary, adapt_events_to_n20
from .audio_prep import PreparedAudio, prepare_audio
from .pitch_tracker import TranscriptionResult, transcribe_audio
from .quantizer import QuantizationSummary, export_format0_midi, quantize_and_filter_events
from .simulator import simulate_midi
from .specs import DEFAULT_CONSTRAINTS, N20Constraints
from .validator import ValidationReport, extract_note_events, validate_midi_file


@dataclass
class ConversionArtifacts:
    """All artifacts produced by a conversion or MIDI adaptation run."""

    output_dir: Path
    n20_midi_path: Path
    raw_midi_path: Path | None
    meta_json_path: Path
    report_json_path: Path
    preview_wav_path: Path | None
    vocal_stem_path: Path | None
    adaptation: AdaptationSummary
    quantization: QuantizationSummary
    validation: ValidationReport


def adapt_midi_file_to_n20(
    input_midi: str | Path,
    output_dir: str | Path,
    title: str | None = None,
    grid_subdivision: int = 16,
    impulse_ms: float = 40.0,
    force_transpose: int | None = None,
    render_preview: bool = True,
    constraints: N20Constraints = DEFAULT_CONSTRAINTS,
) -> ConversionArtifacts:
    """
    Adapt an existing arbitrary MIDI file to a 100% N20-compliant Format 0 MIDI file.
    Runs Step 2.3 (transpose/clamp/snap) + Step 2.4 (quantize/filter/export) + Phase 1 validation.
    """
    src = Path(input_midi)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    song_title = title or src.stem

    mid = mido.MidiFile(src)
    raw_events, bpm, _ = extract_note_events(mid, ignore_drums=True)

    adapted_events, adapt_summary = adapt_events_to_n20(
        raw_events, constraints=constraints, force_transpose=force_transpose
    )
    final_events, quant_summary = quantize_and_filter_events(
        adapted_events,
        bpm=bpm,
        grid_subdivision=grid_subdivision,
        impulse_duration_ms=impulse_ms,
        constraints=constraints,
    )

    n20_midi_path = out_dir / "song.mid"
    export_format0_midi(final_events, n20_midi_path, bpm=bpm, track_name=song_title)

    report = validate_midi_file(n20_midi_path, constraints=constraints)
    report_path = out_dir / "validation_report.json"
    report_path.write_text(report.to_json(), encoding="utf-8")

    preview_wav: Path | None = None
    if render_preview:
        preview_wav, _ = simulate_midi(n20_midi_path, out_dir / "preview_n20.wav")

    meta = {
        "title": song_title,
        "source_file": src.name,
        "bpm": round(bpm, 2),
        "duet": False,
        "offset_ms": 0.0,
        "files": {
            "midi": n20_midi_path.name,
            "preview_wav": preview_wav.name if preview_wav else None,
            "vocals": None,
            "validation_report": report_path.name,
        },
        "adaptation": asdict(adapt_summary),
        "quantization": asdict(quant_summary),
        "n20_valid": report.is_valid,
    }
    meta_path = out_dir / "meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    return ConversionArtifacts(
        output_dir=out_dir,
        n20_midi_path=n20_midi_path,
        raw_midi_path=src,
        meta_json_path=meta_path,
        report_json_path=report_path,
        preview_wav_path=preview_wav,
        vocal_stem_path=None,
        adaptation=adapt_summary,
        quantization=quant_summary,
        validation=report,
    )


def convert_audio_to_n20(
    input_audio: str | Path,
    output_dir: str | Path,
    title: str | None = None,
    separation: str = "auto",
    lead_source: str = "harmonic",
    pitch_engine: str = "auto",
    grid_subdivision: int = 16,
    impulse_ms: float = 40.0,
    force_transpose: int | None = None,
    render_preview: bool = True,
    constraints: N20Constraints = DEFAULT_CONSTRAINTS,
) -> ConversionArtifacts:
    """
    Full Phase 2 pipeline: MP3/WAV -> Step 2.1 (Prep/Demix) -> Step 2.2 (Pitch Track)
    -> Step 2.3 (C Major Transpose/Clamp/Snap) -> Step 2.4 (Quantize/Filter/Format-0 MIDI)
    -> Phase 1 Validation + optional WAV simulation preview.
    """
    src = Path(input_audio)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    song_title = title or src.stem

    # Step 2.1: Audio Ingestion & Source Separation
    prep: PreparedAudio = prepare_audio(
        src,
        work_dir=out_dir / "work",
        separation=separation,
        lead_source=lead_source,
    )

    # Step 2.2: Pitch Tracking & Raw MIDI
    transcription: TranscriptionResult = transcribe_audio(
        prep.melodic_stem_path,
        engine=pitch_engine,
    )
    raw_midi_path = out_dir / "work" / "raw_transcribed.mid"
    export_format0_midi(
        transcription.events,
        raw_midi_path,
        bpm=transcription.estimated_bpm,
        track_name=f"{song_title} (Raw)",
    )

    # Step 2.3: Range Filtering, Optimal C Major Transposition & Diatonic Snapping
    adapted_events, adapt_summary = adapt_events_to_n20(
        transcription.events,
        constraints=constraints,
        force_transpose=force_transpose,
    )

    # Step 2.4: Rhythmic Quantization, Collision Filtering & Format-0 MIDI Export
    final_events, quant_summary = quantize_and_filter_events(
        adapted_events,
        bpm=transcription.estimated_bpm,
        grid_subdivision=grid_subdivision,
        impulse_duration_ms=impulse_ms,
        constraints=constraints,
    )
    n20_midi_path = out_dir / "song.mid"
    export_format0_midi(
        final_events,
        n20_midi_path,
        bpm=transcription.estimated_bpm,
        track_name=song_title,
    )

    # Phase 1 Validation Guarantee
    report = validate_midi_file(n20_midi_path, constraints=constraints)
    report_path = out_dir / "validation_report.json"
    report_path.write_text(report.to_json(), encoding="utf-8")

    # Optional Acoustic Preview
    preview_wav: Path | None = None
    if render_preview:
        preview_wav, _ = simulate_midi(n20_midi_path, out_dir / "preview_n20.wav")

    # Copy vocal stem to pack root if available
    vocal_out: Path | None = None
    if prep.vocal_stem_path and prep.vocal_stem_path.exists():
        vocal_out = out_dir / "vocals.wav"
        vocal_out.write_bytes(prep.vocal_stem_path.read_bytes())

    meta = {
        "title": song_title,
        "source_file": src.name,
        "bpm": transcription.estimated_bpm,
        "duration_sec": prep.duration_sec,
        "duet": vocal_out is not None,
        "offset_ms": 0.0,
        "pipeline": {
            "separator": prep.separator_used,
            "pitch_engine": transcription.engine_used,
        },
        "files": {
            "midi": n20_midi_path.name,
            "preview_wav": preview_wav.name if preview_wav else None,
            "vocals": vocal_out.name if vocal_out else None,
            "validation_report": report_path.name,
        },
        "adaptation": asdict(adapt_summary),
        "quantization": asdict(quant_summary),
        "n20_valid": report.is_valid,
    }
    meta_path = out_dir / "meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    return ConversionArtifacts(
        output_dir=out_dir,
        n20_midi_path=n20_midi_path,
        raw_midi_path=raw_midi_path,
        meta_json_path=meta_path,
        report_json_path=report_path,
        preview_wav_path=preview_wav,
        vocal_stem_path=vocal_out,
        adaptation=adapt_summary,
        quantization=quant_summary,
        validation=report,
    )
