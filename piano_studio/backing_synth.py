"""Multi-instrument Play-Along Backing Track synthesizer (FluidSynth + FluidR3_GM, zero piano).

Generates studio-style accompaniment tracks (Strings, Warm Pad, Bass, subtle Acoustic Guitar,
and genre-matched soft percussion) with a 1-bar count-in click so pianists can play along
with the split-screen sheet music and keyboard.
"""

from __future__ import annotations

import math
import re
import struct
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

from audio_synth import NOTE_OFFSETS, SAMPLE_RATE, note_to_midi

SOUNDFONT_PATH = Path("/usr/share/sounds/sf2/FluidR3_GM.sf2")
TICKS_PER_BEAT = 480

# Chord quality templates (semitone intervals from root)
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
# Lightweight Pure-Python Standard MIDI File (Type 1) Writer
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
        # End of track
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
# Harmonic Extraction & Smooth Voice-Leading
# ---------------------------------------------------------------------------


def _parse_chord_symbol(symbol: str) -> tuple[int, int, tuple[int, ...]] | None:
    """Parse chord string like 'F#m', 'Cmaj7', 'G/B', 'Bb7' -> (root_pc, bass_pc, intervals)."""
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
    elif qual.startswith("maj7") or qual.startswith("m7") and False:
        intervals = CHORD_TEMPLATES["maj7"]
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
    """Infer (root_pc, bass_pc, intervals) from weighted LH + RH pitches."""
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

    # Determine bass pitch class: prefer lowest note on earliest LH beat
    if lh_midis:
        min_b = min(x[0] for x in lh_midis)
        early_lh = [x[1] for x in lh_midis if x[0] <= min_b + 0.25]
        bass_midi = min(early_lh)
        bass_pc = bass_midi % 12
    else:
        bass_pc = min(x[1] for x in rh_midis) % 12

    # Build weighted pitch-class histogram
    weights = [0.0] * 12
    for b, m, d in lh_midis:
        w = (2.8 if b <= 0.5 else 2.2) * max(0.5, min(2.0, d))
        weights[m % 12] += w
    for b, m, d in rh_midis:
        w = 1.0 * max(0.4, min(2.0, d))
        weights[m % 12] += w

    # Score candidate triads anchored on bass_pc (primary) and inversions (slight penalty)
    best_score = -1e9
    best_chord = (bass_pc, bass_pc, CHORD_TEMPLATES["maj"])

    candidate_quals = ("maj", "min", "sus4", "sus2", "dim")
    for root_pc in range(12):
        for q in candidate_quals:
            ivs = CHORD_TEMPLATES[q]
            chord_pcs = {(root_pc + iv) % 12 for iv in ivs}
            if bass_pc not in chord_pcs:
                continue
            in_sum = sum(weights[pc] for pc in chord_pcs)
            out_sum = sum(weights[pc] for pc in range(12) if pc not in chord_pcs)
            # Strongly favor root position (bass == root) and triad clarity
            root_bonus = 2.6 if root_pc == bass_pc else -1.4
            qual_bonus = 0.5 if q in ("maj", "min") else -0.35
            # Slight preference if third is actually present; on open-5th bars inherit previous chord quality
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
    """Return list of (start_beat_in_measure, dur_beats, chord_tuple) for one measure."""
    parsed = _parse_chord_symbol(measure.get("chord", ""))
    if parsed is not None:
        return [(0.0, m_beats, parsed)]

    lh = measure.get("lh", [])
    rh = measure.get("rh", [])

    # For 4/4 measures, check if LH changes bass root clearly at beat 2.0
    if m_beats >= 3.9 and lh:
        lh_first = [ev for ev in lh if float(ev.get("beat", 0.0)) < 2.0]
        lh_second = [ev for ev in lh if float(ev.get("beat", 0.0)) >= 2.0]
        if lh_first and lh_second:
            b1_start = min(float(ev["beat"]) for ev in lh_first)
            b2_start = min(float(ev["beat"]) for ev in lh_second)
            if abs(b2_start - 2.0) <= 0.1:
                low1 = min(note_to_midi(n) for ev in lh_first if float(ev["beat"]) <= b1_start + 0.1 for n in ev.get("notes", []))
                low2 = min(note_to_midi(n) for ev in lh_second if float(ev["beat"]) <= b2_start + 0.1 for n in ev.get("notes", []))
                # Only split if low2 is genuinely a new bass root (not just octave/5th arpeggio of low1)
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
    lo: int = 53,
    hi: int = 69,
) -> list[int]:
    """Choose a smooth 3-note close voicing in [lo, hi] with minimal motion from prev_voicing."""
    pcs = [(root_pc + iv) % 12 for iv in intervals[:3]]
    candidates: list[list[int]] = []
    # Build all close-position voicings in range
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

    return min(
        candidates,
        key=lambda v: sum(abs(a - b) for a, b in zip(v, prev_voicing)),
    )


