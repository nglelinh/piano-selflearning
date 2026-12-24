"""Sheet music engraving (JSON -> PDF/PNG), bass-clef note hints, and PDF system/barline extraction."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from audio_synth import note_to_midi

BASS_HINT_RGB = (55, 48, 163)  # #3730a3 — crisp indigo matching LH keyboard highlight
BASS_HINT_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
)


@dataclass
class SystemCrop:
    """One cropped grand-staff or 1-staff system ready for split-screen video rendering."""

    system_idx: int
    image: Image.Image
    measure_indices: list[int]
    measure_x_ranges: list[tuple[int, int]]  # (x_start, x_end) in pixels of `image`
    treble_y: tuple[int, int] | None = None  # (t_top, t_bot) relative to `image`
    bass_y: tuple[int, int] | None = None    # (b_top, b_bot) relative to `image`
    gray_crop: np.ndarray | None = None      # grayscale crop for stem/notehead snapping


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


def _format_bass_hint_label(notes: list[str] | str) -> str:
    """Format left-hand note(s) into a compact C–B label (preserving #/b, deduplicating octaves)."""
    note_list = notes if isinstance(notes, list) else [notes]
    cleaned: list[tuple[int, str]] = []
    for n in note_list:
        s = str(n).strip()
        if not s:
            continue
        try:
            midi = note_to_midi(s)
        except Exception:
            midi = 0
        letter = s[0].upper()
        acc = s[1] if len(s) > 1 and s[1] in ("#", "b") else ""
        cleaned.append((midi, f"{letter}{acc}"))

    if not cleaned:
        return ""

    # Sort low-to-high and deduplicate pitch classes (e.g., A2+A3 -> "A", A2+E3+A3 -> "A·E")
    cleaned.sort(key=lambda t: t[0])
    seen: list[str] = []
    for _, name in cleaned:
        if name not in seen:
            seen.append(name)
    return "·".join(seen)


def _beats_per_measure(time_sig: str) -> float:
    """Return measure length in quarter-note beats (matching JSON score beat conventions)."""
    try:
        num_s, den_s = str(time_sig).strip().split("/")
        num, den = float(num_s), float(den_s)
        # Scores in this repo use quarter-note beats for 4/4, 3/4, 2/4 and eighth-note beats for 6/8, 12/8
        if den == 8.0:
            return num / 2.0
        return num * (4.0 / den)
    except Exception:
        return 4.0


def _load_bold_font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in BASS_HINT_FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, max(9, int(size_px)))
    return ImageFont.load_default()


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
    bass_hints: bool = True,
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
    beats_per_m = _beats_per_measure(time_sig)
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

                # Indigo bass-clef note-name hint below LH note
                if bass_hints and not is_treble and ys:
                    label = _format_bass_hint_label(notes)
                    if label:
                        c.setFillColorRGB(
                            BASS_HINT_RGB[0] / 255.0,
                            BASS_HINT_RGB[1] / 255.0,
                            BASS_HINT_RGB[2] / 255.0,
                        )
                        font_pt = 7.5 if len(label) <= 2 else 6.2
                        c.setFont("Helvetica-Bold", font_pt)
                        lowest_y = min(bass_bottom - 14.0, min(ys) - (23.0 if dur < 3.8 else 12.0))
                        if fingering is not None:
                            lowest_y = min(lowest_y, min(ys) - 33.0)
                        if measure.get("pedal_mark"):
                            lowest_y = min(lowest_y, bass_bottom - 23.0)
                        c.drawCentredString(nx, lowest_y, label)

    return x_ranges


