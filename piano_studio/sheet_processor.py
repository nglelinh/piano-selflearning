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

                    # Tie arcs
                    tie_dir = -1.0 if is_treble else 1.0
                    if item.get("tie_start") or item.get("tie"):
                        tx0 = nx + 4.5
                        tx1 = mx1 + 1.5
                        ty0 = ny + tie_dir * 3.2
                        tym = ny + tie_dir * 8.5
                        c.setStrokeColorRGB(0.08, 0.08, 0.08)
                        c.setLineWidth(0.9)
                        c.bezier(tx0, ty0, tx0 + (tx1 - tx0) * 0.3, tym, tx0 + (tx1 - tx0) * 0.7, tym, tx1, ty0)
                    if item.get("tie_end"):
                        tx0 = mx0 - 1.5
                        tx1 = nx - 4.5
                        ty0 = ny + tie_dir * 3.2
                        tym = ny + tie_dir * 8.5
                        c.setStrokeColorRGB(0.08, 0.08, 0.08)
                        c.setLineWidth(0.9)
                        c.bezier(tx0, ty0, tx0 + (tx1 - tx0) * 0.3, tym, tx0 + (tx1 - tx0) * 0.7, tym, tx1, ty0)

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


def _detect_staves_on_page(gray: np.ndarray) -> list[tuple[int, int]]:
    """Detect 5-line music staves on a page using horizontal morphology + peak validation.

    Reliably detects short final systems (e.g. ~15-20% page width) while rejecting
    title text, lyrics, chord symbols, and footer logos.
    """
    _, img_w = gray.shape
    dark = (gray < 215).astype(np.uint8)
    kw = max(40, int(img_w * 0.08))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1))
    horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, kernel)
    row_proj = horiz.mean(axis=1)

    staff_rows = np.where(row_proj > 0.12)[0]
    if staff_rows.size == 0:
        return []

    staves: list[tuple[int, int]] = []

    def _maybe_add(s0: int, sp: int) -> None:
        if not (12 <= (sp - s0) <= 120):
            return
        sub = row_proj[s0 : sp + 1]
        p_thresh = max(0.12, float(sub.max()) * 0.45)
        active = sub > p_thresh
        peaks = int(np.sum(active[1:] & ~active[:-1])) + (1 if active[0] else 0)
        active_idx = np.where(active)[0]
        if peaks >= 4 and active_idx.size:
            staves.append((s0 + int(active_idx[0]), s0 + int(active_idx[-1])))

    s0 = int(staff_rows[0])
    sp = s0
    for r in staff_rows[1:]:
        if int(r) - sp > 14:
            _maybe_add(s0, sp)
            s0 = int(r)
        sp = int(r)
    _maybe_add(s0, sp)
    return staves


