"""Studio-grade Multi-Instrument Play-Along Backing Track synthesizer (FluidSynth + FluidR3_GM, zero piano).

v2 Studio Arrangement Engine:
- Rich open-voicing orchestral strings with live 16-step CC11 expression swells per bar
- Flowing 8th-note fingerpicked Acoustic Guitar / Orchestral Harp arpeggios with human accents
- Lyrical Solo Cello / Flute counter-melodies weaving into long-note gaps
- Melodic Bass with smooth walking/passing approach notes into the next chord
- Expressive genre-matched percussion with dynamic section arcs, ghost notes, and 4/8-bar fills
- Subtle Celesta / High Violin octave layers during Chorus/Climax sections
- Studio mastering EQ ("piano pocket" mid scoop, warm low shelf, silky air, stereo width, loudnorm)
- 1-bar woodblock count-in + pickup-bar awareness
"""

from __future__ import annotations

import math
import re
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from audio_synth import NOTE_OFFSETS, SAMPLE_RATE, note_to_midi

SOUNDFONT_PATH = Path("/usr/share/sounds/sf2/FluidR3_GM.sf2")
TICKS_PER_BEAT = 480

CHORD_TEMPLATES: dict[str, tuple[int, ...]] = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "sus4": (0, 5, 7),
    "sus2": (0, 2, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "dom7": (0, 4, 7, 10),
}


# ---------------------------------------------------------------------------
# Pure-Python Standard MIDI File (Type 1) Writer
# ---------------------------------------------------------------------------


def _encode_vlq(value: int) -> bytes:
    value = max(0, int(value))
    out = [value & 0x7F]
    value >>= 7
    while value > 0:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.reverse()
    return bytes(out)


class _MidiTrack:
    def __init__(self, name: str = "") -> None:
        self.events: list[tuple[int, int, bytes]] = []
        self._seq = 0
        if name:
            nb = name.encode("ascii", errors="ignore")
            self.add_raw(0, bytes([0xFF, 0x03]) + _encode_vlq(len(nb)) + nb)

    def add_raw(self, tick: int, data: bytes, priority: int = 10) -> None:
        self.events.append((max(0, int(tick)), priority * 1000000 + self._seq, data))
        self._seq += 1

    def program_change(self, tick: int, channel: int, program: int) -> None:
        self.add_raw(tick, bytes([0xC0 | (channel & 0x0F), program & 0x7F]), priority=1)

    def control_change(self, tick: int, channel: int, cc: int, value: int) -> None:
        v = max(0, min(127, int(value)))
        self.add_raw(tick, bytes([0xB0 | (channel & 0x0F), cc & 0x7F, v]), priority=2)

    def expression_swell(self, start_tick: int, dur_ticks: int, channel: int, lo: int = 86, peak: int = 122, steps: int = 12) -> None:
        """Write a smooth breathing CC11 expression curve across a phrase/bar."""
        if dur_ticks < 120:
            return
        for i in range(steps + 1):
            u = i / steps
            # Smooth bell-shaped arch peaking around 55% of the bar
            arch = math.sin(math.pi * (u ** 0.85))
            val = int(round(lo + (peak - lo) * arch))
            t = start_tick + int(round(u * dur_ticks))
            self.control_change(t, channel, 11, val)

    def note(self, start_tick: int, dur_ticks: int, channel: int, pitch: int, velocity: int) -> None:
        p = max(0, min(127, int(pitch)))
        v = max(1, min(127, int(velocity)))
        d = max(12, int(dur_ticks))
        ch = channel & 0x0F
        self.add_raw(start_tick, bytes([0x90 | ch, p, v]), priority=5)
        self.add_raw(start_tick + d, bytes([0x80 | ch, p, 0]), priority=4)

    def to_bytes(self) -> bytes:
        self.events.sort(key=lambda e: (e[0], e[1]))
        body = bytearray()
        prev_tick = 0
        for tick, _, data in self.events:
            delta = max(0, tick - prev_tick)
            body.extend(_encode_vlq(delta))
            body.extend(data)
            prev_tick = tick
        body.extend(b"\x00\xFF\x2F\x00")
        return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _write_midi_file(path: Path, bpm: float, ts_num: int, ts_den: int, tracks: list[_MidiTrack]) -> None:
    meta = _MidiTrack("TempoMap")
    us_per_beat = int(round(60_000_000.0 / max(20.0, bpm)))
    meta.add_raw(0, b"\xFF\x51\x03" + us_per_beat.to_bytes(3, "big"), priority=0)
    den_pow = int(round(math.log2(max(1, ts_den))))
    meta.add_raw(0, bytes([0xFF, 0x58, 0x04, ts_num & 0xFF, den_pow & 0xFF, 24, 8]), priority=0)

    all_tracks = [meta, *tracks]
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(all_tracks), TICKS_PER_BEAT)
    with open(path, "wb") as f:
        f.write(header)
        for trk in all_tracks:
            f.write(trk.to_bytes())


# ---------------------------------------------------------------------------
# Harmonic Extraction & Smooth Open Voice-Leading
# ---------------------------------------------------------------------------


def _parse_chord_symbol(symbol: str) -> tuple[int, int, tuple[int, ...]] | None:
    s = (symbol or "").strip()
    if not s:
        return None
    m = re.match(r"^([A-Ga-g])([#b]?)(.*?)(?:/([A-Ga-g][#b]?))?$", s)
    if not m:
        return None
    root_name = m.group(1).upper() + m.group(2)
    if root_name not in NOTE_OFFSETS:
        return None
    root_pc = NOTE_OFFSETS[root_name]
    qual = m.group(3).strip().lower()
    bass_str = m.group(4)
    if bass_str:
        bn = bass_str[0].upper() + bass_str[1:]
        bass_pc = NOTE_OFFSETS.get(bn, root_pc)
    else:
        bass_pc = root_pc

    if "dim" in qual or "°" in qual:
        intervals = CHORD_TEMPLATES["dim"]
    elif "aug" in qual or "+" in qual:
        intervals = CHORD_TEMPLATES["aug"]
    elif "sus4" in qual:
        intervals = CHORD_TEMPLATES["sus4"]
    elif "sus2" in qual:
        intervals = CHORD_TEMPLATES["sus2"]
    elif "maj7" in qual:
        intervals = CHORD_TEMPLATES["maj7"]
    elif qual.startswith("m7") or qual.startswith("min7"):
        intervals = CHORD_TEMPLATES["min7"]
    elif qual.startswith("m") or qual.startswith("min") or qual.startswith("-"):
        intervals = CHORD_TEMPLATES["min"]
    elif "7" in qual:
        intervals = CHORD_TEMPLATES["dom7"]
    else:
        intervals = CHORD_TEMPLATES["maj"]
    return root_pc, bass_pc, intervals