def _bass_midi_for_pc(pc: int, lo: int = 33, hi: int = 49) -> int:
    """Place bass pitch class cleanly in warm acoustic/electric bass register (A1-C#3)."""
    m = 36 + pc
    while m < lo:
        m += 12
    while m > hi:
        m -= 12
    return m


# ---------------------------------------------------------------------------
# Style Detection & Multi-Instrument Arrangement
# ---------------------------------------------------------------------------


def detect_backing_style(score: dict[str, Any]) -> str:
    """Auto-select a genre-matched backing arrangement preset from score metadata."""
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
    """Compute smoothed normalized energy [0.0..1.0] per measure from note density & pitch height."""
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
        pitch_boost = max(0.0, (max_rh - 64) / 20.0)
        raw.append(n_rh * 0.7 + n_lh * 0.5 + pitch_boost * 2.5)

    if not raw:
        return []
    lo_e = min(raw)
    hi_e = max(raw)
    span = max(1e-6, hi_e - lo_e)
    norm = [(x - lo_e) / span for x in raw]
    # 3-bar smoothing so dynamics breathe naturally without jitter
    smoothed: list[float] = []
    for i in range(len(norm)):
        w0 = norm[max(0, i - 1)]
        w1 = norm[i]
        w2 = norm[min(len(norm) - 1, i + 1)]
        smoothed.append(0.25 * w0 + 0.50 * w1 + 0.25 * w2)
    return smoothed