def engrave_json_sheet(
    score: dict[str, Any],
    output_pdf: Path,
    png_dir: Path,
    measures_per_system: int = 4,
    render_scale: float = 2.6,
    bass_hints: bool = True,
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
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont

            title_font, sub_font = "Helvetica-Bold", "Helvetica"
            dv_bold = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
            dv_reg = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
            if dv_bold.exists() and dv_reg.exists():
                if "DejaVuSans-Bold" not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(dv_bold)))
                if "DejaVuSans" not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont("DejaVuSans", str(dv_reg)))
                title_font, sub_font = "DejaVuSans-Bold", "DejaVuSans"

            max_text_w = page_w - 2 * margin_x
            title_text = score["title"]
            t_size = 16.0
            while t_size > 10.5 and pdfmetrics.stringWidth(title_text, title_font, t_size) > max_text_w:
                t_size -= 0.5
            c.setFillColorRGB(0.08, 0.08, 0.08)
            c.setFont(title_font, t_size)
            c.drawCentredString(page_w / 2.0, page_h - 48, title_text)

            subtitle = f"{score.get('composer', 'Piano Self-Learning')}  |  Key: {score.get('key', 'C Major')}  |  Tempo: {score.get('bpm', 84)} BPM"
            s_size = 9.5
            while s_size > 7.0 and pdfmetrics.stringWidth(subtitle, sub_font, s_size) > max_text_w:
                s_size -= 0.5
            c.setFont(sub_font, s_size)
            c.setFillColorRGB(0.35, 0.35, 0.35)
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
                bass_hints=bass_hints,
            )
            page_meta.append(
                {
                    "system_idx": page_idx + local_i,
                    "y_top_pt": y_cursor + 28.0,
                    "y_bot_pt": y_cursor - (122.0 if bass_hints else 108.0),
                    "t_top_pt": y_cursor,
                    "t_bot_pt": y_cursor - 24.0,
                    "b_top_pt": y_cursor - 58.0,
                    "b_bot_pt": y_cursor - 82.0,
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
            t_y0 = int(round((page_h - meta["t_top_pt"]) * sy)) - y0
            t_y1 = int(round((page_h - meta["t_bot_pt"]) * sy)) - y0
            b_y0 = int(round((page_h - meta["b_top_pt"]) * sy)) - y0
            b_y1 = int(round((page_h - meta["b_bot_pt"]) * sy)) - y0
            system_crops.append(
                SystemCrop(
                    system_idx=meta["system_idx"],
                    image=crop,
                    measure_indices=meta["measure_indices"],
                    measure_x_ranges=m_px_ranges,
                    treble_y=(t_y0, t_y1),
                    bass_y=(b_y0, b_y1),
                    gray_crop=cv2.cvtColor(np.array(crop), cv2.COLOR_RGB2GRAY),
                )
            )

    return png_paths, system_crops


def _detect_staves_pass(
    gray: np.ndarray,
    thresh: int = 215,
    gap: int = 14,
    p_frac: float = 0.45,
) -> list[tuple[int, int]]:
    """Single-pass horizontal morphology staff detector with thick-line peak fallback."""
    _, img_w = gray.shape
    dark = (gray < thresh).astype(np.uint8)
    kw = max(40, int(img_w * 0.08))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1))
    horiz = cv2.morphologyEx(dark, cv2.MORPH_OPEN, kernel)
    row_proj = horiz.mean(axis=1)

    staff_rows = np.where(row_proj > 0.12)[0]
    if staff_rows.size == 0:
        return []

    staves: list[tuple[int, int]] = []

    def _count_peaks(sub: np.ndarray, frac: float) -> tuple[int, np.ndarray]:
        p_thresh = max(0.12, float(sub.max()) * frac)
        active = sub > p_thresh
        peaks = int(np.sum(active[1:] & ~active[:-1])) + (1 if active[0] else 0)
        return peaks, np.where(active)[0]

    def _maybe_add(s0: int, sp: int) -> None:
        if not (12 <= (sp - s0) <= 120):
            return
        sub = row_proj[s0 : sp + 1]
        peaks, active_idx = _count_peaks(sub, p_frac)
        if peaks < 4:
            # Handle thick/scanned staff lines whose valleys stay slightly above p_frac
            for alt_frac in (0.62, 0.75, 0.85):
                alt_peaks, alt_idx = _count_peaks(sub, alt_frac)
                if alt_peaks >= 4:
                    peaks = alt_peaks
                    active_idx = np.where(sub > 0.12)[0]
                    break
        if peaks < 4 and 24 <= (sp - s0) <= 60 and float(sub.mean()) >= 0.16 and float(sub.max()) >= 0.28:
            # Dense scanned 5-line staff where anti-aliasing merges valleys between lines
            peaks = 5
            active_idx = np.where(sub > 0.12)[0]
        if peaks >= 4 and active_idx.size:
            staves.append((s0 + int(active_idx[0]), s0 + int(active_idx[-1])))

    s0 = int(staff_rows[0])
    sp = s0
    for r in staff_rows[1:]:
        if int(r) - sp > gap:
            _maybe_add(s0, sp)
            s0 = int(r)
        sp = int(r)
    _maybe_add(s0, sp)

    # Filter outlier bands (e.g. thick pedal brackets or lyric boxes) by median staff height
    if len(staves) >= 3:
        heights = [b - a for a, b in staves]
        med_h = float(np.median(heights))
        filtered = [s for s in staves if 0.72 * med_h <= (s[1] - s[0]) <= 1.35 * med_h]
        if len(filtered) >= 2:
            staves = filtered

    return staves