def _infer_chord_from_events(
    lh_events: list[dict[str, Any]],
    rh_events: list[dict[str, Any]],
    prev_chord: tuple[int, int, tuple[int, ...]] | None,
) -> tuple[int, int, tuple[int, ...]]:
    lh_midis: list[tuple[float, int, float]] = []
    for ev in lh_events:
        b = float(ev.get("beat", 0.0))
        d = float(ev.get("dur", 1.0))
        for n in ev.get("notes", []):
            try:
                lh_midis.append((b, note_to_midi(n), d))
            except ValueError:
                pass

    rh_midis: list[tuple[float, int, float]] = []
    for ev in rh_events:
        b = float(ev.get("beat", 0.0))
        d = float(ev.get("dur", 1.0))
        for n in ev.get("notes", []):
            try:
                rh_midis.append((b, note_to_midi(n), d))
            except ValueError:
                pass

    if not lh_midis and not rh_midis:
        return prev_chord if prev_chord is not None else (0, 0, CHORD_TEMPLATES["maj"])

    if lh_midis:
        min_b = min(x[0] for x in lh_midis)
        early_lh = [x[1] for x in lh_midis if x[0] <= min_b + 0.25]
        bass_pc = min(early_lh) % 12
    else:
        bass_pc = min(x[1] for x in rh_midis) % 12

    weights = [0.0] * 12
    for b, m, d in lh_midis:
        weights[m % 12] += (2.8 if b <= 0.5 else 2.2) * max(0.5, min(2.0, d))
    for b, m, d in rh_midis:
        weights[m % 12] += 1.0 * max(0.4, min(2.0, d))

    best_score = -1e9
    best_chord = (bass_pc, bass_pc, CHORD_TEMPLATES["maj"])

    for root_pc in range(12):
        for q in ("maj", "min", "sus4", "sus2", "dim"):
            ivs = CHORD_TEMPLATES[q]
            chord_pcs = {(root_pc + iv) % 12 for iv in ivs}
            if bass_pc not in chord_pcs:
                continue
            in_sum = sum(weights[pc] for pc in chord_pcs)
            out_sum = sum(weights[pc] for pc in range(12) if pc not in chord_pcs)
            root_bonus = 2.6 if root_pc == bass_pc else -1.4
            qual_bonus = 0.5 if q in ("maj", "min") else -0.35
            third_pc = (root_pc + ivs[1]) % 12
            third_bonus = 1.2 if weights[third_pc] > 0.1 else -0.4
            inherit_bonus = 0.0
            if (
                prev_chord is not None
                and prev_chord[0] == root_pc
                and prev_chord[2] == ivs
                and weights[(root_pc + 3) % 12] < 0.1
                and weights[(root_pc + 4) % 12] < 0.1
            ):
                inherit_bonus = 1.5
            sc = in_sum - 0.55 * out_sum + root_bonus + qual_bonus + third_bonus + inherit_bonus
            if sc > best_score:
                best_score = sc
                best_chord = (root_pc, bass_pc, ivs)

    return best_chord


def _extract_measure_segments(
    measure: dict[str, Any],
    m_beats: float,
    prev_chord: tuple[int, int, tuple[int, ...]] | None,
) -> list[tuple[float, float, tuple[int, int, tuple[int, ...]]]]:
    parsed = _parse_chord_symbol(measure.get("chord", ""))
    if parsed is not None:
        return [(0.0, m_beats, parsed)]

    lh = measure.get("lh", [])
    rh = measure.get("rh", [])

    if m_beats >= 3.9 and lh:
        lh_first = [ev for ev in lh if float(ev.get("beat", 0.0)) < 2.0]
        lh_second = [ev for ev in lh if float(ev.get("beat", 0.0)) >= 2.0]
        if lh_first and lh_second:
            b1_start = min(float(ev["beat"]) for ev in lh_first)
            b2_start = min(float(ev["beat"]) for ev in lh_second)
            if abs(b2_start - 2.0) <= 0.1:
                low1 = min(note_to_midi(n) for ev in lh_first if float(ev["beat"]) <= b1_start + 0.1 for n in ev.get("notes", []))
                low2 = min(note_to_midi(n) for ev in lh_second if float(ev["beat"]) <= b2_start + 0.1 for n in ev.get("notes", []))
                pc1, pc2 = low1 % 12, low2 % 12
                if pc2 != pc1 and low2 <= low1 + 5 and (pc2 - pc1) % 12 != 7:
                    rh_first = [ev for ev in rh if float(ev.get("beat", 0.0)) < 2.0]
                    rh_second = [ev for ev in rh if float(ev.get("beat", 0.0)) >= 2.0]
                    c1 = _infer_chord_from_events(lh_first, rh_first, prev_chord)
                    c2 = _infer_chord_from_events(lh_second, rh_second, c1)
                    if c2[0] != c1[0] or c2[2] != c1[2]:
                        return [(0.0, 2.0, c1), (2.0, m_beats - 2.0, c2)]

    c = _infer_chord_from_events(lh, rh, prev_chord)
    return [(0.0, m_beats, c)]