def _build_backing_midi(
    score: dict[str, Any],
    midi_path: Path,
    bpm: float,
    style: str,
    count_in_bars: int,
) -> tuple[float, float, list[dict[str, Any]]]:
    """Create the multi-instrument GM MIDI file and return (total_beats, count_in_beats, chords_log)."""
    ts_str = score.get("time_signature", "4/4")
    ts_parts = ts_str.split("/")
    ts_num = int(ts_parts[0])
    ts_den = int(ts_parts[1]) if len(ts_parts) > 1 else 4
    default_beats = float(score.get("beats_per_measure", ts_num))
    measures = score["measures"]
    n_measures = len(measures)
    count_in_beats = float(count_in_bars) * default_beats

    energies = _compute_measure_energies(score)

    # Tracks
    trk_strings = _MidiTrack("Strings")
    trk_pad = _MidiTrack("WarmPad")
    trk_bass = _MidiTrack("Bass")
    trk_guitar = _MidiTrack("AcousticTexture")
    trk_drums = _MidiTrack("Percussion")

    # Configure GM instruments & stereo mix per style (NO PIANO ON ANY CHANNEL!)
    if style == "ballad":
        trk_strings.program_change(0, 0, 48)   # String Ensemble 1
        trk_pad.program_change(0, 1, 89)       # Warm Pad
        trk_bass.program_change(0, 2, 33)      # Electric Bass (Finger)
        trk_guitar.program_change(0, 3, 25)    # Acoustic Guitar (Steel)
        mix = {0: (84, 50, 76, 26), 1: (64, 78, 86, 40), 2: (94, 64, 24, 0), 3: (58, 92, 54, 16), 9: (86, 64, 34, 0)}
    elif style == "ost_newage":
        trk_strings.program_change(0, 0, 48)   # String Ensemble 1
        trk_pad.program_change(0, 1, 49)       # String Ensemble 2 (Slow)
        trk_bass.program_change(0, 2, 42)      # Cello
        trk_guitar.program_change(0, 3, 46)    # Orchestral Harp
        mix = {0: (84, 48, 82, 24), 1: (68, 80, 88, 30), 2: (88, 60, 56, 0), 3: (64, 88, 72, 12), 9: (68, 64, 26, 0)}
    elif style == "jazz_chanson":
        trk_strings.program_change(0, 0, 49)   # Slow Strings
        trk_pad.program_change(0, 1, 89)       # Warm Pad
        trk_bass.program_change(0, 2, 32)      # Acoustic Upright Bass
        trk_guitar.program_change(0, 3, 24)    # Acoustic Guitar (Nylon)
        mix = {0: (68, 48, 68, 20), 1: (54, 80, 78, 30), 2: (98, 64, 20, 0), 3: (66, 86, 44, 10), 9: (80, 64, 30, 0)}
    else:  # classical_etude
        trk_strings.program_change(0, 0, 48)   # String Ensemble 1
        trk_pad.program_change(0, 1, 41)       # Viola
        trk_bass.program_change(0, 2, 42)      # Cello
        trk_guitar.program_change(0, 3, 45)    # Pizzicato Strings
        mix = {0: (78, 46, 78, 16), 1: (64, 78, 74, 12), 2: (88, 62, 58, 0), 3: (62, 86, 46, 0), 9: (72, 64, 18, 0)}

    for trk, ch in ((trk_strings, 0), (trk_pad, 1), (trk_bass, 2), (trk_guitar, 3), (trk_drums, 9)):
        vol, pan, rev, cho = mix[ch]
        trk.control_change(0, ch, 7, vol)
        trk.control_change(0, ch, 10, pan)
        trk.control_change(0, ch, 91, rev)
        trk.control_change(0, ch, 93, cho)

    # 1. Count-in clicks (Channel 9: Hi Wood Block 76 on beat 1, Low Wood Block 77 on beats 2..N)
    if count_in_bars > 0:
        beats_in_ci = int(round(default_beats))
        for bar_i in range(count_in_bars):
            for b in range(beats_in_ci):
                tick = int(round((bar_i * default_beats + b) * TICKS_PER_BEAT))
                if b == 0:
                    trk_drums.note(tick, 140, 9, 76, 100)  # Hi Wood Block (accent)
                else:
                    trk_drums.note(tick, 120, 9, 77, 76)   # Low Wood Block

    # 2. Measure-by-measure multi-instrument arrangement
    cur_beat = count_in_beats
    prev_chord: tuple[int, int, tuple[int, ...]] | None = None
    prev_voicing: list[int] | None = None
    prev_root_pc: int | None = None
    chords_log: list[dict[str, Any]] = []

    for m_idx, measure in enumerate(measures):
        m_beats = float(measure.get("beats", default_beats))
        energy = energies[m_idx] if m_idx < len(energies) else 0.5
        is_last = (m_idx == n_measures - 1)

        # Pickup bar detection (e.g. Kiss the Rain Bar 1: no chord, no LH, RH enters late on beat >= 1.5)
        if m_idx == 0 and not measure.get("chord") and not measure.get("lh"):
            rh_evs = measure.get("rh", [])
            if rh_evs and min(float(ev.get("beat", 0.0)) for ev in rh_evs) >= 1.5:
                m_tick = int(round(cur_beat * TICKS_PER_BEAT))
                for b in range(int(min(round(m_beats), math.floor(min(float(ev.get("beat", 0.0)) for ev in rh_evs))))):
                    bt = m_tick + b * TICKS_PER_BEAT
                    trk_drums.note(bt, 100, 9, 77, 54 if b == 0 else 44)
                chords_log.append({"measure": 1, "root_pc": -1})
                cur_beat += m_beats
                continue
        is_intro = (m_idx < 4 and n_measures >= 16)
        is_outro = (m_idx >= n_measures - 3 and n_measures >= 16)

        # Dynamic velocity scaling
        if is_last:
            dyn = 0.72
        elif is_intro:
            dyn = 0.62 + 0.06 * m_idx
        elif is_outro:
            dyn = 0.68
        else:
            dyn = 0.72 + 0.28 * energy

        segments = _extract_measure_segments(measure, m_beats, prev_chord)

        # Detect major section/key shift for soft crash accent (e.g. bar 29 chorus or bar 46 modulation)
        first_root = segments[0][2][0]
        is_section_lift = (
            m_idx > 4
            and not is_last
            and prev_root_pc is not None
            and (first_root - prev_root_pc) % 12 == 1
            and m_idx >= 16
        ) or (m_idx in (16, 28, 45) and n_measures >= 60)

        for seg_start, seg_dur, chord in segments:
            root_pc, bass_pc, intervals = chord
            voicing = _voice_lead_pad(root_pc, intervals, prev_voicing, lo=52, hi=68)
            bass_m = _bass_midi_for_pc(bass_pc, lo=33, hi=49)

            seg_tick = int(round((cur_beat + seg_start) * TICKS_PER_BEAT))
            # Slightly shorten by 18 ticks so repeated chords re-articulate cleanly
            seg_ticks = max(120, int(round(seg_dur * TICKS_PER_BEAT)) - 18)
            if is_last:
                seg_ticks = int(round((seg_dur + 1.4) * TICKS_PER_BEAT))

            # --- Channel 0: Lush Strings ---
            str_vel = int(round(56 * dyn))
            for idx_v, p in enumerate(voicing):
                v = str_vel + (4 if idx_v == len(voicing) - 1 else 0)
                trk_strings.note(seg_tick, seg_ticks, 0, p, v)

            # --- Channel 1: Warm Pad / Slow Strings (root + fifth in warm mid-low register) ---
            pad_vel = int(round(46 * dyn))
            pad_root = 48 + root_pc
            if pad_root < 48:
                pad_root += 12
            if pad_root > 59:
                pad_root -= 12
            trk_pad.note(seg_tick, seg_ticks, 1, pad_root, pad_vel)
            trk_pad.note(seg_tick, seg_ticks, 1, pad_root + 7, max(28, pad_vel - 4))

            # --- Channel 2: Warm Bass ---
            bass_vel = int(round(76 * dyn))
            if is_last:
                trk_bass.note(seg_tick, seg_ticks, 2, bass_m, bass_vel)
            elif style == "ballad":
                if seg_dur >= 3.5:
                    # Ballad bass pattern: beat 1 (dotted quarter/half), beat 2.5 (soft pickup in chorus), beat 3
                    if energy >= 0.55 and not is_intro:
                        trk_bass.note(seg_tick, int(2.3 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                        trk_bass.note(seg_tick + int(2.5 * TICKS_PER_BEAT), int(0.45 * TICKS_PER_BEAT), 2, bass_m + 7 if bass_m + 7 <= 52 else bass_m, int(bass_vel * 0.74))
                        trk_bass.note(seg_tick + int(3.0 * TICKS_PER_BEAT), int(0.9 * TICKS_PER_BEAT), 2, bass_m, int(bass_vel * 0.84))
                    else:
                        trk_bass.note(seg_tick, int(1.9 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                        trk_bass.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.9 * TICKS_PER_BEAT), 2, bass_m, int(bass_vel * 0.78))
                else:
                    trk_bass.note(seg_tick, seg_ticks, 2, bass_m, bass_vel)
            elif style == "jazz_chanson":
                # Two-feel or walking quarter bass
                if seg_dur >= 3.5:
                    fifth = bass_m + 7 if bass_m + 7 <= 52 else bass_m - 5
                    trk_bass.note(seg_tick, int(1.85 * TICKS_PER_BEAT), 2, bass_m, bass_vel)
                    trk_bass.note(seg_tick + int(2.0 * TICKS_PER_BEAT), int(1.85 * TICKS_PER_BEAT), 2, fifth, int(bass_vel * 0.85))
                else:
                    trk_bass.note(seg_tick, seg_ticks, 2, bass_m, bass_vel)
            else:
                trk_bass.note(seg_tick, seg_ticks, 2, bass_m, bass_vel)

            # --- Channel 3: Subtle Acoustic Guitar / Harp Texture ---
            if not is_last and not is_intro and style in ("ballad", "ost_newage", "jazz_chanson"):
                if (style == "ballad" and energy >= 0.42) or style != "ballad":
                    g_vel = int(round(44 * dyn))
                    # Soft rolled chord on beat 1 (and beat 3 if full bar)
                    roll_notes = [p for p in voicing]
                    for r_i, gp in enumerate(roll_notes):
                        trk_guitar.note(seg_tick + r_i * 22, int(min(1.8, seg_dur) * TICKS_PER_BEAT), 3, gp, max(24, g_vel - r_i * 3))
                    if seg_dur >= 3.5:
                        b3_tick = seg_tick + int(2.0 * TICKS_PER_BEAT)
                        for r_i, gp in enumerate(roll_notes):
                            trk_guitar.note(b3_tick + r_i * 22, int(1.8 * TICKS_PER_BEAT), 3, gp, max(22, int(g_vel * 0.82) - r_i * 3))

            prev_chord = chord
            prev_voicing = voicing

        prev_root_pc = first_root

        # --- Channel 9: Genre-Matched Soft Percussion ---
        m_tick = int(round(cur_beat * TICKS_PER_BEAT))
        if style == "ballad":
            if is_last:
                # Warm gentle final downbeat
                trk_drums.note(m_tick, 240, 9, 36, 56)  # Soft kick
                trk_drums.note(m_tick, 480, 9, 49, 48)  # Gentle crash tail
            elif is_intro or is_outro:
                # Soft shaker / closed hi-hat quarter pulse so pianist feels the beat cleanly
                for b in range(int(round(m_beats))):
                    bt = m_tick + int(b * TICKS_PER_BEAT)
                    trk_drums.note(bt, 90, 9, 70, 44 if b == 0 else 32)  # Maracas/Shaker
                    if b == 0 and m_idx >= 2 and not is_outro:
                        trk_drums.note(bt, 160, 9, 36, 46)  # Subtle warm kick entry
            else:
                # Full soft pop-ballad groove (4/4 or 3/4)
                if is_section_lift:
                    trk_drums.note(m_tick, 420, 9, 49, 54)  # Soft crash on section lift/modulation

                if abs(m_beats - 3.0) < 0.2:
                    # 3/4 ballad groove
                    trk_drums.note(m_tick, 180, 9, 36, int(68 * dyn))
                    trk_drums.note(m_tick + TICKS_PER_BEAT, 140, 9, 37, int(52 * dyn))
                    trk_drums.note(m_tick + 2 * TICKS_PER_BEAT, 140, 9, 37, int(46 * dyn))
                    for sub in range(6):
                        st = m_tick + sub * (TICKS_PER_BEAT // 2)
                        trk_drums.note(st, 80, 9, 42, 42 if sub % 2 == 0 else 28)
                else:
                    # 4/4 ballad groove: Kick on 1 (and soft 3 in chorus), Cross-stick on 2 & 4, 8th HH
                    trk_drums.note(m_tick, 180, 9, 36, int(72 * dyn))
                    trk_drums.note(m_tick + 1 * TICKS_PER_BEAT, 140, 9, 37, int(58 * dyn))  # Side stick
                    if energy >= 0.45:
                        trk_drums.note(m_tick + int(2.5 * TICKS_PER_BEAT), 150, 9, 36, int(54 * dyn))
                    else:
                        trk_drums.note(m_tick + 2 * TICKS_PER_BEAT, 160, 9, 36, int(50 * dyn))
                    trk_drums.note(m_tick + 3 * TICKS_PER_BEAT, 140, 9, 37, int(60 * dyn))  # Side stick
                    n_eighths = int(round(m_beats * 2))
                    for sub in range(n_eighths):
                        st = m_tick + sub * (TICKS_PER_BEAT // 2)
                        hh_v = int((44 if sub % 2 == 0 else 30) * dyn)
                        trk_drums.note(st, 80, 9, 42, hh_v)
        elif style == "jazz_chanson" and not is_last:
            # Soft jazz ride + cross-stick
            for b in range(int(round(m_beats))):
                bt = m_tick + b * TICKS_PER_BEAT
                trk_drums.note(bt, 120, 9, 51, int((52 if b % 2 == 0 else 40) * dyn))
                if b in (1, 3):
                    trk_drums.note(bt, 100, 9, 37, int(42 * dyn))
        elif style == "ost_newage" and not is_last:
            # Minimal airy shaker on downbeats
            trk_drums.note(m_tick, 100, 9, 70, int(36 * dyn))

        chords_log.append({"measure": m_idx + 1, "root_pc": first_root})
        cur_beat += m_beats

    _write_midi_file(
        midi_path,
        bpm=bpm,
        ts_num=ts_num,
        ts_den=ts_den,
        tracks=[trk_strings, trk_pad, trk_bass, trk_guitar, trk_drums],
    )
    return cur_beat, count_in_beats, chords_log


def _build_note_events(
    score: dict[str, Any],
    tempo_ratio: float,
    lead_in_s: float,
) -> list[dict[str, Any]]:
    """Compute exact visual note events (identical timing to render_score_audio) shifted by lead_in_s."""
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
                    midi = note_to_midi(n)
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
    tail_s: float = 2.4,
) -> tuple[float, list[dict[str, Any]], float, str]:
    """Synthesize a 48kHz stereo multi-instrument backing track (zero piano) via FluidSynth.

    Returns (total_duration_s, scheduled_events, count_in_s, style_used).
    """
    if not SOUNDFONT_PATH.exists():
        raise FileNotFoundError(f"SoundFont not found: {SOUNDFONT_PATH}")

    style_used = detect_backing_style(score) if style == "auto" else style
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm

    with tempfile.TemporaryDirectory(prefix="piano_backing_") as tmp:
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

        cmd = [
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
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Read FluidSynth WAV, trim/pad to exact total_duration_s, apply fade-out & -1.5 dBFS normalization
        with wave.open(str(raw_wav), "rb") as wf:
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            raw_bytes = wf.readframes(wf.getnframes())

        if sw != 2:
            raise RuntimeError(f"Unexpected FluidSynth sample width: {sw}")
        data = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float64) / 32768.0
        if n_ch == 2:
            stereo = data.reshape(-1, 2)
        else:
            stereo = np.column_stack([data, data])

        n_target = int(math.ceil(total_duration_s * sr))
        if stereo.shape[0] < n_target:
            pad = np.zeros((n_target - stereo.shape[0], 2), dtype=np.float64)
            stereo = np.vstack([stereo, pad])
        else:
            stereo = stereo[:n_target, :]

        # Gentle fade-out over the last 1.4 seconds so ending rings out naturally
        fade_len = min(stereo.shape[0], int(1.4 * sr))
        if fade_len > 1:
            fade = np.linspace(1.0, 0.0, fade_len) ** 1.6
            stereo[-fade_len:, 0] *= fade
            stereo[-fade_len:, 1] *= fade

        # Gentle RMS-aware warmth & soft limiting so backing track sits clearly (~-16 dB RMS) under real piano
        rms = float(np.sqrt(np.mean(stereo ** 2))) if stereo.size else 0.0
        if rms > 1e-6:
            target_rms = 0.165  # ~ -15.6 dBFS
            gain = min(2.4, target_rms / rms)
            stereo = stereo * gain
            # Smooth tanh soft-clipping above 0.72 so peaks never harsh-clip
            stereo = np.tanh(stereo / 0.88) * 0.88
        peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
        if peak > 1e-6:
            stereo = stereo * (0.841 / peak)

        pcm = np.clip(stereo * 32767.0, -32768.0, 32767.0).astype(np.int16)
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_wav), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())

    events = _build_note_events(score, tempo_ratio=tempo_ratio, lead_in_s=count_in_s)
    return total_duration_s, events, count_in_s, style_used