def _detect_staves_on_page(gray: np.ndarray) -> list[tuple[int, int]]:
    """Detect 5-line music staves on a page using adaptive morphology + peak & height validation."""
    primary = _detect_staves_pass(gray, thresh=215, gap=14, p_frac=0.45)
    if len(primary) % 2 == 1:
        relaxed = _detect_staves_pass(gray, thresh=230, gap=14, p_frac=0.40)
        if len(relaxed) >= len(primary) and len(relaxed) % 2 == 0:
            return relaxed
    return primary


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


def _detect_bass_stems_in_bar(
    gray: np.ndarray,
    x0: int,
    x1: int,
    b_top: int,
    b_bot: int,
) -> list[tuple[float, float]]:
    """Detect vertical note stems inside one bass-staff measure.

    Returns list of (notehead_center_x, stem_y_mean_rel) sorted left-to-right.
    """
    img_h, img_w = gray.shape
    staff_h = max(20, b_bot - b_top)
    sx0 = max(0, x0 + 4)
    sx1 = min(img_w - 1, x1 - 4)
    if sx1 - sx0 < 10:
        return []

    ry0 = max(0, b_top - int(staff_h * 0.45))
    ry1 = min(img_h - 1, b_bot + int(staff_h * 0.55))
    roi = (gray[ry0 : ry1 + 1, sx0 : sx1 + 1] < 195).astype(np.uint8)

    stem_h = max(14, int(staff_h * 0.55))
    v_ker = cv2.getStructuringElement(cv2.MORPH_RECT, (1, stem_h))
    vert = cv2.morphologyEx(roi, cv2.MORPH_OPEN, v_ker)
    cols = np.where(vert.max(axis=0) > 0)[0]
    if cols.size == 0:
        return []

    b_mid_rel = ((b_top + b_bot) * 0.5) - ry0
    head_shift = max(3.5, staff_h * 0.095)

    clusters: list[tuple[int, int]] = []
    c0 = cp = int(cols[0])
    for c in cols[1:]:
        if int(c) - cp > 5:
            clusters.append((c0, cp))
            c0 = int(c)
        cp = int(c)
    clusters.append((c0, cp))

    stems: list[tuple[float, float]] = []
    for cl, cr in clusters:
        if cr - cl > 7:
            # Skip thick vertical brackets or rehearsal boxes
            continue
        sub = vert[:, cl : cr + 1]
        ys = np.where(sub > 0)[0]
        if ys.size == 0:
            continue
        # Reject full-height barlines that span way past both sides of the bass staff
        if int(ys.max() - ys.min()) > int(staff_h * 1.45):
            continue
        y_mean = float(ys.mean())
        stem_x = sx0 + (cl + cr) * 0.5
        # Up-stem sits on right side of notehead; down-stem sits on left side of notehead
        nh_x = stem_x - head_shift if y_mean < b_mid_rel else stem_x + head_shift
        stems.append((nh_x, y_mean))

    return stems