def _voice_lead_pad(
    root_pc: int,
    intervals: tuple[int, ...],
    prev_voicing: list[int] | None,
    lo: int = 52,
    hi: int = 70,
) -> list[int]:
    pcs = [(root_pc + iv) % 12 for iv in intervals[:3]]
    candidates: list[list[int]] = []
    for base_oct in range(3, 6):
        for inv in range(len(pcs)):
            rot = pcs[inv:] + pcs[:inv]
            voicing: list[int] = []
            cur = base_oct * 12 + rot[0]
            for pc in rot:
                while cur % 12 != pc:
                    cur += 1
                voicing.append(cur)
                cur += 1
            if voicing[0] >= lo and voicing[-1] <= hi:
                candidates.append(voicing)
    if not candidates:
        base = 48 + root_pc
        if base < lo:
            base += 12
        return [base + iv for iv in intervals[:3]]

    if not prev_voicing:
        center = (lo + hi) * 0.5
        return min(candidates, key=lambda v: abs(sum(v) / len(v) - center))

    return min(candidates, key=lambda v: sum(abs(a - b) for a, b in zip(v, prev_voicing)))


def _bass_midi_for_pc(pc: int, lo: int = 33, hi: int = 48) -> int:
    m = 36 + pc
    while m < lo:
        m += 12
    while m > hi:
        m -= 12
    return m


def _approach_note(cur_bass: int, next_bass: int) -> int:
    """Return a smooth passing/approach tone leading from cur_bass into next_bass."""
    diff = next_bass - cur_bass
    if diff == 0:
        return cur_bass + 7 if cur_bass + 7 <= 52 else cur_bass - 5
    if abs(diff) <= 2:
        return next_bass - (1 if diff > 0 else -1)
    # Step 2 semitones below/above next_bass (classic warm ballad/pop walk-up)
    step = next_bass - 2 if diff > 0 else next_bass + 2
    if step == cur_bass:
        step = next_bass - 1 if diff > 0 else next_bass + 1
    return max(31, min(52, step))


# ---------------------------------------------------------------------------
# Style Detection & Rich Studio Arrangement
# ---------------------------------------------------------------------------


def detect_backing_style(score: dict[str, Any]) -> str:
    text = " ".join(
        str(score.get(k, "")).lower()
        for k in ("slug", "title", "composer", "level", "techniques")
    )
    if any(w in text for w in ("jazz", "blues", "chanson", "valse", "waltz", "autumn", "fly me", "paris", "la vie")):
        return "jazz_chanson"
    if any(w in text for w in ("chopin", "bach", "beethoven", "mozart", "czerny", "hanon", "burgmuller", "etude", "sonata", "minuet", "canon", "fur elise")):
        return "classical_etude"
    if any(w in text for w in ("yiruma", "einaudi", "ghibli", "joe hisaishi", "totoro", "spirited", "howl", "river flows", "kiss the rain", "ost")):
        return "ost_newage"
    return "ballad"


def _compute_measure_energies(score: dict[str, Any]) -> list[float]:
    measures = score["measures"]
    raw: list[float] = []
    for m in measures:
        n_rh = sum(len(ev.get("notes", [])) for ev in m.get("rh", []))
        n_lh = sum(len(ev.get("notes", [])) for ev in m.get("lh", []))
        max_rh = 60
        for ev in m.get("rh", []):
            for n in ev.get("notes", []):
                try:
                    max_rh = max(max_rh, note_to_midi(n))
                except ValueError:
                    pass
        pitch_boost = max(0.0, (max_rh - 64) / 18.0)
        raw.append(n_rh * 0.7 + n_lh * 0.5 + pitch_boost * 2.8)

    if not raw:
        return []
    lo_e, hi_e = min(raw), max(raw)
    span = max(1e-6, hi_e - lo_e)
    norm = [(x - lo_e) / span for x in raw]
    smoothed: list[float] = []
    for i in range(len(norm)):
        w0 = norm[max(0, i - 1)]
        w1 = norm[i]
        w2 = norm[min(len(norm) - 1, i + 1)]
        smoothed.append(0.25 * w0 + 0.50 * w1 + 0.25 * w2)
    return smoothed


def _build_arpeggio_pitches(root_pc: int, intervals: tuple[int, ...], lo: int = 48) -> list[int]:
    """Build a lush 6-note arpeggio ladder (R, 5, 8, 9/3, 3/5, 10) for fingerpicked Guitar / Harp."""
    r = lo + root_pc
    if r < lo:
        r += 12
    if r > lo + 11:
        r -= 12
    third = intervals[1] if len(intervals) > 1 else 4
    fifth = intervals[2] if len(intervals) > 2 else 7
    ninth = 14 if third in (3, 4) else 12
    return [
        r,                  # 0: Root
        r + fifth,          # 1: 5th
        r + 12,             # 2: Octave
        r + 12 + third,     # 3: 10th (3rd up an octave — open & shimmering!)
        r + 12 + fifth,     # 4: 12th
        r + ninth,          # 5: Add9 color tone
    ]


