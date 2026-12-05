# Piano Self-Learning

Khóa học tự học Piano trực tuyến tại [https://nglelinh.github.io/piano-selflearning/](https://nglelinh.github.io/piano-selflearning/) theo mô hình **1 bài học = 1 tác phẩm hoàn chỉnh**.

## Cấu trúc chuẩn 4 phần cho mỗi bài học

1. **Thông số kỹ thuật nhanh:** Giọng (Key), nhịp (Time Signature), tốc độ tập chậm (70–75%) & chuẩn (100%), trình độ, kỹ thuật trọng tâm.
2. **Video hướng dẫn Split-Screen (16:9 Full HD):** Khuôn nhạc gốc chạy con trỏ theo phách + bàn phím 61 phím dán nhãn `C–B` phân biệt tay phải/tay trái, kèm bản tập chậm và bản chuẩn.
3. **Sheet nhạc đọc trực tiếp & tải PDF:** Ảnh từng trang sheet sắc nét + nút tải PDF để in.
4. **Ghi chú luyện tập từng đoạn:** Chia đoạn Intro / A / B / Điệp khúc / Coda, chỗ dễ vấp và quy trình tập từng tay.

## Khung chương trình (Chương 0 – Chương 5)

- **Chương 0:** Tư thế, vị trí nốt `C–B`, đọc khóa Sol/Fa, nhịp 4/4 & 3/4 (*Luyện ngón 5 phím C–G*).
- **Chương 1:** Giai điệu tay phải + hợp âm nguyên/rải đơn giản (*Ode to Joy*, *Canon in C (Easy)*, *Minuet in G*).
- **Chương 2:** Đệm rải, chuyển khóa tay trái, dùng pedal theo hợp âm (*Proud of You — C Major*).
- **Chương 3:** Nhạc phim trữ tình — 1–2 dấu hóa, staccato, chạy móc kép (*A Town With An Ocean View — Em*).
- **Chương 4:** Ballad & Pop đương đại (*River Flows in You*, *Kiss the Rain*, *Mariage d'Amour*).
- **Chương 5:** Cổ điển nhập môn (*Prelude in C Major*, *Für Elise*, *Gymnopédie No. 1*).

## Tự động hóa sản xuất bài mới (`piano_studio/`)

Xem chi tiết hướng dẫn chạy 1 lệnh tại [`piano_studio/README.md`](piano_studio/README.md):

```bash
python3 piano_studio/pipeline.py \
  --score piano_studio/scores/01_01_ode_to_joy_easy.json \
  --chapter 01 \
  --order 2 \
  --commit --push
```
