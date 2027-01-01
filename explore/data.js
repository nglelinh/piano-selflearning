window.EXPLORE_CHAPTERS = {
  "01": {
    "vi": "Bàn phím, Quãng & Âm giai",
    "en": "Keyboard, Intervals & Scales"
  },
  "02": {
    "vi": "Hợp âm & Vòng hòa âm",
    "en": "Chords & Progressions"
  },
  "03": {
    "vi": "Nhịp điệu & Luyện tập hiệu quả",
    "en": "Rhythm & Practice Method"
  }
};

window.EXPLORE_NODES = {
  "overview": {
    "id": "overview",
    "level": 1,
    "parent": null,
    "scene": "overview",
    "children": [
      "scales-intervals",
      "chords-harmony",
      "practice-rhythm"
    ],
    "rel": [],
    "chapters": [
      "01",
      "02",
      "03"
    ],
    "title": {
      "vi": "Bản đồ Piano & Nhạc lý thực hành",
      "en": "Piano & Practical Theory Map"
    },
    "lead": {
      "vi": "Nối 12 nốt bán âm và thang âm Trưởng/Thứ qua hợp âm ba/bảy tới vòng bậc V và phương pháp luyện chậm.",
      "en": "Connects the 12 semitones and scales through triads/7ths to chord progressions and slow practice."
    },
    "what": {
      "vi": "Hiểu cấu trúc quãng và vòng bậc 5 giúp bạn đọc sheet nhanh, đệm hát linh hoạt và ghi nhớ bản nhạc lâu hơn.",
      "en": "Mastering intervals and harmonic patterns accelerates sight-reading, accompaniment, and memory."
    },
    "how": {
      "vi": "Tần số đều âm (12-TET) tăng theo lũy thừa bậc 12 của 2: $$f_n = 440 \\cdot 2^{(n-69)/12}\\ \\text{Hz}$$",
      "en": "12-TET equal temperament tuning: $$f_n = 440 \\cdot 2^{(n-69)/12}\\ \\text{Hz}$$"
    },
    "why": {
      "vi": "Giúp chuyển giọng (transpose) tức thì và hiểu logic cảm xúc đằng sau mọi bản nhạc piano.",
      "en": "Enables instant transposition and deeper musical phrasing."
    },
    "specs": [
      [
        {
          "vi": "Bàn phím chuẩn",
          "en": "Standard keys"
        },
        "88 phím (A0–C8), A4 = 440 Hz"
      ],
      [
        {
          "vi": "Công thức Trưởng",
          "en": "Major scale"
        },
        "W–W–H–W–W–W–H (2–2–1–2–2–2–1)"
      ]
    ],
    "fact": {
      "vi": "Bấm ↗ Interactive Labs để nghe và xem hợp âm sáng trực tiếp trên bàn phím 88 phím.",
      "en": "Open ↗ Interactive Labs to play and visualize chords live on an 88-key keyboard."
    }
  },
  "scales-intervals": {
    "id": "scales-intervals",
    "level": 2,
    "parent": "overview",
    "scene": "scales-intervals",
    "children": [],
    "rel": [
      "chords-harmony",
      "practice-rhythm"
    ],
    "chapters": [
      "01"
    ],
    "title": {
      "vi": "12 Nốt, Quãng & Âm giai",
      "en": "12 Notes, Intervals & Scales"
    },
    "lead": {
      "vi": "Toàn bộ 88 phím đàn chỉ là sự lặp lại theo quãng tám của 12 cao độ cơ bản.",
      "en": "All 88 keys simply repeat the same 12 pitch classes across octaves."
    },
    "what": {
      "vi": "Quãng 5 đúng (7 bán âm) có tỷ số tần số gần $3:2$; quãng 8 (12 bán âm) nhân đôi tần số.",
      "en": "A perfect fifth (7 semitones) approximates a $3:2$ ratio; an octave doubles frequency."
    },
    "how": {
      "vi": "Nhảy lên 1 quãng 8 (12 bán âm): $$f(n + 12) = 2\\, f(n)$$",
      "en": "One octave up (12 semitones): $$f(n + 12) = 2\\, f(n)$$"
    },
    "why": {
      "vi": "Nắm vững mẫu cung–nửa cung giúp bạn bấm ngay mọi giọng mà không cần học vẹt.",
      "en": "Knowing step patterns lets you play in any key without rote memorization."
    },
    "specs": [
      [
        {
          "vi": "Trưởng (Major)",
          "en": "Major"
        },
        "2–2–1–2–2–2–1 bán âm"
      ],
      [
        {
          "vi": "Thứ tự nhiên",
          "en": "Natural Minor"
        },
        "2–1–2–2–1–2–2 bán âm"
      ]
    ],
    "fact": {
      "vi": "Đô trưởng (C Major) và La thứ (A Minor) dùng chung toàn bộ 7 phím trắng.",
      "en": "C Major and A Minor share the exact same seven white keys."
    }
  },
  "chords-harmony": {
    "id": "chords-harmony",
    "level": 2,
    "parent": "overview",
    "scene": "chords-harmony",
    "children": [],
    "rel": [
      "scales-intervals",
      "practice-rhythm"
    ],
    "chapters": [
      "02"
    ],
    "title": {
      "vi": "Hợp âm & Vòng hòa âm",
      "en": "Chords & Progressions"
    },
    "lead": {
      "vi": "Cảm xúc âm nhạc đến từ sự căng–giãn: hợp âm át (V7) luôn muốn giải quyết về chủ âm (I).",
      "en": "Musical momentum comes from tension and release: V7 resolves home to I."
    },
    "what": {
      "vi": "Đảo hợp âm giữ nguyên 3 nốt nhưng đổi nốt bass giúp tay trái di chuyển mượt (voice leading).",
      "en": "Chord inversions reorder notes to keep left-hand transitions smooth (voice leading)."
    },
    "how": {
      "vi": "Khoảng cách bán âm từ nốt gốc: $$\\text{Maj} = (0,4,7),\\quad \\text{Min} = (0,3,7),\\quad \\text{Dom7} = (0,4,7,10)$$",
      "en": "Semitones above root: $$\\text{Maj} = (0,4,7),\\quad \\text{Min} = (0,3,7),\\quad \\text{Dom7} = (0,4,7,10)$$"
    },
    "why": {
      "vi": "Giúp đệm hầu hết bài hát pop, cổ điển và ngẫu hứng mà không lệ thuộc từng nốt viết sẵn.",
      "en": "Unlocks accompaniment and improvisation across pop and classical styles."
    },
    "specs": [
      [
        {
          "vi": "Pop kinh điển",
          "en": "Pop loop"
        },
        "I – V – vi – IV (C – G – Am – F)"
      ],
      [
        {
          "vi": "Cadence",
          "en": "Cadence"
        },
        "V7 → I (giải quyết trọn vẹn)"
      ]
    ],
    "fact": {
      "vi": "Nhấn nút ↗ Interactive Labs để bấm thử từng hợp âm trong 8 âm giai trên Piano Chord Explorer.",
      "en": "Open ↗ Interactive Labs to audition chords across 8 scales on Piano Chord Explorer."
    }
  },
  "practice-rhythm": {
    "id": "practice-rhythm",
    "level": 2,
    "parent": "overview",
    "scene": "practice-rhythm",
    "children": [],
    "rel": [
      "scales-intervals",
      "chords-harmony"
    ],
    "chapters": [
      "03"
    ],
    "title": {
      "vi": "Nhịp điệu & Luyện tập 70→100%",
      "en": "Rhythm & Slow Practice Loop"
    },
    "lead": {
      "vi": "Luyện chậm chính xác xây dựng trí nhớ cơ đúng ngay từ đầu — nhanh hơn nhiều so với sửa lỗi về sau.",
      "en": "Slow accurate repetition wires correct muscle memory far faster than fixing mistakes later."
    },
    "what": {
      "vi": "Chia đoạn nhỏ 2–4 ô nhịp, tập riêng từng tay với metronome, ghép tay ở 70% tốc độ rồi tăng dần.",
      "en": "Loop 2–4 measure chunks, practice hands separately, combine at 70% tempo, then scale up."
    },
    "how": {
      "vi": "Tốc độ tập chuẩn theo bậc: $$\\text{BPM}_{k} = 0.70 \\to 0.85 \\to 1.00 \\times \\text{BPM}_{\\text{target}}$$",
      "en": "Progressive tempo ladder: $$\\text{BPM}_{k} = 0.70 \\to 0.85 \\to 1.00 \\times \\text{BPM}_{\\text{target}}$$"
    },
    "why": {
      "vi": "Giúp chơi chắc nhịp, thả lỏng cổ tay và tự tin biểu diễn trọn bài.",
      "en": "Builds rock-solid rhythm, relaxed wrists, and confident performance."
    },
    "specs": [
      [
        {
          "vi": "Nhịp cơ bản",
          "en": "Meters"
        },
        "4/4, 3/4 (Valse), 6/8"
      ],
      [
        {
          "vi": "Luyện hiệu quả",
          "en": "Optimal block"
        },
        "15–25 phút tập trung / đoạn khó"
      ]
    ],
    "fact": {
      "vi": "Chơi trọn 1 đoạn khó 3 lần liên tiếp không lỗi rồi mới chuyển tiếp giúp tiết kiệm 50% thời gian.",
      "en": "Three consecutive clean reps per chunk locks in learning twice as fast."
    }
  }
};
