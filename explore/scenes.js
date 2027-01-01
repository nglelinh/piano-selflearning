window.EXPLORE_SCENES = {};
(function () {
  const K = window.ExploreKit;

  window.EXPLORE_SCENES["overview"] = function (ctx) {
    const svg = ctx.svg, L = ctx.lang, go = ctx.go;
    K.initStage(svg);
    K.header(svg, L === "en" ? "Piano & Music Theory \u2014 Keys to Performance" : "Piano & Nh\u1ea1c l\u00fd \u2014 T\u1eeb Ph\u00edm \u0111\u00e0n \u0111\u1ebfn B\u1ea3n nh\u1ea1c", L === "en" ? "Click each pillar (\u2197) for scales, chords, and practice structure" : "B\u1ea5m t\u1eebng tr\u1ee5 c\u1ed9t (\u2197) \u0111\u1ec3 xem c\u00f4ng th\u1ee9c \u00e2m giai, h\u1ee3p \u00e2m & luy\u1ec7n t\u1eadp");
    const c1 = K.card(svg, 42, 102, 274, 466, {
      accent: "#10b981",
      badge: L === "en" ? "PILLAR 1 \u00b7 PITCH" : "TR\u1ee4 C\u1ed8T 1 \u00b7 CAO \u0110\u1ed8",
      title: L === "en" ? "12 Notes, Intervals & Scales" : "12 N\u1ed1t, Qu\u00e3ng & \u00c2m giai",
      sub: "W-W-H-W-W-W-H \u00b7 A4=440Hz",
      formula: "f_n = 440 \u00b7 2^{(n-69)/12}",
      targetId: "scales-intervals", go: go
    });
    K.block(svg, "fourier-wave", 66, 212, 104, 92, { label: "Pitch & Octave", targetId: "scales-intervals", go: go });
    K.block(svg, "clock-oscillator", 188, 212, 104, 92, { label: "12-TET", targetId: "scales-intervals", go: go });
    K.block(svg, "speaker", 94, 344, 170, 108, { label: "Acoustic", targetId: "scales-intervals", go: go });
    K.mathPill(svg, 179, 498, 224, "Octave = 12 semitones (\u00d72 Hz)", { accent: "#10b981" });
    const c2 = K.card(svg, 343, 102, 274, 466, {
      accent: "#2563eb",
      badge: L === "en" ? "PILLAR 2 \u00b7 HARMONY" : "TR\u1ee4 C\u1ed8T 2 \u00b7 H\u00d2A \u00c2M",
      title: L === "en" ? "Chords & Progressions" : "H\u1ee3p \u00e2m & V\u00f2ng h\u00f2a \u00e2m",
      sub: "Triads \u00b7 7ths \u00b7 I\u2013V\u2013vi\u2013IV",
      formula: "Major = (0, 4, 7) \u00b7 Minor = (0, 3, 7)",
      targetId: "chords-harmony", go: go
    });
    K.block(svg, "matrix-grid", 367, 212, 104, 92, { label: "Triad Shapes", targetId: "chords-harmony", go: go });
    K.block(svg, "graph-network", 489, 212, 104, 92, { label: "Progressions", targetId: "chords-harmony", go: go });
    K.block(svg, "speaker", 395, 344, 170, 108, { label: "Voicing", targetId: "chords-harmony", go: go });
    K.mathPill(svg, 480, 498, 224, "Tension (V7) \u2192 Resolution (I)", { accent: "#2563eb" });
    const c3 = K.card(svg, 644, 102, 274, 466, {
      accent: "#7c3aed",
      badge: L === "en" ? "PILLAR 3 \u00b7 PRACTICE" : "TR\u1ee4 C\u1ed8T 3 \u00b7 LUY\u1ec6N T\u1eacP",
      title: L === "en" ? "Rhythm & Slow Practice Loop" : "Nh\u1ecbp \u0111i\u1ec7u & Luy\u1ec7n t\u1eadp 70\u2192100%",
      sub: "Hands Sep \u00b7 Metronome \u00b7 Loop",
      formula: "Slow (70%) \u2192 Accurate \u2192 Fast (100%)",
      targetId: "practice-rhythm", go: go
    });
    K.block(svg, "clock-oscillator", 668, 212, 104, 92, { label: "Metronome", targetId: "practice-rhythm", go: go });
    K.block(svg, "stack-queue", 790, 212, 104, 92, { label: "Chunking", targetId: "practice-rhythm", go: go });
    K.block(svg, "speaker", 696, 344, 170, 108, { label: "Full Tempo", targetId: "practice-rhythm", go: go });
    K.mathPill(svg, 781, 498, 224, "Chunking beats mindless repetition", { accent: "#7c3aed" });
    K.connector(svg, [[316, 330], [343, 330]], { arrow: true, flow: true, color: "#10b981" });
    K.connector(svg, [[617, 330], [644, 330]], { arrow: true, flow: true, color: "#2563eb" });
    const steps = [
      {
            "ch": "01",
            "title": {
                  "vi": "Âm giai & Quãng",
                  "en": "Scales & Intervals"
            },
            "desc": {
                  "vi": "Mẫu cung–nửa cung tạo mọi thang âm Trưởng/Thứ.",
                  "en": "Whole–half step formulas generate every major/minor scale."
            }
      },
      {
            "ch": "02",
            "title": {
                  "vi": "Hợp âm",
                  "en": "Chords"
            },
            "desc": {
                  "vi": "Chồng quãng 3 để tạo bộ ba Trưởng/Thứ/Giảm và hợp âm 7.",
                  "en": "Stacking thirds forms triads and lush seventh chords."
            }
      },
      {
            "ch": "03",
            "title": {
                  "vi": "Luyện tập",
                  "en": "Practice"
            },
            "desc": {
                  "vi": "Tách tay, tập chậm 70% cùng metronome rồi tăng dần lên 100%.",
                  "en": "Hands separate at 70% tempo with metronome before full speed."
            }
      }
];
    const groups = [c1, c2, c3];
    return K.stepController(ctx, steps, function (i) { K.highlightGroup(groups, i); });
  };

  window.EXPLORE_SCENES["scales-intervals"] = function (ctx) {
    const svg = ctx.svg, L = ctx.lang, go = ctx.go;
    K.initStage(svg);
    K.header(svg, L === "en" ? "12 Notes, Intervals & Scales" : "12 N\u1ed1t, Qu\u00e3ng & \u00c2m giai", L === "en" ? "12-tone equal temperament and major/minor scale formulas" : "H\u1ec7 th\u1ed1ng \u0111\u1ec1u \u00e2m 12 b\u00e1n \u00e2m v\u00e0 c\u1ea5u t\u1ea1o thang \u00e2m Tr\u01b0\u1edfng/Th\u1ee9");
    const s1 = K.card(svg, 48, 134, 248, 360, {
      accent: "#10b981",
      badge: "STEP 01",
      title: L === "en" ? "Pitch & Waves" : "Cao \u0111\u1ed9 & S\u00f3ng \u00e2m",
      sub: "A4 = 440 Hz",
      formula: "2\u00d7 = Octave"
    });
    K.block(svg, "fourier-wave", 102, 256, 140, 118, { label: "Harmonics" });
    K.mathPill(svg, 172, 428, 208, "Consonance", { accent: "#10b981" });
    const s2 = K.card(svg, 356, 134, 248, 360, {
      accent: "#2563eb",
      badge: "STEP 02",
      title: L === "en" ? "Circle / 12-TET" : "V\u00f2ng 12 n\u1ed1t",
      sub: "B\u00e1n \u00e2m \u0111\u1ec1u nhau",
      formula: "2^(1/12) step"
    });
    K.block(svg, "clock-oscillator", 410, 256, 140, 118, { label: "12-TET" });
    K.mathPill(svg, 480, 428, 208, "Circle of 5ths", { accent: "#2563eb" });
    const s3 = K.card(svg, 664, 134, 248, 360, {
      accent: "#7c3aed",
      badge: "STEP 03",
      title: L === "en" ? "Scales" : "\u00c2m giai Tr\u01b0\u1edfng/Th\u1ee9",
      sub: "M\u1eabu W-W-H",
      formula: "7 scale degrees"
    });
    K.block(svg, "speaker", 718, 256, 140, 118, { label: "Tonality" });
    K.mathPill(svg, 788, 428, 208, "Key signatures", { accent: "#7c3aed" });
    K.connector(svg, [[296, 314], [356, 314]], { arrow: true, flow: true, color: "#10b981" });
    K.connector(svg, [[604, 314], [664, 314]], { arrow: true, flow: true, color: "#2563eb" });
    K.mathPill(svg, 480, 540, 560, "Relative minor starts on degree 6 (e.g. C \u2192 Am)", { accent: "#10b981" });
    const steps = [
      {
            "ch": "01",
            "title": {
                  "vi": "Quãng",
                  "en": "Intervals"
            },
            "desc": {
                  "vi": "Mọi hợp âm và giai điệu đều được đo bằng số bán âm.",
                  "en": "Every chord and melody is built from semitone intervals."
            }
      },
      {
            "ch": "01",
            "title": {
                  "vi": "Vòng bậc 5",
                  "en": "Circle of 5ths"
            },
            "desc": {
                  "vi": "Di chuyển theo quãng 5 cho biết thứ tự dấu thăng/giáng.",
                  "en": "Stepping by fifths organizes all key signatures cleanly."
            }
      },
      {
            "ch": "01",
            "title": {
                  "vi": "Chuyển giọng",
                  "en": "Transpose"
            },
            "desc": {
                  "vi": "Dịch chuyển cùng một mẫu quãng sang phím gốc bất kỳ.",
                  "en": "Shifts any melody or chord pattern to a new root key."
            }
      }
];
    const groups = [s1, s2, s3];
    return K.stepController(ctx, steps, function (i) { K.highlightGroup(groups, i); });
  };

  window.EXPLORE_SCENES["chords-harmony"] = function (ctx) {
    const svg = ctx.svg, L = ctx.lang, go = ctx.go;
    K.initStage(svg);
    K.header(svg, L === "en" ? "Chords & Progressions" : "H\u1ee3p \u00e2m & V\u00f2ng h\u00f2a \u00e2m", L === "en" ? "Triad intervals, inversions, and functional harmonic motion" : "C\u1ea5u t\u1ea1o h\u1ee3p \u00e2m ba, \u0111\u1ea3o h\u1ee3p \u00e2m v\u00e0 chuy\u1ec3n \u0111\u1ed9ng c\u00f4ng n\u0103ng h\u00f2a \u00e2m");
    const s1 = K.card(svg, 48, 134, 248, 360, {
      accent: "#10b981",
      badge: "STEP 01",
      title: L === "en" ? "Triads & 7ths" : "B\u1ed9 ba & H\u1ee3p \u00e2m 7",
      sub: "0-4-7 / 0-3-7",
      formula: "Root + 3rd + 5th"
    });
    K.block(svg, "matrix-grid", 102, 256, 140, 118, { label: "Chord Shape" });
    K.mathPill(svg, 172, 428, 208, "Inversions", { accent: "#10b981" });
    const s2 = K.card(svg, 356, 134, 248, 360, {
      accent: "#2563eb",
      badge: "STEP 02",
      title: L === "en" ? "Progressions" : "V\u00f2ng h\u00f2a \u00e2m",
      sub: "I \u2192 IV \u2192 V \u2192 I",
      formula: "ii\u2013V7\u2013I"
    });
    K.block(svg, "graph-network", 410, 256, 140, 118, { label: "Harmony" });
    K.mathPill(svg, 480, 428, 208, "Voice leading", { accent: "#2563eb" });
    const s3 = K.card(svg, 664, 134, 248, 360, {
      accent: "#7c3aed",
      badge: "STEP 03",
      title: L === "en" ? "Voicing" : "M\u00e0u s\u1eafc Voicing",
      sub: "M\u1edf r\u1ed9ng 9/11",
      formula: "Smooth bass"
    });
    K.block(svg, "speaker", 718, 256, 140, 118, { label: "Sound" });
    K.mathPill(svg, 788, 428, 208, "Expressive tone", { accent: "#7c3aed" });
    K.connector(svg, [[296, 314], [356, 314]], { arrow: true, flow: true, color: "#10b981" });
    K.connector(svg, [[604, 314], [664, 314]], { arrow: true, flow: true, color: "#2563eb" });
    K.mathPill(svg, 480, 540, 560, "ii \u2013 V7 \u2013 I is the backbone of jazz & pop", { accent: "#2563eb" });
    const steps = [
      {
            "ch": "02",
            "title": {
                  "vi": "Cấu tạo",
                  "en": "Intervals"
            },
            "desc": {
                  "vi": "Chỉ thay đổi 1 bán âm ở bậc 3 biến Trưởng vui thành Thứ buồn.",
                  "en": "Lowering the third by 1 semitone flips major into minor."
            }
      },
      {
            "ch": "02",
            "title": {
                  "vi": "Công năng",
                  "en": "Function"
            },
            "desc": {
                  "vi": "Chủ (I) – Hạ át (IV) – Át (V) dẫn dắt câu nhạc tự nhiên.",
                  "en": "Tonic, subdominant, and dominant drive phrase movement."
            }
      },
      {
            "ch": "02",
            "title": {
                  "vi": "Đảo thế bấm",
                  "en": "Inversions"
            },
            "desc": {
                  "vi": "Giữ nốt chung để tay không nhảy xa khi chuyển hợp âm.",
                  "en": "Keeps common tones anchored for effortless chord transitions."
            }
      }
];
    const groups = [s1, s2, s3];
    return K.stepController(ctx, steps, function (i) { K.highlightGroup(groups, i); });
  };

  window.EXPLORE_SCENES["practice-rhythm"] = function (ctx) {
    const svg = ctx.svg, L = ctx.lang, go = ctx.go;
    K.initStage(svg);
    K.header(svg, L === "en" ? "Rhythm & Slow Practice Loop" : "Nh\u1ecbp \u0111i\u1ec7u & Luy\u1ec7n t\u1eadp 70\u2192100%", L === "en" ? "Structured workflow for learning new pieces accurately" : "Quy tr\u00ecnh 4 b\u01b0\u1edbc h\u1ecdc m\u1ed9t b\u1ea3n nh\u1ea1c m\u1edbi nhanh v\u00e0 b\u1ec1n v\u1eefng");
    const s1 = K.card(svg, 48, 134, 248, 360, {
      accent: "#10b981",
      badge: "STEP 01",
      title: L === "en" ? "Chunk & Hands Sep" : "Chia \u0111o\u1ea1n & T\u00e1ch tay",
      sub: "2\u20134 \u00f4 nh\u1ecbp",
      formula: "LH / RH solo"
    });
    K.block(svg, "stack-queue", 102, 256, 140, 118, { label: "Chunks" });
    K.mathPill(svg, 172, 428, 208, "Isolate hard bars", { accent: "#10b981" });
    const s2 = K.card(svg, 356, 134, 248, 360, {
      accent: "#2563eb",
      badge: "STEP 02",
      title: L === "en" ? "70% Metronome" : "Ch\u1eadm v\u1edbi Metronome",
      sub: "\u0110\u1ec1u nh\u1ecbp & ng\u00f3n",
      formula: "0.7 \u00d7 BPM"
    });
    K.block(svg, "clock-oscillator", 410, 256, 140, 118, { label: "Metronome" });
    K.mathPill(svg, 480, 428, 208, "Zero tension", { accent: "#2563eb" });
    const s3 = K.card(svg, 664, 134, 248, 360, {
      accent: "#7c3aed",
      badge: "STEP 03",
      title: L === "en" ? "Full Performance" : "Gh\u00e9p b\u00e0i 100%",
      sub: "S\u1eafc th\u00e1i & Pedal",
      formula: "1.0 \u00d7 BPM"
    });
    K.block(svg, "speaker", 718, 256, 140, 118, { label: "Performance" });
    K.mathPill(svg, 788, 428, 208, "Dynamics", { accent: "#7c3aed" });
    K.connector(svg, [[296, 314], [356, 314]], { arrow: true, flow: true, color: "#10b981" });
    K.connector(svg, [[604, 314], [664, 314]], { arrow: true, flow: true, color: "#2563eb" });
    K.mathPill(svg, 480, 540, 560, "Clean at 70% BPM before speeding up", { accent: "#7c3aed" });
    const steps = [
      {
            "ch": "03",
            "title": {
                  "vi": "Tách đoạn",
                  "en": "Chunking"
            },
            "desc": {
                  "vi": "Tập trung sửa đúng ô nhịp khó thay vì đánh lại từ đầu bài.",
                  "en": "Targets tricky measures instead of always restarting bar 1."
            }
      },
      {
            "ch": "03",
            "title": {
                  "vi": "70% BPM",
                  "en": "Slow Tempo"
            },
            "desc": {
                  "vi": "Đảm bảo số ngón, nhịp và độ thả lỏng chuẩn 100% trước khi tăng tốc.",
                  "en": "Verifies fingering, pulse, and relaxed technique at 70% speed."
            }
      },
      {
            "ch": "03",
            "title": {
                  "vi": "Biểu diễn",
                  "en": "Dynamics"
            },
            "desc": {
                  "vi": "Thêm cường độ $p/f$ và pedal khi kỹ thuật đã tự động.",
                  "en": "Layers dynamics and pedaling once notes feel effortless."
            }
      }
];
    const groups = [s1, s2, s3];
    return K.stepController(ctx, steps, function (i) { K.highlightGroup(groups, i); });
  };

  window.CourseExplorer.init({
    storageKey: "piano-explore-lang",
    brand: { vi: "Kh\u00e1m ph\u00e1 Piano & Nh\u1ea1c l\u00fd", en: "Piano & Theory Explorer" },
    docTitle: { vi: "Kh\u00e1m ph\u00e1 Piano & Nh\u1ea1c l\u00fd \u2014 Interactive Explorer", en: "Piano & Music Theory Explorer \u2014 Interactive Map" },
    rootId: "overview"
  });
})();
