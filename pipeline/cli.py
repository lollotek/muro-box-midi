"""Command-line interface for the Muro Box N20 Python pipeline."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .murobox.converter import adapt_midi_file_to_n20, convert_audio_to_n20
from .murobox.demo_songs import generate_demo_midis
from .murobox.duet import build_duet_pack
from .murobox.simulator import simulate_midi
from .murobox.specs import N20Constraints
from .murobox.validator import validate_midi_file


def _cmd_validate(args: argparse.Namespace) -> int:
    constraints = N20Constraints(
        min_same_note_interval_ms=args.min_same_gap_ms,
        max_polyphony=args.max_polyphony,
    )
    report = validate_midi_file(args.midi, constraints=constraints)
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.to_json(), encoding="utf-8")
        print(f"Saved JSON report to {out_path}")
    print(report.format_summary())
    return 0 if report.is_valid else 2


def _cmd_simulate(args: argparse.Namespace) -> int:
    out_wav = Path(args.out) if args.out else Path(args.midi).with_suffix(".wav")
    wav_path, engine = simulate_midi(
        midi_path=args.midi,
        wav_path=out_wav,
        soundfont_path=args.sf2,
        sample_rate=args.sample_rate,
        strict_n20_only=args.strict_n20,
    )
    print(f"Rendered {wav_path} using engine '{engine}'.")
    return 0


def _cmd_generate_demos(args: argparse.Namespace) -> int:
    paths = generate_demo_midis(args.out_dir)
    for label, path in paths.items():
        print(f"Generated {label} demo: {path}")
    return 0


def _cmd_adapt_midi(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir) if args.out_dir else Path("output") / Path(args.midi).stem
    artifacts = adapt_midi_file_to_n20(
        input_midi=args.midi,
        output_dir=out_dir,
        title=args.title,
        grid_subdivision=args.grid,
        impulse_ms=args.impulse_ms,
        force_transpose=args.transpose,
        render_preview=not args.no_preview,
    )
    print(f"Adapted MIDI saved to: {artifacts.n20_midi_path}")
    print(
        f"Transposition: {artifacts.adaptation.transposition_semitones:+d} st | "
        f"Clamped: {artifacts.adaptation.octave_clamped_count} | "
        f"Snapped: {artifacts.adaptation.snapped_chromatic_count}"
    )
    print(
        f"Quantized (1/{artifacts.quantization.grid_subdivision}): "
        f"{artifacts.quantization.output_notes} notes "
        f"(dropped {artifacts.quantization.dropped_same_tine_collisions} same-tine, "
        f"{artifacts.quantization.dropped_polyphony_excess} polyphony)"
    )
    print(artifacts.validation.format_summary())
    return 0 if artifacts.validation.is_valid else 2


def _cmd_convert(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir) if args.out_dir else Path("output") / Path(args.audio).stem
    artifacts = convert_audio_to_n20(
        input_audio=args.audio,
        output_dir=out_dir,
        title=args.title,
        separation=args.separation,
        lead_source=args.lead,
        pitch_engine=args.pitch_engine,
        grid_subdivision=args.grid,
        impulse_ms=args.impulse_ms,
        force_transpose=args.transpose,
        render_preview=not args.no_preview,
    )
    print(f"Converted N20 pack saved to: {artifacts.output_dir}")
    print(f"  MIDI:    {artifacts.n20_midi_path}")
    if artifacts.preview_wav_path:
        print(f"  Preview: {artifacts.preview_wav_path}")
    if artifacts.vocal_stem_path:
        print(f"  Vocals:  {artifacts.vocal_stem_path}")
    print(artifacts.validation.format_summary())
    return 0 if artifacts.validation.is_valid else 2


def _cmd_duet_pack(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir) if args.out_dir else Path("output") / f"{Path(args.midi).stem}_duet"
    meta_path = build_duet_pack(
        midi_path=args.midi,
        vocal_audio_path=args.vocals,
        pack_dir=out_dir,
        title=args.title,
    )
    print(f"Built Unplugged Duet Pack -> {meta_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="murobox-pipeline",
        description="Muro Box N20 MIDI Validation, Acoustic Simulation & Conversion Pipeline",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a MIDI file against N20 constraints")
    p_val.add_argument("midi", help="Path to input .mid file")
    p_val.add_argument("--json-out", help="Optional path to save full JSON validation report")
    p_val.add_argument("--min-same-gap-ms", type=float, default=180.0, help="Min recovery gap on same tine (ms)")
    p_val.add_argument("--max-polyphony", type=int, default=6, help="Max simultaneous notes")
    p_val.set_defaults(func=_cmd_validate)

    p_sim = sub.add_parser("simulate", help="Render a MIDI file to a Muro Box N20 WAV preview")
    p_sim.add_argument("midi", help="Path to input .mid file")
    p_sim.add_argument("-o", "--out", help="Output .wav path (defaults to <midi>.wav)")
    p_sim.add_argument("--sf2", help="Optional SoundFont (.sf2) path for FluidSynth")
    p_sim.add_argument("--sample-rate", type=int, default=44100, help="Audio sample rate")
    p_sim.add_argument("--strict-n20", action="store_true", help="Mute non-N20 notes during playback")
    p_sim.set_defaults(func=_cmd_simulate)

    p_demo = sub.add_parser("generate-demos", help="Generate valid & broken N20 test MIDIs")
    p_demo.add_argument("--out-dir", default="output/demos", help="Directory for demo MIDI files")
    p_demo.set_defaults(func=_cmd_generate_demos)

    p_adapt = sub.add_parser("adapt-midi", help="Adapt any MIDI file to N20-compliant Format 0 MIDI")
    p_adapt.add_argument("midi", help="Path to input .mid file")
    p_adapt.add_argument("-o", "--out-dir", help="Output pack directory")
    p_adapt.add_argument("--title", help="Track title for metadata")
    p_adapt.add_argument("--grid", type=int, default=16, choices=[4, 8, 16], help="Quantization grid (1/4, 1/8, 1/16)")
    p_adapt.add_argument("--impulse-ms", type=float, default=40.0, help="Impulse duration (ms, < 50)")
    p_adapt.add_argument("--transpose", type=int, help="Force semitone transposition instead of auto")
    p_adapt.add_argument("--no-preview", action="store_true", help="Skip rendering WAV preview")
    p_adapt.set_defaults(func=_cmd_adapt_midi)

    p_conv = sub.add_parser("convert", help="Convert MP3/WAV audio to N20-compliant Format 0 MIDI pack")
    p_conv.add_argument("audio", help="Path to input .mp3 / .wav file")
    p_conv.add_argument("-o", "--out-dir", help="Output pack directory")
    p_conv.add_argument("--title", help="Track title for metadata")
    p_conv.add_argument("--separation", default="auto", choices=["auto", "demucs", "hpss", "none"])
    p_conv.add_argument("--lead", default="harmonic", choices=["harmonic", "vocals"])
    p_conv.add_argument("--pitch-engine", default="auto", choices=["auto", "basic_pitch", "cqt_poly", "pyin"])
    p_conv.add_argument("--grid", type=int, default=16, choices=[4, 8, 16])
    p_conv.add_argument("--impulse-ms", type=float, default=40.0)
    p_conv.add_argument("--transpose", type=int, help="Force semitone transposition")
    p_conv.add_argument("--no-preview", action="store_true")
    p_conv.set_defaults(func=_cmd_convert)

    p_duet = sub.add_parser("duet-pack", help="Align vocal stem & N20 MIDI via DTW and build a Duet Pack")
    p_duet.add_argument("midi", help="Path to N20-compliant .mid file")
    p_duet.add_argument("vocals", help="Path to isolated vocal .wav / .mp3 file")
    p_duet.add_argument("-o", "--out-dir", help="Output Duet Pack directory")
    p_duet.add_argument("--title", help="Song title")
    p_duet.set_defaults(func=_cmd_duet_pack)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
