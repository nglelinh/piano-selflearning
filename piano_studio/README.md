# Piano Studio Pipeline

Công cụ tự động hóa sản xuất bài học cho khóa **Piano Self-Learning** chỉ với 1 lệnh.

## Quy trình tự động

1. **Xử lý sheet nhạc (`sheet_processor.py`)**: Nhận file PDF sheet gốc (cắt từng dòng nhạc & định vị vạch nhịp) hoặc bản ký âm JSON (tự động khắc khuôn nhạc đôi xuất file PDF + ảnh từng trang PNG sắc nét).
2. **Tổng hợp âm thanh (`audio_synth.py`)**: Tạo âm thanh piano stereo 48kHz có ngân pedal và reverb phòng hòa nhạc cho cả 2 tốc độ (75% & 100%).
3. **Render video Split-Screen (`video_renderer.py`)**: Xuất video 16:9 Full HD (1920×1080, H.264/AAC, dung lượng nhẹ):
   - Nửa trên: Khuôn nhạc gốc có con trỏ xanh chạy theo phách và dòng xem trước.
   - Nửa dưới: Bàn phím 61 phím (`C2–C7`) dán nhãn `C–B`, phân biệt màu **Tay phải (xanh dương)** và **Tay trái (xanh tím)**.
4. **Tạo bài học Markdown (`lesson_generator.py`)**: Tự động sinh bài học 4 phần chuẩn vào `contents/vi/chapterXX/_posts/`, nhúng sẵn 2 tốc độ video, ảnh sheet và nút tải PDF.
5. **Xuất bản GitHub Pages (`pipeline.py`)**: Tùy chọn `--commit --push` để đẩy thẳng lên nhánh `main`.

## Cài đặt

```bash
pip install -r piano_studio/requirements.txt
# Yêu cầu có sẵn ffmpeg trong PATH
```

## Chạy 1 lệnh cho bài mới

```bash
# Từ file ký âm JSON (tự tạo PDF + PNG + 2 video + bài Markdown):
python3 piano_studio/pipeline.py \
  --score piano_studio/scores/01_01_ode_to_joy_easy.json \
  --chapter 01 \
  --order 2 \
  --commit --push

# Kết hợp với file PDF sheet nhạc gốc có sẵn:
python3 piano_studio/pipeline.py \
  --score piano_studio/scores/my_piece.json \
  --pdf /path/to/original_sheet.pdf \
  --chapter 04 \
  --order 2 \
  --slow-ratio 0.70 \
  --commit --push
```
