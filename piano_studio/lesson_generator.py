"""Standard 4-section Jekyll Markdown lesson generator for Piano Self-Learning."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def generate_lesson_markdown(
    score: dict[str, Any],
    chapter: str,
    order: int,
    slug: str,
    video_slow_rel: str | None,
    video_full_rel: str | None,
    sheet_png_rels: list[str],
    sheet_pdf_rel: str | None,
    repo_root: Path,
    bass_hints: bool = True,
    video_backing_slow_rel: str | None = None,
    video_backing_full_rel: str | None = None,
) -> Path:
    """Write a standardized 4-section Vietnamese Jekyll lesson post."""
    ch_num = f"{int(chapter):02d}"
    lesson_code = f"{ch_num}-{order:02d}"
    post_dir = repo_root / "contents" / "vi" / f"chapter{ch_num}" / "_posts"
    post_dir.mkdir(parents=True, exist_ok=True)
    safe_name = slug.replace("-", "_")
    out_path = post_dir / f"26-12-05-{ch_num}_{order:02d}_{safe_name}.md"

    bpm_full = int(round(float(score.get("bpm", 84))))
    bpm_slow = int(round(bpm_full * float(score.get("slow_ratio", 0.75))))
    key_sig = score.get("key", "C Major")
    time_sig = score.get("time_signature", "4/4")
    level = score.get("level", "Cơ bản")
    techniques = score.get("techniques", "Đọc khuôn nhạc, giữ đều nhịp, phối hợp hai tay")
    summary = score.get("summary", f"Tác phẩm thực hành **{score['title']}** giọng **{key_sig}**.")
    uid = slug.replace("-", "_")
    has_bass_hints = bool(bass_hints and int(score.get("staves_per_system", 2)) == 2)

    lines: list[str] = [
        "---",
        "layout: post",
        f'title: "{lesson_code} {score["title"]}"',
        f"chapter: '{ch_num}'",
        f"order: {order}",
        "lang: vi",
        "categories:",
        f"- chapter{ch_num}",
        "lesson_type: required",
        "---",
        "",
        summary,
        "",
        "## 1. Thông số kỹ thuật nhanh",
        "",
        '<div class="piano-specs-grid">',
        f'  <div class="piano-spec-item"><strong>Giọng (Key)</strong><span>{key_sig}</span></div>',
        f'  <div class="piano-spec-item"><strong>Nhịp (Time Signature)</strong><span>{time_sig}</span></div>',
        f'  <div class="piano-spec-item"><strong>Tốc độ tập chậm / chuẩn</strong><span>♩ = {bpm_slow} BPM (75%) · ♩ = {bpm_full} BPM (100%)</span></div>',
        f'  <div class="piano-spec-item"><strong>Trình độ</strong><span>{level}</span></div>',
        f'  <div class="piano-spec-item piano-spec-wide"><strong>Kỹ thuật trọng tâm</strong><span>{techniques}</span></div>',
        "</div>",
        "",
        "## 2. Video hướng dẫn Split-Screen (16:9 Full HD)",
        "",
        "Nửa trên hiển thị bản nhạc gốc với **nốt nhạc phát sáng đồng bộ 2 tay**, **viên bi nhảy vòng cung theo giai điệu** và dòng xem trước; nửa dưới là bàn phím 61 phím góc nhìn thẳng trên xuống có dán nhãn `C–B` và highlight màu phân biệt **Tay phải (xanh dương)** / **Tay trái (xanh tím)**.",
        "",
    ]

    if video_slow_rel and video_full_rel:
        tab_btns = [
            f'    <button type="button" class="piano-tab-btn active" onclick="switchPianoVideo(\'{uid}\', \'slow\', this)">Bản tập chậm — 75% ({bpm_slow} BPM)</button>',
            f'    <button type="button" class="piano-tab-btn" onclick="switchPianoVideo(\'{uid}\', \'full\', this)">Bản chuẩn — 100% ({bpm_full} BPM)</button>',
        ]
        tab_panes = [
            f'  <div class="piano-video-pane active" id="{uid}-slow">',
            f'    <video controls preload="metadata" playsinline><source src="{{{{ \'/{video_slow_rel}\' | relative_url }}}}" type="video/mp4">Trình duyệt không hỗ trợ phát video MP4.</video>',
            "  </div>",
            f'  <div class="piano-video-pane" id="{uid}-full">',
            f'    <video controls preload="metadata" playsinline><source src="{{{{ \'/{video_full_rel}\' | relative_url }}}}" type="video/mp4">Trình duyệt không hỗ trợ phát video MP4.</video>',
            "  </div>",
        ]
        if video_backing_slow_rel:
            tab_btns.append(
                f'    <button type="button" class="piano-tab-btn" onclick="switchPianoVideo(\'{uid}\', \'backing-slow\', this)">🎻 Nhạc nền đánh theo — 75% ({bpm_slow} BPM)</button>'
            )
            tab_panes.extend([
                f'  <div class="piano-video-pane" id="{uid}-backing-slow">',
                f'    <video controls preload="metadata" playsinline><source src="{{{{ \'/{video_backing_slow_rel}\' | relative_url }}}}" type="video/mp4">Trình duyệt không hỗ trợ phát video MP4.</video>',
                "  </div>",
            ])
        if video_backing_full_rel:
            tab_btns.append(
                f'    <button type="button" class="piano-tab-btn" onclick="switchPianoVideo(\'{uid}\', \'backing-full\', this)">🎻 Nhạc nền đánh theo — 100% ({bpm_full} BPM)</button>'
            )
            tab_panes.extend([
                f'  <div class="piano-video-pane" id="{uid}-backing-full">',
                f'    <video controls preload="metadata" playsinline><source src="{{{{ \'/{video_backing_full_rel}\' | relative_url }}}}" type="video/mp4">Trình duyệt không hỗ trợ phát video MP4.</video>',
                "  </div>",
            ])
        lines.extend(
            [
                f'<div class="piano-video-tabs" data-video-group="{uid}">',
                '  <div class="piano-tab-bar">',
                *tab_btns,
                "  </div>",
                *tab_panes,
                "</div>",
                "",
            ]
        )
    elif video_full_rel:
        lines.extend(
            [
                '<div class="piano-video-single">',
                f'  <video controls preload="metadata" playsinline><source src="{{{{ \'/{video_full_rel}\' | relative_url }}}}" type="video/mp4"></video>',
                "</div>",
                "",
            ]
        )

    lines.extend(
        [
            "## 3. Sheet nhạc đọc trực tiếp & tải PDF",
            "",
        ]
    )

    if has_bass_hints:
        lines.extend(
            [
                "> **Gợi ý đọc khóa Fa:** Tên nốt nhạc tay trái (`C–B`) được in trực tiếp bằng màu **xanh tím** bên dưới từng nốt ở dòng khóa Fa trên cả ảnh sheet và file PDF tải về để bạn tập đọc nhanh và khớp với màu highlight tay trái trên bàn phím.",
                "",
            ]
        )

    if sheet_pdf_rel:
        lines.extend(
            [
                '<div class="piano-sheet-actions">',
                f'  <a class="piano-download-btn" href="{{{{ \'/{sheet_pdf_rel}\' | relative_url }}}}" download>Tải file PDF để in ({score["title"]}.pdf)</a>',
                "</div>",
                "",
            ]
        )

    if sheet_png_rels:
        lines.append('<div class="piano-sheet-viewer">')
        for idx, rel in enumerate(sheet_png_rels, start=1):
            lines.append(
                f'  <figure class="piano-sheet-page"><img src="{{{{ \'/{rel}\' | relative_url }}}}" alt="Sheet nhạc {score["title"]} — Trang {idx}" loading="lazy"><figcaption>Trang {idx} / {len(sheet_png_rels)}</figcaption></figure>'
            )
        lines.append("</div>")
        lines.append("")

    lines.extend(
        [
            "## 4. Ghi chú luyện tập từng đoạn",
            "",
        ]
    )

    pitfall = score.get("pitfall_note")
    if pitfall:
        lines.extend(
            [
                '<div class="piano-practice-callout">',
                f"  <strong>Chỗ dễ vấp cần đánh dấu trước:</strong> {pitfall}",
                "</div>",
                "",
            ]
        )

    for seg in score.get("segments", []):
        lines.append(f"- **{seg['name']} ({seg['measures']}):** {seg['note']}")

    lines.extend(
        [
            "",
            "### Quy trình tập từng tay trước khi ghép",
            "",
            f"1. **Bước 1 — Đọc & tập riêng tay phải (75% · {bpm_slow} BPM):** Chơi đúng số ngón, chú ý ngân đủ trường độ và giữ cổ tay thả lỏng.",
            f"2. **Bước 2 — Tập riêng tay trái ({bpm_slow} BPM):** Đảm bảo chuyển vị trí hợp âm/bass gọn gàng, không bị khựng ở vạch nhịp.",
            f"3. **Bước 3 — Ghép hai tay từng 4 ô nhịp:** Bật **Bản tập chậm (75%)** để kiểm tra điểm rơi phách 1 và phách 3.",
            f"4. **Bước 4 — Hoàn thiện tốc độ chuẩn ({bpm_full} BPM):** Chỉ tăng lên 100% khi đã chơi liền mạch trọn bài 3 lần không vấp.",
            "",
        ]
    )

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