def annotate_bass_clef_hints_on_page(
    pil_img: Image.Image,
    gray: np.ndarray,
    systems: list[tuple[tuple[int, int], tuple[int, int]]],
    system_measure_ranges: list[list[tuple[int, int]]],
    system_measure_indices: list[list[int]],
    score: dict[str, Any],
) -> tuple[Image.Image, int]:
    """Draw crisp indigo (#3730a3) C–B bass-clef note hints beneath every LH note on one page.

    Returns (annotated_image, label_count).
    """
    annotated = pil_img.copy()
    draw = ImageDraw.Draw(annotated)
    img_h, img_w = gray.shape
    measures = score.get("measures", [])
    beats_per_bar = _beats_per_measure(score.get("time_signature", "4/4"))
    label_count = 0

    for s_i, ((t_top, _t_bot), (b_top, b_bot)) in enumerate(systems):
        if s_i >= len(system_measure_ranges) or s_i >= len(system_measure_indices):
            break

        staff_h = max(24, b_bot - b_top)
        next_t_top = systems[s_i + 1][0][0] if s_i + 1 < len(systems) else img_h - 14
        # Base font size proportional to staff height (e.g. 16px for 56-64px staff, 12px for 38px staff)
        base_sz = max(11, min(16, int(round(staff_h * 0.275))))

        m_ranges = system_measure_ranges[s_i]
        m_indices = system_measure_indices[s_i]

        # Collect all planned labels across the system so cross-barline collisions are also avoided
        planned: list[dict[str, Any]] = []

        for bar_i, m_idx in enumerate(m_indices):
            if m_idx >= len(measures) or bar_i >= len(m_ranges):
                continue
            measure = measures[m_idx]
            lh_events = [ev for ev in measure.get("lh", []) if _format_bass_hint_label(ev.get("notes", []))]
            if not lh_events:
                continue

            # Group simultaneous LH events that share the same beat
            by_beat: dict[float, list[str]] = {}
            for ev in lh_events:
                b_key = round(float(ev.get("beat", 0.0)), 3)
                raw_notes = ev.get("notes", [])
                n_list = raw_notes if isinstance(raw_notes, list) else [raw_notes]
                by_beat.setdefault(b_key, []).extend(n_list)
            grouped = sorted(by_beat.items(), key=lambda kv: kv[0])

            mx0, mx1 = m_ranges[bar_i]
            bar_w = max(20, mx1 - mx0)
            stems = _detect_bass_stems_in_bar(gray, mx0, mx1, b_top, b_bot)

            # Inner usable x-span for beat-proportional placement
            pad_l = min(18.0, bar_w * 0.10)
            pad_r = min(14.0, bar_w * 0.08)
            inner_w = max(10.0, bar_w - pad_l - pad_r)

            use_exact_stems = len(stems) == len(grouped)
            if use_exact_stems:
                # Verify stems are plausibly aligned with beat proportions
                for (beat_val, _), (sx, _) in zip(grouped, stems):
                    expected_x = mx0 + pad_l + (beat_val / max(1.0, beats_per_bar)) * inner_w
                    if abs(sx - expected_x) > max(38.0, bar_w * 0.34):
                        use_exact_stems = False
                        break

            # Choose per-measure font size (shrink slightly if measure is dense)
            n_ev = len(grouped)
            avg_slot = bar_w / max(1, n_ev)
            if avg_slot < 24:
                m_sz = max(9, base_sz - 4)
            elif avg_slot < 34:
                m_sz = max(10, base_sz - 2)
            else:
                m_sz = base_sz

            for ev_i, (beat_val, n_list) in enumerate(grouped):
                label = _format_bass_hint_label(n_list)
                if not label:
                    continue
                if use_exact_stems:
                    target_x = stems[ev_i][0]
                else:
                    prop_x = mx0 + pad_l + (beat_val / max(1.0, beats_per_bar)) * inner_w
                    # Gently snap to an unambiguous nearby stem within ±16px
                    near = [sx for sx, _ in stems if abs(sx - prop_x) <= 16.0]
                    target_x = near[0] if len(near) == 1 else prop_x

                sz = m_sz
                if len(label) >= 4:
                    sz = max(9, m_sz - 3)
                elif len(label) >= 2:
                    sz = max(10, m_sz - 1)
                font = _load_bold_font(sz)
                bbox = draw.textbbox((0, 0), label, font=font)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]

                # Clamp inside measure bounds softly
                cx = max(mx0 + tw * 0.5 + 1.0, min(mx1 - tw * 0.5 - 1.0, target_x))
                planned.append(
                    {
                        "label": label,
                        "cx": cx,
                        "tw": tw,
                        "th": th,
                        "font": font,
                        "bar_i": bar_i,
                    }
                )

        if not planned:
            continue

        # Resolve horizontal overlaps left-to-right across the entire system
        planned.sort(key=lambda p: p["cx"])
        min_gap = 3.5
        for i in range(1, len(planned)):
            prev = planned[i - 1]
            curr = planned[i]
            min_cx = prev["cx"] + (prev["tw"] + curr["tw"]) * 0.5 + min_gap
            if curr["cx"] < min_cx:
                curr["cx"] = min(img_w - curr["tw"] * 0.5 - 4.0, min_cx)

        # Compute clean vertical position below ink (stems, beams, low ledger lines, pedal marks)
        # Stop scanning once a clear vertical whitespace gap is reached so we never jump onto
        # the next system's chord symbols, fingering, or page footers.
        max_y_allowed = min(img_h - 18, next_t_top - max(26, int(staff_h * 0.65)))
        default_y = b_bot + max(8, int(staff_h * 0.22))
        gap_stop = max(14, int(staff_h * 0.34))

        bar_ys: dict[int, int] = {}
        for item in planned:
            bi = item["bar_i"]
            th = item["th"]
            lx0 = max(0, int(item["cx"] - item["tw"] * 0.5 - 4))
            lx1 = min(img_w - 1, int(item["cx"] + item["tw"] * 0.5 + 4))
            scan_y0 = min(img_h - 1, b_bot + 3)
            scan_y1 = min(img_h - 1, max(scan_y0 + 1, min(b_bot + int(staff_h * 1.25), max_y_allowed)))
            strip = gray[scan_y0 : scan_y1 + 1, lx0 : lx1 + 1]
            row_has_ink = (strip < 200).sum(axis=1) >= 2

            lowest_local_ink = -1
            empty_run = 0
            for r_i, has_ink in enumerate(row_has_ink):
                if has_ink:
                    lowest_local_ink = r_i
                    empty_run = 0
                else:
                    empty_run += 1
                    # Once we have enough clean white space to fit the label without overlap, stop!
                    if empty_run >= max(gap_stop, th + 6):
                        break

            if lowest_local_ink >= 0:
                cand_y = scan_y0 + lowest_local_ink + 5
            else:
                cand_y = default_y
            bar_ys[bi] = max(bar_ys.get(bi, default_y), cand_y)

        # Draw each label with a crisp 1px white halo + indigo fill
        for item in planned:
            th = item["th"]
            ly = min(bar_ys[item["bar_i"]], max_y_allowed - th)
            ly = max(b_bot + 6, ly)
            lx = int(round(item["cx"] - item["tw"] * 0.5))
            font = item["font"]
            text = item["label"]

            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                draw.text((lx + dx, ly + dy), text, fill=(255, 255, 255), font=font)
            draw.text((lx, ly), text, fill=BASS_HINT_RGB, font=font)
            label_count += 1

    return annotated, label_count


