---
layout: post
title: "03-02 A Town With An Ocean View (E Minor — Linh Nhi)"
chapter: '03'
order: 2
owner: Nguyen Le Linh
lang: vi
categories:
- chapter03
lesson_type: required
---

Bản soạn trọn bài (48 ô nhịp) giọng **E Minor** của **Linh Nhi** từ tác phẩm kinh điển của **Joe Hisaishi** (*Kiki's Delivery Service*) — luyện kiểm soát dấu hóa `F#`, đệm rải gọn staccato tươi sáng và chạy móc kép đoạn Coda.

## 1. Thông số kỹ thuật nhanh

<div class="piano-specs-grid">
  <div class="piano-spec-item"><strong>Giọng (Key)</strong><span>E Minor (1 dấu thăng F#)</span></div>
  <div class="piano-spec-item"><strong>Nhịp (Time Signature)</strong><span>4/4</span></div>
  <div class="piano-spec-item"><strong>Tốc độ tập chậm / chuẩn</strong><span>♩ = 70 BPM (75%) · ♩ = 94 BPM (100%)</span></div>
  <div class="piano-spec-item"><strong>Trình độ</strong><span>Easy – Intermediate (48 ô nhịp · Full)</span></div>
  <div class="piano-spec-item piano-spec-wide"><strong>Kỹ thuật trọng tâm</strong><span>Kiểm soát dấu hóa bất thường (C#, D#, G#, A#), đệm rải 3 nốt gọn nhẹ (staccato), chạy móc kép mượt ở ô 18 và đoạn Coda</span></div>
</div>

## 2. Video hướng dẫn Split-Screen (16:9 Full HD)

Nửa trên hiển thị khuôn nhạc đôi kèm ký hiệu hợp âm, con trỏ xanh chạy theo phách và dòng xem trước; nửa dưới là bàn phím 61 phím góc nhìn thẳng trên xuống có dán nhãn `C–B` và sáng phím phân biệt tay phải/tay trái. Chọn trực tiếp **Bản tập chậm (75%)** hoặc **Bản chuẩn (100%)** bên dưới:

<div class="piano-video-tabs" data-video-group="ocean_view">
  <div class="piano-tab-bar">
    <button type="button" class="piano-tab-btn active" onclick="switchPianoVideo('ocean_view', 'slow', this)">Bản tập chậm — 75% (70 BPM)</button>
    <button type="button" class="piano-tab-btn" onclick="switchPianoVideo('ocean_view', 'full', this)">Bản chuẩn — 100% (94 BPM)</button>
  </div>
  <div class="piano-video-pane active" id="ocean_view-slow">
    <video controls preload="metadata" playsinline>
      <source src="{{ '/assets/videos/a-town-with-an-ocean-view-75.mp4' | relative_url }}" type="video/mp4">
      Trình duyệt không hỗ trợ phát video MP4.
    </video>
  </div>
  <div class="piano-video-pane" id="ocean_view-full">
    <video controls preload="metadata" playsinline>
      <source src="{{ '/assets/videos/a-town-with-an-ocean-view-100.mp4' | relative_url }}" type="video/mp4">
      Trình duyệt không hỗ trợ phát video MP4.
    </video>
  </div>
</div>

Link dự phòng trên Google Drive (100% — 94 BPM): [A_Town_With_An_Ocean_View_Piano_LinhNhi.mp4](https://drive.google.com/file/d/1vxaGc-ww7KHBQyq9p_a_Vk3BIIS9CSzM/view)

## 3. Sheet nhạc đọc trực tiếp & tải PDF

Tác phẩm dựa theo bản soạn **Linh Nhi Piano (Easy — 3 trang)** giọng Mi thứ (`Em`). Bạn có thể xem sheet gốc tại [Linh Nhi Piano – A Town With An Ocean View](https://linhnhipiano.com/piano-sheet/a-town-with-an-ocean-view/), hoặc đưa file PDF vào `piano_studio/pipeline.py` để tự động cắt ảnh từng trang PNG hiển thị trực tiếp tại đây.

## 4. Ghi chú luyện tập từng đoạn

<div class="piano-practice-callout">
  <strong>Chỗ dễ vấp cần đánh dấu trước:</strong> Mọi nốt F trong bài đều là <code>F#</code>; ngoài ra cần đặc biệt chú ý các dấu thăng bất thường <code>C#</code>, <code>D#</code>, <code>G#</code>, <code>A#</code> tạo màu hòa âm đặc trưng của Joe Hisaishi và cụm móc kép ở ô 18, ô 40–46.
</div>

- **Intro (Ô 1–5):** Chơi mềm ở tốc độ khoảng 80–82 BPM, giữ ngân quãng `D#5 + B5` qua ô 5 rồi lấy đà nhẹ bằng nốt `B4` vào chủ đề chính.
- **Chủ đề chính A1 & A2 (Ô 6–22):** Tay trái rải 3 nốt gọn gàng, không đạp pedal quá dày để giữ độ trong trẻo kiểu nhịp bước; tách riêng cụm móc kép `B5–A5–G5–F#5` ở ô 18 tập chậm trước.
- **Đoạn B (Ô 23–31):** Nối tiếng mượt ở các nốt lặp `G5`, `E5` bằng cách đổi ngón linh hoạt; chú ý hai bước đi chromatic đi lên `G#4 → A4` (ô 27) và `A#4 → B4 → C#5` (ô 28).
- **Coda & Kết (Ô 40–48):** Chuỗi móc kép láy đi xuống theo vòng bậc 5 cần giữ đều cổ tay; đến ô 47 rải vút từ `E4` lên `E6` giảm dần âm lượng và kết thật nhẹ (`pp`) ở ô 48.

### Quy trình tập từng tay trước khi ghép

1. **Bước 1 — Khởi động âm giai Mi thứ hòa thanh (`E–F#–G–A–B–C–D#–E`):** Giúp bàn tay làm quen trước vị trí các phím đen `F#` và `D#`.
2. **Bước 2 — Tách riêng các ô móc kép (ô 18 và ô 40–46):** Tập với **Bản tập chậm (70 BPM)** theo kiểu nhịp chấm dôi để làm đều lực từng ngón.
3. **Bước 3 — Ghép hai tay không pedal ở đoạn A1/A2:** Kiểm tra độ gọn của tay trái trước khi thêm pedal nông.
4. **Bước 4 — Chơi liền mạch trọn bài ở 94 BPM:** Tạo tương phản sắc thái rõ giữa Intro mềm, chủ đề chính tươi sáng và Coda lắng dần.
