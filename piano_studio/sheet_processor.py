"""Sheet music engraving (JSON -> PDF/PNG) and PDF system/barline extraction."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from audio_synth import note_to_midi


@dataclass
class SystemCrop:
    """One cropped grand-staff system ready for split-screen video rendering."""

    system_idx: int
    image: Image.Image
    measure_indices: list[int]
    measure_x_ranges: list[tuple[int, int]]  # (x_start, x_end) in pixels of `image`


DIATONIC_INDEX = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}


def _note_diatonic_step(note_name: str) -> tuple[int, str]:
    """Return (diatonic step relative to C4=0, accidental ''|'#'|'b')."""
    s = note_name.strip()
    letter = s[0].upper()
    acc = ""
    rest = s[1:]
    if rest and rest[0] in ("#", "b"):
        acc = rest[0]
        rest = rest[1:]
    octave = int(rest)
    step = (octave - 4) * 7 + DIATONIC_INDEX[letter]
    return step, acc


def _draw_grand_staff_system(
    c: canvas.Canvas,
    x_left: float,
    y_top: float,
    width: float,
    measures: list[dict[str, Any]],
    m_start_idx: int,
    time_sig: str,
    key_sig: str,
    is_first_system: bool,
) -> list[tuple[float, float]]:
    """Draw one grand-staff system on a ReportLab canvas; return measure x ranges in PDF points."""
    line_gap = 6.0
    treble_bottom = y_top - 4 * line_gap
    bass_top = treble_bottom - 34.0
    bass_bottom = bass_top - 4 * line_gap

    # Staff lines
    c.setStrokeColorRGB(0.15, 0.15, 0.15)
    c.setLineWidth(0.75)
    for i in range(5):
        y_t = treble_bottom + i * line_gap
        y_b = bass_bottom + i * line_gap
        c.line(x_left, y_t, x_left + width, y_t)
        c.line(x_left, y_b, x_left + width, y_b)

    # Left system barline & brace
    c.setLineWidth(1.5)
    c.line(x_left, bass_bottom, x_left, y_top)
    c.setLineWidth(1.0)
    c.line(x_left - 4, bass_bottom, x_left - 4, y_top)

    # Clef labels (clean typographic markers compatible with built-in fonts)
    c.setFillColorRGB(0.1, 0.1, 0.1)
    c.setFont("Times-Bold", 15)
    c.drawString(x_left + 5, treble_bottom + 6, "G")
    c.drawString(x_left + 5, bass_bottom + 8, "F:")

    header_w = 24.0
    if is_first_system:
        num, den = time_sig.split("/")
        c.setFont("Helvetica-Bold", 11)
        c.drawString(x_left + 23, treble_bottom + 13, num)
        c.drawString(x_left + 23, treble_bottom + 3, den)
        c.drawString(x_left + 23, bass_bottom + 13, num)
        c.drawString(x_left + 23, bass_bottom + 3, den)
        header_w = 38.0

    # Measure layout
    n_m = len(measures)
    usable_w = width - header_w
    m_w = usable_w / max(1, n_m)
    beats_per_m = int(time_sig.split("/")[0])
    x_ranges: list[tuple[float, float]] = []

    for idx, measure in enumerate(measures):
        mx0 = x_left + header_w + idx * m_w
        mx1 = mx0 + m_w
        x_ranges.append((mx0, mx1))

        # Measure number
        c.setFillColorRGB(0.45, 0.45, 0.45)
        c.setFont("Helvetica", 7.5)
        c.drawString(mx0 + 2, y_top + 12, str(m_start_idx + idx + 1))

        # Chord symbol
        chord = measure.get("chord")
        if chord:
            c.setFillColorRGB(0.08, 0.35, 0.58)
            c.setFont("Helvetica-Bold", 9.5)
            c.drawString(mx0 + 14, y_top + 11, chord)

        # Barline at end of measure
        c.setStrokeColorRGB(0.15, 0.15, 0.15)
        is_last = idx == n_m - 1 and measure.get("is_final", False)
        if is_last:
            c.setLineWidth(0.9)
            c.line(mx1 - 3.5, bass_bottom, mx1 - 3.5, y_top)
            c.setLineWidth(2.2)
            c.line(mx1, bass_bottom, mx1, y_top)
        else:
            c.setLineWidth(0.85)
            c.line(mx1, bass_bottom, mx1, y_top)

        # Pedal marking
        if measure.get("pedal_mark"):
            c.setFillColorRGB(0.25, 0.25, 0.25)
            c.setFont("Times-Italic", 8.5)
            c.drawString(mx0 + 4, bass_bottom - 13, "Ped.")

        # Draw RH (treble) and LH (bass) notes
        for hand_key, is_treble in (("rh", True), ("lh", False)):
            for item in measure.get(hand_key, []):
                beat = float(item["beat"])
                dur = float(item["dur"])
                notes = item["notes"] if isinstance(item["notes"], list) else [item["notes"]]
                fingering = item.get("finger")

                nx = mx0 + 12.0 + (beat / beats_per_m) * (m_w - 18.0)
                ys = []
                for n_str in notes:
                    step, acc = _note_diatonic_step(n_str)
                    if is_treble:
                        # E4 is step 2 -> treble_bottom
                        ny = treble_bottom + (step - 2) * (line_gap / 2.0)
                    else:
                        # G2 is step -10 -> bass_bottom
                        ny = bass_bottom + (step + 10) * (line_gap / 2.0)
                    ys.append(ny)

                    # Ledger lines if needed
                    c.setStrokeColorRGB(0.15, 0.15, 0.15)
                    c.setLineWidth(0.75)
                    if is_treble:
                        if step <= 0:  # C4 and below
                            for ls in range(0, step - 1, -2):
                                ly = treble_bottom + (ls - 2) * (line_gap / 2.0)
                                c.line(nx - 6, ly, nx + 6, ly)
                        elif step >= 12:  # A5 and above
                            for ls in range(12, step + 1, 2):
                                ly = treble_bottom + (ls - 2) * (line_gap / 2.0)
                                c.line(nx - 6, ly, nx + 6, ly)
                    else:
                        if step >= 0:  # C4 and above
                            for ls in range(0, step + 1, 2):
                                ly = bass_bottom + (ls + 10) * (line_gap / 2.0)
                                c.line(nx - 6, ly, nx + 6, ly)

                    # Accidental
                    if acc:
                        c.setFillColorRGB(0.1, 0.1, 0.1)
                        c.setFont("Helvetica-Bold", 8.5)
                        c.drawString(nx - 9.5, ny - 3, acc)

                    # Notehead (open for half/whole, filled for quarter/eighth)
                    is_open = dur >= 2.0
                    c.setStrokeColorRGB(0.08, 0.08, 0.08)
                    c.setLineWidth(1.0)
                    if is_open:
                        c.setFillColorRGB(1, 1, 1)
                        c.ellipse(nx - 3.6, ny - 2.6, nx + 3.6, ny + 2.6, stroke=1, fill=1)
                    else:
                        c.setFillColorRGB(0.08, 0.08, 0.08)
                        c.ellipse(nx - 3.6, ny - 2.6, nx + 3.6, ny + 2.6, stroke=1, fill=1)

                    # Dotted note
                    if abs(dur - 3.0) < 0.05 or abs(dur - 1.5) < 0.05:
                        c.setFillColorRGB(0.08, 0.08, 0.08)
                        c.circle(nx + 6.0, ny + 0.8, 1.2, stroke=0, fill=1)

                # Stem (skip for whole notes)
                if dur < 3.8 and ys:
                    y_min, y_max = min(ys), max(ys)
                    c.setStrokeColorRGB(0.08, 0.08, 0.08)
                    c.setLineWidth(0.95)
                    if is_treble:
                        c.line(nx + 3.4, y_min, nx + 3.4, y_max + 19.0)
                        if dur <= 0.6:  # eighth-note flag
                            c.line(nx + 3.4, y_max + 19.0, nx + 8.0, y_max + 13.0)
                    else:
                        c.line(nx - 3.4, y_max, nx - 3.4, y_min - 19.0)
                        if dur <= 0.6:
                            c.line(nx - 3.4, y_min - 19.0, nx + 1.5, y_min - 13.0)

                # Fingering number
                if fingering is not None and ys:
                    c.setFillColorRGB(0.25, 0.25, 0.25)
                    c.setFont("Helvetica", 7.5)
                    fy = (max(ys) + 21.5) if is_treble else (min(ys) - 25.0)
                    c.drawCentredString(nx, fy, str(fingering))

    return x_ranges


def engrave_json_sheet(
    score: dict[str, Any],
    output_pdf: Path,
    png_dir: Path,
    measures_per_system: int = 4,
    render_scale: float = 2.6,
) -> tuple[list[Path], list[SystemCrop]]:
    """Engrave a JSON score to a clean PDF, export page PNGs, and return cropped SystemCrops."""
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)

    page_w, page_h = A4
    margin_x = 46.0
    sys_w = page_w - 2 * margin_x
    measures = score["measures"]
    if measures:
        measures[-1]["is_final"] = True

    systems_data = [
        (i, measures[i : i + measures_per_system])
        for i in range(0, len(measures), measures_per_system)
    ]

    c = canvas.Canvas(str(output_pdf), pagesize=A4)
    systems_per_page = 4
    sys_meta_by_page: list[list[dict[str, Any]]] = []

    for page_idx in range(0, len(systems_data), systems_per_page):
        page_systems = systems_data[page_idx : page_idx + systems_per_page]
        page_meta: list[dict[str, Any]] = []

        if page_idx == 0:
            c.setFillColorRGB(0.08, 0.08, 0.08)
            c.setFont("Helvetica-Bold", 18)
            c.drawCentredString(page_w / 2.0, page_h - 48, score["title"])
            c.setFont("Helvetica", 10.5)
            c.setFillColorRGB(0.35, 0.35, 0.35)
            subtitle = f"{score.get('composer', 'Piano Self-Learning')}  |  Key: {score.get('key', 'C Major')}  |  Tempo: {score.get('bpm', 84)} BPM"
            c.drawCentredString(page_w / 2.0, page_h - 66, subtitle)
            y_cursor = page_h - 118.0
        else:
            y_cursor = page_h - 70.0

        for local_i, (m_start, m_slice) in enumerate(page_systems):
            x_ranges = _draw_grand_staff_system(
                c=c,
                x_left=margin_x,
                y_top=y_cursor,
                width=sys_w,
                measures=m_slice,
                m_start_idx=m_start,
                time_sig=score.get("time_signature", "4/4"),
                key_sig=score.get("key", "C Major"),
                is_first_system=(m_start == 0),
            )
            page_meta.append(
                {
                    "system_idx": page_idx + local_i,
                    "y_top_pt": y_cursor + 28.0,
                    "y_bot_pt": y_cursor - 108.0,
                    "x_left_pt": margin_x - 10.0,
                    "x_right_pt": margin_x + sys_w + 10.0,
                    "measure_indices": list(range(m_start, m_start + len(m_slice))),
                    "x_ranges_pt": x_ranges,
                }
            )
            y_cursor -= 165.0

        sys_meta_by_page.append(page_meta)
        c.showPage()

    c.save()

    # Render PDF pages to crisp PNGs & crop systems with exact measure pixel coordinates
    pdf_doc = pdfium.PdfDocument(str(output_pdf))
    png_paths: list[Path] = []
    system_crops: list[SystemCrop] = []

    for p_idx in range(len(pdf_doc)):
        page = pdf_doc[p_idx]
        pil_img = page.render(scale=render_scale).to_pil().convert("RGB")
        png_path = png_dir / f"page-{p_idx + 1:02d}.png"
        pil_img.save(png_path, optimize=True)
        png_paths.append(png_path)

        img_w, img_h = pil_img.size
        sx = img_w / page_w
        sy = img_h / page_h

        for meta in sys_meta_by_page[p_idx]:
            x0 = max(0, int(meta["x_left_pt"] * sx))
            x1 = min(img_w, int(meta["x_right_pt"] * sx))
            y0 = max(0, int((page_h - meta["y_top_pt"]) * sy))
            y1 = min(img_h, int((page_h - meta["y_bot_pt"]) * sy))
            crop = pil_img.crop((x0, y0, x1, y1))

            m_px_ranges = [
                (int(mx0 * sx) - x0, int(mx1 * sx) - x0)
                for mx0, mx1 in meta["x_ranges_pt"]
            ]
            system_crops.append(
                SystemCrop(
                    system_idx=meta["system_idx"],
                    image=crop,
                    measure_indices=meta["measure_indices"],
                    measure_x_ranges=m_px_ranges,
                )
            )

    return png_paths, system_crops


def process_pdf_sheet(
    pdf_path: Path,
    png_dir: Path,
    measures_per_system: int = 4,
    render_scale: float = 2.5,
    system_measure_counts: list[int] | None = None,
    staves_per_system: int = 2,
) -> tuple[list[Path], list[SystemCrop]]:
    """Render an existing PDF sheet to page PNGs and detect grand-staff systems + barlines."""
    png_dir.mkdir(parents=True, exist_ok=True)
    pdf_doc = pdfium.PdfDocument(str(pdf_path))
    png_paths: list[Path] = []
    system_crops: list[SystemCrop] = []
    m_cursor = 0
    sys_idx = 0

    for p_idx in range(len(pdf_doc)):
        pil_img = pdf_doc[p_idx].render(scale=render_scale).to_pil().convert("RGB")
        png_path = png_dir / f"page-{p_idx + 1:02d}.png"
        pil_img.save(png_path, optimize=True)
        png_paths.append(png_path)

        # Detect true horizontal staff lines (rows with >45% dark pixels across page width)
        gray = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2GRAY)
        dark = (gray < 225).astype(np.uint8)
        row_proj = dark.mean(axis=1)
        staff_rows = np.where(row_proj > 0.45)[0]
        if staff_rows.size == 0:
            continue

        # Cluster staff rows into individual staves (gap > 14px), then pair/group into grand-staff systems
        staves: list[tuple[int, int]] = []
        s0 = int(staff_rows[0])
        sp = s0
        for r in staff_rows[1:]:
            if int(r) - sp > 14:
                if sp - s0 >= 12:
                    staves.append((s0, sp))
                s0 = int(r)
            sp = int(r)
        if sp - s0 >= 12:
            staves.append((s0, sp))

        # Pair consecutive staves into grand-staff systems (2 staves per grand staff)
        bands: list[tuple[int, int]] = []
        img_h, img_w = gray.shape
        i = 0
        while i < len(staves):
            if staves_per_system == 1:
                y_top, y_bot = staves[i]
                pad_top = max(56, int((y_bot - y_top) * 1.15))
                pad_bot = max(68, int((y_bot - y_top) * 1.45))
                y0 = max(0, y_top - pad_top)
                y1 = min(img_h, y_bot + pad_bot)
                if bands and y0 < bands[-1][1]:
                    mid = (bands[-1][1] + y0) // 2
                    bands[-1] = (bands[-1][0], mid)
                    y0 = mid
                bands.append((y0, y1))
                i += 1
            elif i + 1 < len(staves):
                y_top = staves[i][0]
                y_bot = staves[i + 1][1]
                pad_top = max(48, int((y_bot - y_top) * 0.32))
                pad_bot = max(48, int((y_bot - y_top) * 0.32))
                y0 = max(0, y_top - pad_top)
                y1 = min(img_h, y_bot + pad_bot)
                if bands and y0 < bands[-1][1]:
                    mid = (bands[-1][1] + y0) // 2
                    bands[-1] = (bands[-1][0], mid)
                    y0 = mid
                bands.append((y0, y1))
                i += 2
            else:
                if not bands:
                    y_top, y_bot = staves[i]
                    bands.append((max(0, y_top - 45), min(img_h, y_bot + 45)))
                i += 1

        for y0, y1 in bands:
            crop = pil_img.crop((0, y0, img_w, y1))
            m_cnt = (
                system_measure_counts[sys_idx]
                if system_measure_counts and sys_idx < len(system_measure_counts)
                else measures_per_system
            )
            # Detect left/right staff bounds horizontally
            band_dark = dark[y0:y1, :]
            col_proj = band_dark.mean(axis=0)
            active_cols = np.where(col_proj > 0.08)[0]
            if active_cols.size > 10:
                staff_x0 = int(active_cols[0])
                staff_x1 = int(active_cols[-1])
                usable_x0 = staff_x0 + int((staff_x1 - staff_x0) * 0.06)
                usable_x1 = staff_x1 - int((staff_x1 - staff_x0) * 0.01)
            else:
                usable_x0 = int(img_w * 0.08)
                usable_x1 = int(img_w * 0.94)
            step = (usable_x1 - usable_x0) / max(1, m_cnt)
            ranges = [
                (int(usable_x0 + j * step), int(usable_x0 + (j + 1) * step))
                for j in range(m_cnt)
            ]
            system_crops.append(
                SystemCrop(
                    system_idx=sys_idx,
                    image=crop,
                    measure_indices=list(range(m_cursor, m_cursor + m_cnt)),
                    measure_x_ranges=ranges,
                )
            )
            m_cursor += m_cnt
            sys_idx += 1

    return png_paths, system_crops
