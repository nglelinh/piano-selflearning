#!/usr/bin/env python3
"""Piano Studio Pipeline — 1-command automation from sheet/JSON to Split-Screen HD videos & Jekyll lesson."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Allow running directly as `python3 piano_studio/pipeline.py`
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from audio_synth import render_score_audio
from lesson_generator import generate_lesson_markdown
from sheet_processor import engrave_json_sheet, process_pdf_sheet
from video_renderer import render_split_screen_video


def run_pipeline(
    score_path: Path,
    chapter: str,
    order: int,
    pdf_path: Path | None = None,
    slow_ratio: float = 0.75,
    measures_per_system: int = 4,
    bass_hints: bool = True,
    commit: bool = False,
    push: bool = False,
) -> dict[str, Path]:
    repo_root = SCRIPT_DIR.parent
    score = json.loads(score_path.read_text(encoding="utf-8"))
    score["slow_ratio"] = slow_ratio
    slug = score["slug"]
    staves_per_system = int(score.get("staves_per_system", 2))
    effective_bass_hints = bool(bass_hints and staves_per_system == 2)

    sheet_dir = repo_root / "assets" / "sheets" / slug
    video_dir = repo_root / "assets" / "videos"
    sheet_dir.mkdir(parents=True, exist_ok=True)
    video_dir.mkdir(parents=True, exist_ok=True)

    out_pdf = sheet_dir / f"{slug}.pdf"

    # 1. Sheet processing (PDF crop OR JSON engraving -> PDF + crisp PNG pages with bass-clef hints)
    if pdf_path is not None:
        if pdf_path.resolve() != out_pdf.resolve():
            shutil.copy2(pdf_path, out_pdf)
        png_paths, system_crops = process_pdf_sheet(
            pdf_path=out_pdf,
            png_dir=sheet_dir,
            measures_per_system=measures_per_system,
            system_measure_counts=score.get("system_measure_counts"),
            staves_per_system=staves_per_system,
            system_measure_x_ranges=score.get("system_measure_x_ranges"),
            score=score,
            bass_hints=effective_bass_hints,
            rebuild_pdf=effective_bass_hints,
        )
    else:
        png_paths, system_crops = engrave_json_sheet(
            score=score,
            output_pdf=out_pdf,
            png_dir=sheet_dir,
            measures_per_system=measures_per_system,
            bass_hints=effective_bass_hints,
        )

    # 2. Synthesize 48kHz stereo audio & render 16:9 Full HD Split-Screen videos (75% & 100%)
    vid_slow = video_dir / f"{slug}-{int(round(slow_ratio * 100))}.mp4"
    vid_full = video_dir / f"{slug}-100.mp4"

    with tempfile.TemporaryDirectory(prefix="piano_studio_") as tmp:
        tmp_dir = Path(tmp)
        for ratio, out_mp4 in ((slow_ratio, vid_slow), (1.0, vid_full)):
            wav_path = tmp_dir / f"{slug}_{int(round(ratio * 100))}.wav"
            total_s, events = render_score_audio(score, wav_path, tempo_ratio=ratio)
            render_split_screen_video(
                score=score,
                system_crops=system_crops,
                events=events,
                audio_wav=wav_path,
                total_duration_s=total_s,
                output_mp4=out_mp4,
                tempo_ratio=ratio,
            )

    # 3. Generate standardized 4-section Jekyll Markdown lesson
    lesson_md = generate_lesson_markdown(
        score=score,
        chapter=chapter,
        order=order,
        slug=slug,
        video_slow_rel=str(vid_slow.relative_to(repo_root)),
        video_full_rel=str(vid_full.relative_to(repo_root)),
        sheet_png_rels=[str(p.relative_to(repo_root)) for p in png_paths],
        sheet_pdf_rel=str(out_pdf.relative_to(repo_root)),
        repo_root=repo_root,
        bass_hints=effective_bass_hints,
    )

    # 4. Optional git commit & push to GitHub Pages
    if commit or push:
        subprocess.run(
            ["git", "add", str(sheet_dir), str(vid_slow), str(vid_full), str(lesson_md)],
            cwd=repo_root,
            check=True,
        )
        subprocess.run(
            ["git", "commit", "-m", f"Add piano lesson: {score['title']} (ch{int(chapter):02d})"],
            cwd=repo_root,
            check=True,
        )
        if push:
            subprocess.run(["git", "push", "origin", "main"], cwd=repo_root, check=True)

    return {
        "pdf": out_pdf,
        "video_slow": vid_slow,
        "video_full": vid_full,
        "lesson_md": lesson_md,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Piano Studio Pipeline — 1-command production for Piano Self-Learning."
    )
    parser.add_argument("--score", required=True, type=Path, help="Path to JSON score file.")
    parser.add_argument("--pdf", type=Path, default=None, help="Optional original sheet PDF.")
    parser.add_argument("--chapter", required=True, help="Chapter number (e.g. 00, 01, 02).")
    parser.add_argument("--order", required=True, type=int, help="Lesson order within chapter.")
    parser.add_argument("--slow-ratio", type=float, default=0.75, help="Slow practice ratio (default 0.75).")
    parser.add_argument("--measures-per-system", type=int, default=4, help="Measures per staff system.")
    parser.add_argument(
        "--no-bass-hints",
        action="store_true",
        help="Disable indigo C–B note-name hints below the bass-clef staff (enabled by default).",
    )
    parser.add_argument("--commit", action="store_true", help="Commit generated files to git.")
    parser.add_argument("--push", action="store_true", help="Push commit to origin/main.")
    args = parser.parse_args()

    result = run_pipeline(
        score_path=args.score.resolve(),
        chapter=args.chapter,
        order=args.order,
        pdf_path=args.pdf.resolve() if args.pdf else None,
        slow_ratio=args.slow_ratio,
        measures_per_system=args.measures_per_system,
        bass_hints=not args.no_bass_hints,
        commit=args.commit,
        push=args.push,
    )
    print("Hoàn tất Piano Studio Pipeline:")
    for k, v in result.items():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()
