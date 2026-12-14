"""Stereo 48kHz acoustic-style piano synthesizer with sustain pedal and hall reverb."""

from __future__ import annotations

import math
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import lfilter

SAMPLE_RATE = 48000

NOTE_OFFSETS = {
    "C": 0, "C#": 1, "Db": 1,
    "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5,
    "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8,
    "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}


def note_to_midi(note: str | int) -> int:
    """Convert scientific pitch notation (e.g. 'C4', 'F#5', 'Bb3') or MIDI int to MIDI number."""
    if isinstance(note, int):
        return note
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d)", note.strip())
    if not m:
        raise ValueError(f"Invalid note name: {note!r}")
    letter = m.group(1).upper()
    acc = m.group(2)
    octave = int(m.group(3))
    semitone = NOTE_OFFSETS[letter + acc]
    return (octave + 1) * 12 + semitone


def midi_to_freq(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def _synth_piano_note(midi: int, duration_s: float, velocity: float = 0.75, sustain: bool = True) -> np.ndarray:
    """Synthesize a warm acoustic-style piano tone with harmonics, hammer transient, and decay."""
    freq = midi_to_freq(midi)
    release_s = 1.6 if sustain else 0.35
    total_s = max(0.15, duration_s + release_s)
    n_samples = int(total_s * SAMPLE_RATE)
    t = np.arange(n_samples, dtype=np.float64) / SAMPLE_RATE

    # Slight inharmonicity & pitch-dependent decay
    pitch_factor = np.clip((midi - 21) / 87.0, 0.0, 1.0)
    base_decay = 3.2 - 2.1 * pitch_factor  # bass rings longer than treble
    inharm = 0.00018 * (1.0 + 2.5 * pitch_factor)

    # Multi-harmonic additive core
    harmonics = [
        (1, 1.00, 1.0),
        (2, 0.52, 1.35),
        (3, 0.28, 1.85),
        (4, 0.16, 2.4),
        (5, 0.09, 3.1),
        (6, 0.05, 3.9),
        (7, 0.025, 4.8),
    ]
    sig = np.zeros(n_samples, dtype=np.float64)
    for k, amp, decay_mult in harmonics:
        if freq * k > SAMPLE_RATE * 0.44:
            break
        fk = freq * k * math.sqrt(1.0 + inharm * k * k)
        env_k = np.exp(-t / max(0.08, base_decay / decay_mult))
        # Subtle detuned unison string pair for warmth
        sig += amp * env_k * (
            0.65 * np.sin(2.0 * np.pi * fk * t)
            + 0.35 * np.sin(2.0 * np.pi * (fk * 1.00045) * t + 0.4)
        )

    # Soft hammer attack transient (first 18 ms)
    attack_len = min(n_samples, int(0.008 * SAMPLE_RATE))
    attack_env = np.ones(n_samples, dtype=np.float64)
    if attack_len > 1:
        attack_env[:attack_len] = np.linspace(0.0, 1.0, attack_len)

    # Note-off damper envelope
    note_off_idx = min(n_samples, int(duration_s * SAMPLE_RATE))
    damper_env = np.ones(n_samples, dtype=np.float64)
    if note_off_idx < n_samples:
        rem = n_samples - note_off_idx
        tau = 0.48 if sustain else 0.09
        t_rel = np.arange(rem, dtype=np.float64) / SAMPLE_RATE
        damper_env[note_off_idx:] = np.exp(-t_rel / tau)

    sig = sig * attack_env * damper_env * (velocity ** 1.25) * 0.26
    return sig


def _apply_stereo_reverb(stereo: np.ndarray, wet: float = 0.18) -> np.ndarray:
    """Lightweight stereo hall reverb using parallel comb delays."""
    delays_ms_l = [29.7, 37.1, 41.1, 43.7]
    delays_ms_r = [31.3, 38.9, 42.3, 45.1]
    decays = [0.58, 0.54, 0.50, 0.47]

    out_l = np.zeros_like(stereo[:, 0])
    out_r = np.zeros_like(stereo[:, 1])

    for d_ms, g in zip(delays_ms_l, decays):
        d = int(SAMPLE_RATE * d_ms / 1000.0)
        b = np.zeros(d + 1)
        b[-1] = 1.0
        a = np.zeros(d + 1)
        a[0] = 1.0
        a[-1] = -g
        out_l += lfilter(b, a, stereo[:, 0]) * 0.25

    for d_ms, g in zip(delays_ms_r, decays):
        d = int(SAMPLE_RATE * d_ms / 1000.0)
        b = np.zeros(d + 1)
        b[-1] = 1.0
        a = np.zeros(d + 1)
        a[0] = 1.0
        a[-1] = -g
        out_r += lfilter(b, a, stereo[:, 1]) * 0.25

    res = np.empty_like(stereo)
    res[:, 0] = (1.0 - wet) * stereo[:, 0] + wet * out_l
    res[:, 1] = (1.0 - wet) * stereo[:, 1] + wet * out_r
    return res


def render_score_audio(
    score: dict[str, Any],
    output_wav: Path,
    tempo_ratio: float = 1.0,
    lead_in_s: float = 1.0,
    tail_s: float = 2.0,
) -> tuple[float, list[dict[str, Any]]]:
    """Synthesize a JSON score to a 48kHz stereo WAV file.

    Returns (total_duration_s, scheduled_events) where each event has
    midi, start_s, end_s, hand ('rh' | 'lh'), measure_idx, beat.
    """
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm
    ts_beats = int(score.get("time_signature", "4/4").split("/")[0])
    default_beats = float(score.get("beats_per_measure", ts_beats))
    measures = score["measures"]
    measure_beats = [float(m.get("beats", default_beats)) for m in measures]
    measure_start_beats: list[float] = []
    acc_beats = 0.0
    for mb in measure_beats:
        measure_start_beats.append(acc_beats)
        acc_beats += mb
    total_beats = acc_beats
    total_s = lead_in_s + total_beats * sec_per_beat + tail_s

    n_total = int(math.ceil(total_s * SAMPLE_RATE))
    stereo = np.zeros((n_total, 2), dtype=np.float64)
    events: list[dict[str, Any]] = []
    note_records: list[dict[str, Any]] = []

    for hand_key in ("rh", "lh"):
        open_ties: dict[int, dict[str, Any]] = {}
        for m_idx, measure in enumerate(measures):
            m_beat_offset = measure_start_beats[m_idx]
            sustain = bool(measure.get("pedal", True))
            for item in measure.get(hand_key, []):
                beat = float(item["beat"])
                dur_beats = float(item["dur"])
                vel = float(item.get("vel", 0.78 if hand_key == "rh" else 0.62))
                notes = item["notes"] if isinstance(item["notes"], list) else [item["notes"]]
                is_tie_start = bool(item.get("tie_start", False) or item.get("tie", False))
                is_tie_end = bool(item.get("tie_end", False))

                start_s = lead_in_s + (m_beat_offset + beat) * sec_per_beat
                end_s = start_s + dur_beats * sec_per_beat

                for n in notes:
                    midi = note_to_midi(n)
                    if is_tie_end and midi in open_ties:
                        prev = open_ties[midi]
                        prev["end_s"] = max(prev["end_s"], end_s)
                        prev["dur_s"] = prev["end_s"] - prev["start_s"]
                        if not is_tie_start:
                            del open_ties[midi]
                    else:
                        rec = {
                            "midi": midi,
                            "start_s": start_s,
                            "end_s": end_s,
                            "dur_s": end_s - start_s,
                            "vel": vel,
                            "sustain": sustain,
                            "hand": hand_key,
                            "measure_idx": m_idx,
                            "beat": beat,
                        }
                        note_records.append(rec)
                        if is_tie_start:
                            open_ties[midi] = rec

    for rec in note_records:
        midi = rec["midi"]
        start_s = rec["start_s"]
        dur_s = rec["dur_s"]
        start_idx = int(start_s * SAMPLE_RATE)
        tone = _synth_piano_note(midi, dur_s, velocity=rec["vel"], sustain=rec["sustain"])
        end_idx = min(n_total, start_idx + len(tone))
        if end_idx > start_idx:
            # Subtle stereo keyboard spread: C2 -> left, C7 -> right
            pan = np.clip((midi - 36) / 60.0, 0.0, 1.0)
            gain_l = math.cos(pan * math.pi * 0.5) * 0.85 + 0.15
            gain_r = math.sin(pan * math.pi * 0.5) * 0.85 + 0.15
            seg = tone[: end_idx - start_idx]
            stereo[start_idx:end_idx, 0] += seg * gain_l
            stereo[start_idx:end_idx, 1] += seg * gain_r

        events.append(
            {
                "midi": midi,
                "start_s": start_s,
                "end_s": rec["end_s"],
                "hand": rec["hand"],
                "measure_idx": rec["measure_idx"],
                "beat": rec["beat"],
            }
        )

    stereo = _apply_stereo_reverb(stereo, wet=0.18)

    # Soft peak normalization to -1.5 dBFS
    peak = float(np.max(np.abs(stereo))) if stereo.size else 1.0
    if peak > 1e-6:
        stereo = stereo * (0.84 / peak)

    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())

    return total_s, events