def _build_backing_midi(
    score: dict[str, Any],
    midi_path: Path,
    bpm: float,
    style: str,
    count_in_bars: int,
) -> tuple[float, float, list[dict[str, Any]]]:
    ts_str = score.get("time_signature", "4/4")
    ts_parts = ts_str.split("/")
    ts_num = int(ts_parts[0])
    ts_den = int(ts_parts[1]) if len(ts_parts) > 1 else 4
    default_beats = float(score.get("beats_per_measure", ts_num))
    measures = score["measures"]
    n_measures = len(measures)
    count_in_beats = float(count_in_bars) * default_beats
    energies = _compute_measure_energies(score)

    # Pre-extract harmony for ALL measures so we have lookahead for passing bass & counter-melody!
    all_segments: list[list[tuple[float, float, tuple[int, int, tuple[int, ...]]]]] = []
    prev_c: tuple[int, int, tuple[int, ...]] | None = None
    pickup_first_bar = False
    for m_idx, measure in enumerate(measures):
        m_beats = float(measure.get("beats", default_beats))
        if m_idx == 0 and not measure.get("chord") and not measure.get("lh"):
            rh_evs = measure.get("rh", [])
            if rh_evs and min(float(ev.get("beat", 0.0)) for ev in rh_evs) >= 1.5:
                pickup_first_bar = True
                all_segments.append([])
                continue
        segs = _extract_measure_segments(measure, m_beats, prev_c)
        all_segments.append(segs)
        if segs:
            prev_c = segs[-1][2]

    # 7-Channel Rich Studio Ensemble (ZERO PIANO ON ANY CHANNEL!)
    trk_strings = _MidiTrack("LushStrings")      # Ch 0
    trk_pad = _MidiTrack("WarmPadOrViolin")      # Ch 1
    trk_bass = _MidiTrack("MelodicBass")         # Ch 2
    trk_arp = _MidiTrack("FingerpickArp")        # Ch 3 (Steel Guitar / Harp / Nylon / Pizz)
    trk_sparkle = _MidiTrack("CelestaSparkle")   # Ch 4 (Celesta / Glocken / Electric Rhodes-free Bell)
    trk_solo = _MidiTrack("CounterMelody")       # Ch 5 (Solo Cello / Flute / Solo Violin)
    trk_drums = _MidiTrack("StudioPercussion")   # Ch 9

    # Channel setup: (program, volume, pan, reverb, chorus)
    if style == "ballad":
        setup = {
            0: (48, 86, 44, 82, 32),   # String Ensemble 1 (warm left-center)
            1: (89, 64, 84, 90, 44),   # Warm Pad (right-center atmospheric bed)
            2: (33, 98, 64, 24, 0),    # Electric Finger Bass (dead center, solid)
            3: (25, 76, 94, 58, 18),   # Acoustic Steel Guitar (crisp right fingerpicking)
            4: (11, 52, 34, 76, 20),   # Vibraphone soft shimmer on chorus downbeats
            5: (42, 74, 38, 72, 16),   # Solo Cello lyrical counter-melody (left)
            9: (0,  90, 64, 38, 0),    # Studio Ballad Drums
        }
    elif style == "ost_newage":
        setup = {
            0: (48, 88, 42, 88, 30),   # String Ensemble 1 (lush orchestral strings)
            1: (49, 76, 86, 92, 34),   # Slow Strings (soaring high octave layer in chorus)
            2: (42, 92, 58, 64, 12),   # Warm Cello bass foundation
            3: (46, 82, 90, 76, 16),   # Orchestral Harp flowing 8th-note arpeggios
            4: (8,  58, 30, 84, 20),   # Celesta crystalline raindrop sparkles
            5: (73, 66, 36, 82, 14),   # Warm Concert Flute answering counter-melody
            9: (0,  72, 64, 48, 0),    # Subtle Cinematic Percussion (brush/triangle/soft kick)
        }
    elif style == "jazz_chanson":
        setup = {
            0: (49, 72, 44, 72, 22),   # Slow Strings
            1: (89, 54, 84, 78, 28),   # Warm Pad
            2: (32, 102, 64, 22, 0),   # Acoustic Upright Bass (walking!)
            3: (24, 78, 92, 50, 12),   # Nylon Guitar comping & arpeggios
            4: (11, 56, 32, 68, 18),   # Vibraphone jazz color chords
            5: (42, 68, 40, 64, 10),   # Solo Cello / Warm counter-line
            9: (0,  84, 64, 32, 0),    # Jazz Ride + Cross-stick + Brush
        }
    else:  # classical_etude
        setup = {
            0: (48, 82, 42, 82, 18),   # String Ensemble 1
            1: (41, 70, 84, 76, 12),   # Viola inner voice
            2: (42, 92, 60, 64, 8),    # Cello bass
            3: (45, 72, 88, 56, 0),    # Pizzicato Strings rhythmic pluck
            4: (46, 56, 32, 74, 10),   # Harp subtle arpeggio
            5: (40, 66, 38, 72, 12),   # Solo Violin gentle counter-voice
            9: (0,  70, 64, 22, 0),    # Woodblock count-in only
        }

    trks = {0: trk_strings, 1: trk_pad, 2: trk_bass, 3: trk_arp, 4: trk_sparkle, 5: trk_solo, 9: trk_drums}
    for ch, (prog, vol, pan, rev, cho) in setup.items():
        if ch != 9:
            trks[ch].program_change(0, ch, prog)
        trks[ch].control_change(0, ch, 7, vol)
        trks[ch].control_change(0, ch, 10, pan)
        trks[ch].control_change(0, ch, 91, rev)
        trks[ch].control_change(0, ch, 93, cho)
        trks[ch].control_change(0, ch, 11, 112)

    # 1. Crisp 1-bar Woodblock Count-in
    if count_in_bars > 0:
        beats_in_ci = int(round(default_beats))
        for bar_i in range(count_in_bars):
            for b in range(beats_in_ci):
                tick = int(round((bar_i * default_beats + b) * TICKS_PER_BEAT))
                trk_drums.note(tick, 140, 9, 76 if b == 0 else 77, 104 if b == 0 else 78)

    # 2. Measure-by-measure Rich Studio Arrangement
    cur_beat = count_in_beats
    prev_voicing: list[int] | None = None
    prev_root_pc: int | None = None
    chords_log: list[dict[str, Any]] = []

    for m_idx, measure in enumerate(measures):
        m_beats = float(measure.get("beats", default_beats))
        m_tick = int(round(cur_beat * TICKS_PER_BEAT))
        energy = energies[m_idx] if m_idx < len(energies) else 0.5
        prog_frac = m_idx / max(1, n_measures - 1)
        is_last = (m_idx == n_measures - 1)

        # Pickup bar (tacet orchestra, soft guiding click on beats 1..before pickup)
        if m_idx == 0 and pickup_first_bar:
            rh_evs = measure.get("rh", [])
            first_rh_b = min(float(ev.get("beat", 0.0)) for ev in rh_evs)
            for b in range(int(min(round(m_beats), math.floor(first_rh_b)))):
                trk_drums.note(m_tick + b * TICKS_PER_BEAT, 100, 9, 77, 56 if b == 0 else 44)
            chords_log.append({"measure": 1, "root_pc": -1})
            cur_beat += m_beats
            continue

        # Musical Section Arc (Intro -> Verse/A1 -> Build/A2 -> Chorus/Climax -> Outro)
        if is_last:
            section = "final"
        elif m_idx < 4 and n_measures >= 16:
            section = "intro"
        elif m_idx >= n_measures - 4 and n_measures >= 20:
            section = "outro"
        elif energy >= 0.50 or (0.42 <= prog_frac <= 0.85 and energy >= 0.36):
            section = "chorus"
        elif m_idx >= 8:
            section = "verse_rich"
        else:
            section = "verse_soft"

        dyn = {
            "intro": 0.68 + 0.05 * min(3, m_idx),
            "verse_soft": 0.78,
            "verse_rich": 0.88,
            "chorus": 0.94 + 0.14 * energy,
            "outro": 0.72,
            "final": 0.76,
        }[section]

        segments = all_segments[m_idx]
        if not segments:
            cur_beat += m_beats
            continue

        # Lookahead for next measure's bass root (for smooth walking/passing bass!)
        next_bass_pc = segments[0][2][1]
        if m_idx + 1 < n_measures and all_segments[m_idx + 1]:
            next_bass_pc = all_segments[m_idx + 1][0][2][1]

        first_root = segments[0][2][0]
        is_key_mod = (
            m_idx > 6
            and not is_last
            and prev_root_pc is not None
            and (first_root - prev_root_pc) % 12 == 1
            and m_idx >= 16
        )
        is_phrase_start = (m_idx % 8 == 0 and m_idx > 0) or is_key_mod or (m_idx in (16, 28, 45) and n_measures >= 60)
        is_phrase_end = ((m_idx + 1) % 8 == 0 and m_idx < n_measures - 2) or (m_idx + 1 in (16, 28, 45) and n_measures >= 60)

        for seg_idx, (seg_start, seg_dur, chord) in enumerate(segments):
            root_pc, bass_pc, intervals = chord
            voicing = _voice_lead_pad(root_pc, intervals, prev_voicing, lo=52, hi=69)
            bass_m = _bass_midi_for_pc(bass_pc, lo=33, hi=48)
            arp_ladder = _build_arpeggio_pitches(root_pc, intervals, lo=48)

            # Determine next segment's bass for passing tone
            if seg_idx + 1 < len(segments):
                seg_next_bass = _bass_midi_for_pc(segments[seg_idx + 1][2][1], lo=33, hi=48)
            else:
                seg_next_bass = _bass_midi_for_pc(next_bass_pc, lo=33, hi=48)

            seg_tick = int(round((cur_beat + seg_start) * TICKS_PER_BEAT))
            seg_ticks = max(120, int(round(seg_dur * TICKS_PER_BEAT)) - 14)
            if is_last:
                seg_ticks = int(round((seg_dur + 1.8) * TICKS_PER_BEAT))

            # --- CH 0: Lush Orchestral Strings with live CC11 Breathing Swell ---
            str_vel = int(round(62 * dyn))
            trk_strings.expression_swell(seg_tick, seg_ticks, 0, lo=84, peak=120 if section == "chorus" else 110)
            for idx_v, p in enumerate(voicing):
                trk_strings.note(seg_tick, seg_ticks, 0, p, str_vel + (5 if idx_v == len(voicing) - 1 else 0))
            # Add lush add9 upper shimmer voice in Chorus / Rich Verse!
            if section in ("chorus", "verse_rich") and intervals[1] in (3, 4):
                add9 = voicing[0] + 14 if (voicing[0] + 14) <= 76 else voicing[0] + 2
                if add9 not in voicing:
                    trk_strings.note(seg_tick, seg_ticks, 0, add9, max(36, str_vel - 10))

            # --- CH 1: Warm Pad / Soaring High Strings Layer ---
            pad_vel = int(round(52 * dyn))
            trk_pad.expression_swell(seg_tick, seg_ticks, 1, lo=80, peak=118 if section == "chorus" else 104)
            pad_root = 48 + root_pc
            if pad_root > 59:
                pad_root -= 12
            trk_pad.note(seg_tick, seg_ticks, 1, pad_root, pad_vel)
            trk_pad.note(seg_tick, seg_ticks, 1, pad_root + 7, max(32, pad_vel - 4))
            # Soaring octave violin halo in Chorus!
            if section == "chorus":
                high_note = voicing[-1] + 12
                if high_note <= 84:
                    trk_pad.note(seg_tick, seg_ticks, 1, high_note, int(round(54 * dyn)))

            # --- CH 2: Melodic Bass with Smooth Passing/Approach Tones ---
            bass_vel = int(round(82 * dyn))
            if is_last:
                trk_bass.note(seg_tick, seg_ticks, 2, bass_m, bass_vel)
            elif seg_dur >= 3.5:
                fifth_b = bass_m + 7 if bass_m + 7 <= 52 else bass_m - 5
                pass_b = _approach_note(bass_m, seg_next_bass)
                if style == "ballad":
                    if section in ("chorus", "verse_rich"):
                        # Syncopated studio ballad bass: 1 (dotted), 2.5 (5th), 3 (root), 4.5 (approach into next bar!)
                        trk_bass.note(seg_tick, int(1.85 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                        trk_bass.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(0.85 * TICKS_PER_BEAT), 2, fifth_b, int(bass_vel * 0.78))
                        trk_bass.note(seg_tick + int(3.0 * TICKS_PER_BEAT), int(0.45 * TICKS_PER_BEAT), 2, bass_m, int(bass_vel * 0.84))
                        trk_bass.note(seg_tick + int(3.5 * TICKS_PER_BEAT), int(0.46 * TICKS_PER_BEAT), 2, pass_b, int(bass_vel * 0.76))
                    else:
                        trk_bass.note(seg_tick, int(1.9 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                        trk_bass.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.4 * TICKS_PER_BEAT), 2, bass_m, int(bass_vel * 0.80))
                        if seg_next_bass != bass_m:
                            trk_bass.note(seg_tick + int(3.5 * TICKS_PER_BEAT), int(0.45 * TICKS_PER_BEAT), 2, pass_b, int(bass_vel * 0.72))
                elif style == "ost_newage":
                    # Warm Cello bass: resonant root on beat 1 + lyrical 5th swell on beat 3 + passing tone on beat 4
                    trk_bass.note(seg_tick, int(1.95 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                    if section in ("chorus", "verse_rich"):
                        trk_bass.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.2 * TICKS_PER_BEAT), 2, fifth_b, int(bass_vel * 0.82))
                        trk_bass.note(seg_tick + int(3.25 * TICKS_PER_BEAT), int(0.7 * TICKS_PER_BEAT), 2, pass_b, int(bass_vel * 0.74))
                    else:
                        trk_bass.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.9 * TICKS_PER_BEAT), 2, fifth_b, int(bass_vel * 0.74))
                elif style == "jazz_chanson":
                    # Classic 4-beat walking upright bass!
                    third_b = bass_m + intervals[1]
                    trk_bass.note(seg_tick, int(0.92 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                    trk_bass.note(seg_tick + TICKS_PER_BEAT, int(0.92 * TICKS_PER_BEAT), 2, third_b, int(bass_vel * 0.84))
                    trk_bass.note(seg_tick + 2 * TICKS_PER_BEAT, int(0.92 * TICKS_PER_BEAT), 2, fifth_b, int(bass_vel * 0.88))
                    trk_bass.note(seg_tick + 3 * TICKS_PER_BEAT, int(0.92 * TICKS_PER_BEAT), 2, pass_b, int(bass_vel * 0.82))
                else:
                    trk_bass.note(seg_tick, int(1.95 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                    trk_bass.note(seg_tick + 2 * TICKS_PER_BEAT, int(1.9 * TICKS_PER_BEAT), 2, fifth_b, int(bass_vel * 0.80))
            else:
                # Half-bar chord change
                trk_bass.note(seg_tick, int(seg_dur * 0.72 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                if seg_dur >= 1.8:
                    pass_b = _approach_note(bass_m, seg_next_bass)
                    trk_bass.note(seg_tick + int(1.5 * TICKS_PER_BEAT), int(0.45 * TICKS_PER_BEAT), 2, pass_b, int(bass_vel * 0.74))

            # --- CH 3: Flowing 8th-Note Fingerpicked Guitar / Orchestral Harp Arpeggios ---
            if is_last:
                # Lush slow rolled arpeggio up to the 10th on the final chord!
                for r_i, ap in enumerate(arp_ladder[:5]):
                    trk_arp.note(seg_tick + r_i * 55, int(seg_ticks - r_i * 40), 3, ap, int(round((66 - r_i * 3) * dyn)))
            else:
                n_eighths = max(2, int(round(seg_dur * 2)))
                if style == "ost_newage":
                    # Shimmering Yiruma/Ghibli harp pattern: R - 5 - 8 - 9 - 10 - 8 - 5 - 9
                    pat = [0, 1, 2, 5, 3, 2, 1, 5]
                    vels = [68, 52, 58, 62, 66, 54, 48, 56]
                elif style == "ballad":
                    # Warm studio acoustic guitar fingerpicking: R - 5 - 8 - 3 - 5 - 8 - 5 - 3
                    pat = [0, 1, 2, 3, 1, 2, 4, 3]
                    vels = [66, 48, 56, 62, 46, 58, 52, 48]
                elif style == "jazz_chanson":
                    pat = [0, 2, 3, 1, 2, 3, 5, 2]
                    vels = [64, 48, 58, 46, 54, 58, 50, 44]
                else:
                    pat = [0, 1, 2, 3, 2, 1, 2, 3]
                    vels = [60, 46, 52, 56, 48, 44, 50, 46]

                # In intro, play sparser half-speed arpeggio; from verse onward play full flowing 8ths!
                step_stride = 2 if (section == "intro" and style == "ballad") else 1
                for e_i in range(0, n_eighths, step_stride):
                    p_note = arp_ladder[pat[e_i % len(pat)]]
                    v_note = int(round(vels[e_i % len(vels)] * dyn))
                    # Subtle human micro-timing (0..7 ticks) + overlapping sustain for harp/guitar warmth
                    jitter = (e_i * 3) % 7
                    n_tick = seg_tick + e_i * (TICKS_PER_BEAT // 2) + jitter
                    n_dur = int(TICKS_PER_BEAT * (1.35 if style == "ost_newage" else 0.95))
                    trk_arp.note(n_tick, n_dur, 3, p_note, v_note)

                # On phrase ends in ost_newage, add a delicate harp glissando flourish on beat 4!
                if style == "ost_newage" and is_phrase_end and seg_idx == len(segments) - 1 and seg_dur >= 3.5:
                    gliss_tick = seg_tick + int(3.0 * TICKS_PER_BEAT)
                    for g_i, gp in enumerate([arp_ladder[1], arp_ladder[2], arp_ladder[5], arp_ladder[3], arp_ladder[4]]):
                        trk_arp.note(gliss_tick + g_i * 75, int(1.4 * TICKS_PER_BEAT), 3, gp, int(round((50 + g_i * 4) * dyn)))

            # --- CH 4: Delicate Celesta / Vibraphone Sparkles (Chorus & Phrase Downbeats) ---
            if not is_last and section in ("chorus", "verse_rich"):
                if is_phrase_start or (section == "chorus" and m_idx % 2 == 0 and seg_idx == 0):
                    sp_top = voicing[-1] + 12
                    if sp_top <= 86:
                        sp_vel = int(round(48 * dyn))
                        trk_sparkle.note(seg_tick, int(1.6 * TICKS_PER_BEAT), 4, sp_top, sp_vel)
                        if seg_dur >= 3.5 and section == "chorus":
                            sp_2 = arp_ladder[5] + 12
                            if sp_2 <= 88:
                                trk_sparkle.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.4 * TICKS_PER_BEAT), 4, sp_2, int(sp_vel * 0.85))

            # --- CH 5: Lyrical Answering Counter-Melody (Solo Cello / Flute) ---
            # Weave a gentle 2-3 note singing line in Chorus / Rich Verse without clashing with RH!
            if not is_last and section in ("chorus", "verse_rich") and seg_idx == 0 and seg_dur >= 3.5:
                # Choose register: Solo Cello (C3-G4, MIDI 48-67) for ballad; Flute (C5-G5, MIDI 72-79) for ost_newage
                if style == "ost_newage":
                    c_base = 72 + root_pc
                    if c_base > 79:
                        c_base -= 12
                    c_third = c_base + intervals[1]
                    c_fifth = c_base + intervals[2]
                    if c_fifth > 84:
                        c_fifth -= 12
                else:
                    c_base = 48 + root_pc
                    if c_base < 48:
                        c_base += 12
                    c_third = c_base + intervals[1]
                    c_fifth = c_base + intervals[2]

                # Play on alternate bars or high-energy bars so counter-melody breathes naturally
                if m_idx % 2 == 1 or is_phrase_start:
                    cm_vel = int(round(62 * dyn))
                    trk_solo.expression_swell(seg_tick + TICKS_PER_BEAT, int(2.8 * TICKS_PER_BEAT), 5, lo=84, peak=118)
                    if m_idx % 4 == 1:
                        # Singing ascending answer on beats 2 -> 3 -> 4
                        trk_solo.note(seg_tick + int(1.0 * TICKS_PER_BEAT), int(0.95 * TICKS_PER_BEAT), 5, c_third, cm_vel)
                        trk_solo.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.45 * TICKS_PER_BEAT), 5, c_fifth, int(cm_vel * 1.06))
                        trk_solo.note(seg_tick + int(3.5 * TICKS_PER_BEAT), int(0.45 * TICKS_PER_BEAT), 5, c_third, int(cm_vel * 0.86))
                    else:
                        # Tender descending sigh on beats 2 -> 3.5
                        trk_solo.note(seg_tick + int(1.5 * TICKS_PER_BEAT), int(1.45 * TICKS_PER_BEAT), 5, c_fifth, cm_vel)
                        trk_solo.note(seg_tick + int(3.0 * TICKS_PER_BEAT), int(0.95 * TICKS_PER_BEAT), 5, c_third, int(cm_vel * 0.90))

            prev_voicing = voicing

        prev_root_pc = first_root

        # --- CH 9: Expressive Studio Percussion with Real Section Arcs & Fills ---
        if style == "ballad":
            if is_last:
                trk_drums.note(m_tick, 240, 9, 36, 62)
                trk_drums.note(m_tick, 600, 9, 49, 54)
            elif section == "intro" or section == "outro":
                for b in range(int(round(m_beats))):
                    bt = m_tick + b * TICKS_PER_BEAT
                    trk_drums.note(bt, 90, 9, 70, 46 if b == 0 else 34)  # Shaker
                    if b in (1, 3) and section == "intro" and m_idx >= 2:
                        trk_drums.note(bt, 100, 9, 54, 34)  # Soft Tambourine
                    if b == 0 and section == "intro" and m_idx >= 2:
                        trk_drums.note(bt, 160, 9, 36, 48)  # Warm kick entry
            else:
                if is_phrase_start:
                    trk_drums.note(m_tick, 520, 9, 49, 64 if section == "chorus" else 52)  # Crash

                if abs(m_beats - 3.0) < 0.2:
                    trk_drums.note(m_tick, 180, 9, 36, int(74 * dyn))
                    trk_drums.note(m_tick + TICKS_PER_BEAT, 140, 9, 37, int(56 * dyn))
                    trk_drums.note(m_tick + 2 * TICKS_PER_BEAT, 140, 9, 37, int(48 * dyn))
                    for sub in range(6):
                        trk_drums.note(m_tick + sub * (TICKS_PER_BEAT // 2), 80, 9, 42, int((46 if sub % 2 == 0 else 30) * dyn))
                else:
                    # 4/4 Studio Ballad Groove
                    trk_drums.note(m_tick, 180, 9, 36, int(78 * dyn))  # Beat 1 Kick
                    if section == "chorus":
                        # Real warm Acoustic Snare (38) + subtle Cross-stick (37) + Tambourine (54) on 2 & 4
                        trk_drums.note(m_tick + 1 * TICKS_PER_BEAT, 140, 9, 38, int(68 * dyn))
                        trk_drums.note(m_tick + 1 * TICKS_PER_BEAT, 120, 9, 54, int(44 * dyn))
                        trk_drums.note(m_tick + int(2.5 * TICKS_PER_BEAT), 150, 9, 36, int(60 * dyn))
                        trk_drums.note(m_tick + 3 * TICKS_PER_BEAT, 140, 9, 38, int(72 * dyn))
                        trk_drums.note(m_tick + 3 * TICKS_PER_BEAT, 120, 9, 54, int(46 * dyn))
                        # Ride cymbal on chorus for rich studio shimmer
                        for sub in range(8):
                            st = m_tick + sub * (TICKS_PER_BEAT // 2)
                            cym = 51 if sub % 2 == 0 else 42
                            trk_drums.note(st, 110, 9, cym, int((52 if sub % 2 == 0 else 34) * dyn))
                    else:
                        # Verse: tight Cross-stick (37) + Kick on 1 & 2.5/3 + accented 8th Hi-Hat
                        trk_drums.note(m_tick + 1 * TICKS_PER_BEAT, 140, 9, 37, int(62 * dyn))
                        trk_drums.note(m_tick + int(2.5 * TICKS_PER_BEAT), 150, 9, 36, int(54 * dyn))
                        trk_drums.note(m_tick + 3 * TICKS_PER_BEAT, 140, 9, 37, int(64 * dyn))
                        for sub in range(8):
                            st = m_tick + sub * (TICKS_PER_BEAT // 2)
                            hh = 46 if (sub == 7 and m_idx % 4 == 3) else 42  # Subtle open-HH lift every 4 bars!
                            trk_drums.note(st, 90, 9, hh, int((48 if sub % 2 == 0 else 32) * dyn))

                    # Expressive 8-bar Tom Fill leading into the next phrase!
                    if is_phrase_end and m_beats >= 3.9:
                        fill_toms = [(3.0, 50, 58), (3.25, 47, 62), (3.5, 45, 66), (3.75, 43, 72)]
                        for fb, fp, fv in fill_toms:
                            trk_drums.note(m_tick + int(fb * TICKS_PER_BEAT), 120, 9, fp, int(fv * dyn))

        elif style == "ost_newage":
            if is_last:
                trk_drums.note(m_tick, 500, 9, 81, 44)  # Crystalline Open Triangle on final bar
            elif section == "chorus":
                # Lush cinematic pulse: soft warm kick on 1, delicate shaker 8ths, crystalline triangle on phrase downbeats
                trk_drums.note(m_tick, 200, 9, 36, int(52 * dyn))
                if is_phrase_start:
                    trk_drums.note(m_tick, 500, 9, 81, int(48 * dyn))  # Open Triangle sparkle
                    trk_drums.note(m_tick, 550, 9, 49, int(42 * dyn))  # Very soft suspended crash
                trk_drums.note(m_tick + 2 * TICKS_PER_BEAT, 140, 9, 37, int(36 * dyn))  # Whisper cross-stick on 3
                for sub in range(int(round(m_beats * 2))):
                    st = m_tick + sub * (TICKS_PER_BEAT // 2)
                    trk_drums.note(st, 80, 9, 70, int((38 if sub % 2 == 0 else 24) * dyn))
            elif section == "verse_rich":
                for b in range(int(round(m_beats))):
                    trk_drums.note(m_tick + b * TICKS_PER_BEAT, 90, 9, 70, int((36 if b == 0 else 24) * dyn))

        elif style == "jazz_chanson" and not is_last:
            for b in range(int(round(m_beats))):
                bt = m_tick + b * TICKS_PER_BEAT
                trk_drums.note(bt, 120, 9, 51, int((56 if b % 2 == 0 else 44) * dyn))
                if b in (1, 3):
                    trk_drums.note(bt, 100, 9, 37, int(46 * dyn))
                    trk_drums.note(bt, 90, 9, 44, int(40 * dyn))  # Pedal Hi-Hat chick on 2 & 4!

        chords_log.append({"measure": m_idx + 1, "root_pc": first_root})
        cur_beat += m_beats

    _write_midi_file(
        midi_path,
        bpm=bpm,
        ts_num=ts_num,
        ts_den=ts_den,
        tracks=[trk_strings, trk_pad, trk_bass, trk_arp, trk_sparkle, trk_solo, trk_drums],
    )
    return cur_beat, count_in_beats, chords_log


def _build_note_events(
    score: dict[str, Any],
    tempo_ratio: float,
    lead_in_s: float,
) -> list[dict[str, Any]]:
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm
    ts_beats = int(score.get("time_signature", "4/4").split("/")[0])
    default_beats = float(score.get("beats_per_measure", ts_beats))
    measures = score["measures"]

    events: list[dict[str, Any]] = []
    acc_beats = 0.0
    for m_idx, measure in enumerate(measures):
        m_beats = float(measure.get("beats", default_beats))
        for hand in ("rh", "lh"):
            for ev in measure.get(hand, []):
                beat = float(ev.get("beat", 0.0))
                dur = float(ev.get("dur", 1.0))
                start_s = lead_in_s + (acc_beats + beat) * sec_per_beat
                dur_s = dur * sec_per_beat
                for n in ev.get("notes", []):
                    try:
                        midi = note_to_midi(n)
                    except ValueError:
                        continue
                    events.append(
                        {
                            "midi": midi,
                            "start_s": start_s,
                            "end_s": start_s + max(0.06, dur_s * 0.96),
                            "hand": hand,
                            "measure_idx": m_idx,
                            "beat": beat,
                        }
                    )
        acc_beats += m_beats
    return events


def render_backing_audio(
    score: dict[str, Any],
    output_wav: Path,
    tempo_ratio: float = 1.0,
    style: str = "auto",
    count_in_bars: int = 1,
    tail_s: float = 2.6,
) -> tuple[float, list[dict[str, Any]], float, str]:
    """Synthesize a rich studio-mastered 48kHz stereo backing track (zero piano) via FluidSynth + FFmpeg EQ/loudnorm."""
    if not SOUNDFONT_PATH.exists():
        raise FileNotFoundError(f"SoundFont not found: {SOUNDFONT_PATH}")

    style_used = detect_backing_style(score) if style == "auto" else style
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm

    with tempfile.TemporaryDirectory(prefix="piano_backing_v2_") as tmp:
        tmp_dir = Path(tmp)
        mid_path = tmp_dir / "backing.mid"
        raw_wav = tmp_dir / "raw_backing.wav"

        total_beats, count_in_beats, _ = _build_backing_midi(
            score=score,
            midi_path=mid_path,
            bpm=bpm,
            style=style_used,
            count_in_bars=count_in_bars,
        )
        count_in_s = count_in_beats * sec_per_beat
        total_duration_s = total_beats * sec_per_beat + tail_s

        # 1. FluidSynth render with built-in hall reverb & lush stereo chorus
        fs_cmd = [
            "fluidsynth",
            "-ni",
            "-g", "0.85",
            "-R", "1",
            "-C", "1",
            "-r", str(SAMPLE_RATE),
            "-F", str(raw_wav),
            str(SOUNDFONT_PATH),
            str(mid_path),
        ]
        subprocess.run(fs_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # 2. Studio Mastering Chain via FFmpeg:
        #    - Warm low foundation (+2.0 dB @ 90 Hz)
        #    - "Piano pocket" low-mid scoop (-2.0 dB @ 450 Hz) so real piano sits cleanly on top
        #    - Silky studio air (+2.5 dB @ 8500 Hz)
        #    - Enveloping stereo width (extrastereo=1.22)
        #    - Exact duration trim/pad + gentle 1.6s fade-out + broadcast loudnorm (-15.5 LUFS, -1.5 dBTP)
        fade_start = max(0.0, total_duration_s - 1.6)
        af = (
            f"apad=whole_dur={total_duration_s:.4f},"
            f"atrim=0:{total_duration_s:.4f},"
            f"equalizer=f=90:t=q:w=1.2:g=2.0,"
            f"equalizer=f=450:t=q:w=1.4:g=-2.0,"
            f"equalizer=f=8500:t=q:w=1.0:g=2.5,"
            f"extrastereo=m=1.22,"
            f"afade=t=out:st={fade_start:.4f}:d=1.6,"
            f"loudnorm=I=-15.5:TP=-1.5:LRA=9"
        )
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        ff_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_wav),
            "-af", af,
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-c:a", "pcm_s16le",
            str(output_wav),
        ]
        subprocess.run(ff_cmd, check=True)

    events = _build_note_events(score, tempo_ratio=tempo_ratio, lead_in_s=count_in_s)
    return total_duration_s, events, count_in_s, style_used