def _detect_system_measure_x_ranges(
    gray_crop: np.ndarray,
    staff_y0: int,
    staff_y1: int,
    m_cnt: int,
    img_w: int,
) -> list[tuple[int, int]]:
    """Detect engraved barlines inside the staff vertical band, excluding chord/rehearsal boxes and clefs."""
    sy0 = max(0, staff_y0)
    sy1 = min(gray_crop.shape[0] - 1, staff_y1)
    staff_h = max(10, sy1 - sy0)
    band = (gray_crop[sy0 : sy1 + 1, :] < 210).astype(np.uint8)

    col_any = band.mean(axis=0)
    active_cols = np.where(col_any > 0.12)[0]
    if active_cols.size > 10:
        staff_x0 = int(active_cols[0])
        staff_x1 = int(active_cols[-1])
        staff_w = staff_x1 - staff_x0
        clef_skip = min(int(staff_w * 0.25), max(45, int(staff_w * 0.06)))
        usable_x0 = staff_x0 + clef_skip
        usable_x1 = staff_x1 - max(2, int(staff_w * 0.008))
    else:
        usable_x0 = int(img_w * 0.08)
        usable_x1 = int(img_w * 0.94)

    if m_cnt <= 1:
        return [(usable_x0, usable_x1)]

    # Vertical morphological opening strictly inside the staff band to isolate full-height barlines
    vh = max(12, int(staff_h * 0.82))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, vh))
    vert = cv2.morphologyEx(band, cv2.MORPH_OPEN, v_kernel)
    v_cols = np.where(vert.max(axis=0) > 0)[0]

    bar_xs: list[int] = []
    if v_cols.size:
        c0 = int(v_cols[0])
        cp = c0
        for c in v_cols[1:]:
            if int(c) - cp > 8:
                bar_xs.append((c0 + cp) // 2)
                c0 = int(c)
            cp = int(c)
        bar_xs.append((c0 + cp) // 2)

    min_mw = (usable_x1 - usable_x0) / (m_cnt * 2.2)
    internal = [x for x in bar_xs if usable_x0 + min_mw <= x <= usable_x1 - min_mw]

    if len(internal) == m_cnt - 1:
        pts = [usable_x0] + internal + [usable_x1]
        return [(pts[j], pts[j + 1]) for j in range(m_cnt)]

    if len(internal) > m_cnt - 1:
        chosen: list[int] = []
        for k in range(1, m_cnt):
            target = usable_x0 + k * (usable_x1 - usable_x0) / m_cnt
            best = min(internal, key=lambda x: abs(x - target))
            if not chosen or best > chosen[-1] + min_mw * 0.5:
                chosen.append(best)
        if len(chosen) == m_cnt - 1:
            pts = [usable_x0] + chosen + [usable_x1]
            return [(pts[j], pts[j + 1]) for j in range(m_cnt)]

    step = (usable_x1 - usable_x0) / max(1, m_cnt)
    return [
        (int(usable_x0 + j * step), int(usable_x0 + (j + 1) * step))
        for j in range(m_cnt)
    ]


def process_pdf_sheet(
    pdf_path: Path,
    png_dir: Path,
    measures_per_system: int = 4,
    render_scale: float = 2.5,
    system_measure_counts: list[int] | None = None,
    staves_per_system: int = 2,
    system_measure_x_ranges: list[list[list[float] | tuple[float, float]]] | None = None,
) -> tuple[list[Path], list[SystemCrop]]:
    """Render an existing PDF sheet to page PNGs and detect grand-staff or 1-staff systems + barlines."""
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

        gray = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2GRAY)
        staves = _detect_staves_on_page(gray)
        if not staves:
            continue

        # Group staves into systems: (y0, y1, staff_y0, staff_y1)
        bands: list[tuple[int, int, int, int]] = []
        img_h, img_w = gray.shape
        i = 0
        while i < len(staves):
            if staves_per_system == 1:
                y_top, y_bot = staves[i]
                staff_h = max(20, y_bot - y_top)
                pad_top = max(72, int(staff_h * 1.55))
                pad_bot = max(52, int(staff_h * 1.15))
                y0 = max(0, y_top - pad_top)
                y1 = min(img_h, y_bot + pad_bot)
                if bands and y0 < bands[-1][1]:
                    prev_y0, prev_y1, prev_sy0, prev_sy1 = bands[-1]
                    gap = y_top - prev_sy1
                    if gap > 0:
                        # Give 62% of inter-staff gap to the next system's pad_top so chord symbols
                        # (Dm7, FΔ, G9, etc.) stay cleanly above the staff without bleeding upward.
                        split_y = prev_sy1 + int(gap * 0.38)
                    else:
                        split_y = (prev_y1 + y0) // 2
                    bands[-1] = (prev_y0, split_y, prev_sy0, prev_sy1)
                    y0 = split_y
                bands.append((y0, y1, y_top, y_bot))
                i += 1
            elif i + 1 < len(staves):
                y_top = staves[i][0]
                y_bot = staves[i + 1][1]
                pad_top = max(48, int((y_bot - y_top) * 0.32))
                pad_bot = max(48, int((y_bot - y_top) * 0.32))
                y0 = max(0, y_top - pad_top)
                y1 = min(img_h, y_bot + pad_bot)
                if bands and y0 < bands[-1][1]:
                    prev_y0, prev_y1, prev_sy0, prev_sy1 = bands[-1]
                    mid = (prev_y1 + y0) // 2
                    bands[-1] = (prev_y0, mid, prev_sy0, prev_sy1)
                    y0 = mid
                bands.append((y0, y1, y_top, y_bot))
                i += 2
            else:
                if not bands:
                    y_top, y_bot = staves[i]
                    bands.append((max(0, y_top - 45), min(img_h, y_bot + 45), y_top, y_bot))
                i += 1

        for y0, y1, sy0, sy1 in bands:
            crop = pil_img.crop((0, y0, img_w, y1))
            if system_measure_counts and sys_idx < len(system_measure_counts):
                m_cnt = system_measure_counts[sys_idx]
            elif system_measure_x_ranges and sys_idx < len(system_measure_x_ranges):
                m_cnt = len(system_measure_x_ranges[sys_idx])
            else:
                m_cnt = measures_per_system

            custom_ranges = (
                system_measure_x_ranges[sys_idx]
                if system_measure_x_ranges and sys_idx < len(system_measure_x_ranges)
                else None
            )
            if custom_ranges and len(custom_ranges) == m_cnt:
                ranges: list[tuple[int, int]] = []
                for rx0, rx1 in custom_ranges:
                    if 0.0 <= float(rx0) <= 1.0 and 0.0 <= float(rx1) <= 1.0:
                        ranges.append((int(round(float(rx0) * img_w)), int(round(float(rx1) * img_w))))
                    else:
                        ranges.append((int(round(float(rx0))), int(round(float(rx1)))))
            else:
                ranges = _detect_system_measure_x_ranges(
                    gray_crop=gray[y0:y1, :],
                    staff_y0=sy0 - y0,
                    staff_y1=sy1 - y0,
                    m_cnt=m_cnt,
                    img_w=img_w,
                )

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