def rebuild_pdf_from_pngs(png_paths: list[Path], out_pdf: Path) -> None:
    """Rebuild a crisp multi-page printable PDF directly from annotated PNG pages."""
    if not png_paths:
        return
    imgs = [Image.open(p).convert("RGB") for p in png_paths]
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    imgs[0].save(
        str(out_pdf),
        "PDF",
        resolution=150.0,
        save_all=True,
        append_images=imgs[1:],
    )


def process_pdf_sheet(
    pdf_path: Path,
    png_dir: Path,
    measures_per_system: int = 4,
    render_scale: float = 2.5,
    system_measure_counts: list[int] | None = None,
    staves_per_system: int = 2,
    system_measure_x_ranges: list[list[list[float] | tuple[float, float]]] | None = None,
    score: dict[str, Any] | None = None,
    bass_hints: bool = True,
    rebuild_pdf: bool = False,
) -> tuple[list[Path], list[SystemCrop]]:
    """Render an existing PDF sheet to page PNGs, optionally add bass-clef hints, and crop systems."""
    png_dir.mkdir(parents=True, exist_ok=True)
    pdf_doc = pdfium.PdfDocument(str(pdf_path))
    png_paths: list[Path] = []
    system_crops: list[SystemCrop] = []
    m_cursor = 0
    sys_idx = 0
    apply_bass_hints = bool(bass_hints and staves_per_system == 2 and score is not None)

    for p_idx in range(len(pdf_doc)):
        pil_img = pdf_doc[p_idx].render(scale=render_scale).to_pil().convert("RGB")
        gray = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2GRAY)
        staves = _detect_staves_on_page(gray)

        # Group staves into systems: (y0, y1, staff_y0, staff_y1, treble_band, bass_band)
        bands: list[tuple[int, int, int, int, tuple[int, int], tuple[int, int] | None]] = []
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
                    prev = bands[-1]
                    gap = y_top - prev[3]
                    split_y = prev[3] + int(gap * 0.38) if gap > 0 else (prev[1] + y0) // 2
                    bands[-1] = (prev[0], split_y, prev[2], prev[3], prev[4], prev[5])
                    y0 = split_y
                bands.append((y0, y1, y_top, y_bot, staves[i], None))
                i += 1
            elif i + 1 < len(staves):
                t_band = staves[i]
                b_band = staves[i + 1]
                y_top = t_band[0]
                y_bot = b_band[1]
                pad_top = max(48, int((y_bot - y_top) * 0.32))
                # Extra bottom padding when bass-clef hints are enabled so split-screen videos never clip them
                pad_bot = (
                    max(78, int((y_bot - y_top) * 0.48))
                    if apply_bass_hints
                    else max(48, int((y_bot - y_top) * 0.32))
                )
                y0 = max(0, y_top - pad_top)
                y1 = min(img_h, y_bot + pad_bot)
                if bands and y0 < bands[-1][1]:
                    prev = bands[-1]
                    # Give slightly more room below the previous system when bass hints are drawn
                    gap = y_top - prev[3]
                    if apply_bass_hints and gap > 24:
                        split_y = min(y_top - 16, prev[3] + int(gap * 0.64))
                    else:
                        split_y = (prev[1] + y0) // 2
                    bands[-1] = (prev[0], split_y, prev[2], prev[3], prev[4], prev[5])
                    y0 = split_y
                bands.append((y0, y1, y_top, y_bot, t_band, b_band))
                i += 2
            else:
                if not bands:
                    y_top, y_bot = staves[i]
                    bands.append((max(0, y_top - 45), min(img_h, y_bot + 45), y_top, y_bot, staves[i], None))
                i += 1

        # Precompute measure ranges & indices for all systems on this page
        page_sys_ranges: list[list[tuple[int, int]]] = []
        page_sys_m_indices: list[list[int]] = []
        page_grand_systems: list[tuple[tuple[int, int], tuple[int, int]]] = []

        for y0, y1, sy0, sy1, t_band, b_band in bands:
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

            m_indices = list(range(m_cursor, m_cursor + m_cnt))
            page_sys_ranges.append(ranges)
            page_sys_m_indices.append(m_indices)
            if b_band is not None:
                page_grand_systems.append((t_band, b_band))
            m_cursor += m_cnt
            sys_idx += 1

        # Annotate bass-clef note hints directly onto page PNG before saving & cropping for video
        if apply_bass_hints and page_grand_systems and len(page_grand_systems) == len(bands):
            pil_img, _ = annotate_bass_clef_hints_on_page(
                pil_img=pil_img,
                gray=gray,
                systems=page_grand_systems,
                system_measure_ranges=page_sys_ranges,
                system_measure_indices=page_sys_m_indices,
                score=score,  # type: ignore[arg-type]
            )

        png_path = png_dir / f"page-{p_idx + 1:02d}.png"
        pil_img.save(png_path, optimize=True)
        png_paths.append(png_path)

        base_sys_idx = sys_idx - len(bands)
        for local_i, (y0, y1, _sy0, _sy1, tb, bb) in enumerate(bands):
            crop = pil_img.crop((0, y0, img_w, y1))
            system_crops.append(
                SystemCrop(
                    system_idx=base_sys_idx + local_i,
                    image=crop,
                    measure_indices=page_sys_m_indices[local_i],
                    measure_x_ranges=page_sys_ranges[local_i],
                    treble_y=(tb[0] - y0, tb[1] - y0) if tb is not None else None,
                    bass_y=(bb[0] - y0, bb[1] - y0) if bb is not None else None,
                    gray_crop=gray[y0:y1, :],
                )
            )

    if apply_bass_hints and rebuild_pdf and png_paths:
        rebuild_pdf_from_pngs(png_paths, pdf_path)

    return png_paths, system_crops
