"""Sound features: numbers for each pause between words and each stretch of words, for the agent to infer from.

Per window, measured on the first audio track: the bed level (the quietest 20 ms), whether sound continues
there (the rule UNDER THE VOICE uses), how much of it holds one pitch (autocorrelation), how steady its
spectrum stays from frame to frame (tonal against noise) and its sharp broadband hits, with their times. With
no words, the windows are the stretches of sound and the silences between them that fall to near silence (one
window when the track holds no such silence). Numbers and times only: what a sound is (a voice, music, room
sound, an effect) is the agent's inference from them, cited as inferred:sound:N.
"""

import math
import operator
import os
import re
import statistics
import struct
from itertools import accumulate

from . import ledger
from .audio import (
    BED_SILENT_DB,
    BED_SILENT_FLOOR_DB,
    BED_UP_DB,
    BED_UP_FLOOR_DB,
    PAUSE_EDGE_S,
    bed_kind,
    mono_16k,
    pause_spans,
    speech_level,
    track_end,
)
from .media import run
from .util import read_json, write_json

SOUND = "sound.json"
SR = 16000  # the track is measured as 16 kHz mono (audio.mono_16k), as UNDER THE VOICE is
FULL = 32768.0**2  # full-scale power of 16-bit samples
LEVEL_BLOCK_S = 0.02  # the bed is the quietest 20 ms block, as UNDER THE VOICE measures a pause
SOUNDING_DB = -60  # a frame quieter than this holds too little to measure a pitch or a spectrum on
# pitch: normalized autocorrelation of 40 ms frames every 20 ms, on the track halved to 8 kHz and
# pre-emphasized (so low-frequency rumble, whose samples follow one another closely, does not read as a period)
PITCH_SR = SR // 2
PITCH_FRAME_S = 0.04
PITCH_HOP_S = 0.02
PITCH_MIN_HZ, PITCH_MAX_HZ = 50, 1000  # the fundamentals looked for: voices and most instruments' notes
PRE_EMPHASIS = 0.97
PERIODIC_MIN = 0.5  # a frame has a period when its autocorrelation peaks this high at a lag that is a local
# maximum: white noise peaks near 0.15 on 40 ms frames, a held tone near 0.99, voiced speech 0.7-0.95
OCTAVE_SLACK = 0.05  # of peaks this close to the highest, the shortest lag is the period (not twice it)
HOLD_FRAMES = 4  # a pitch is held when this many frames in a row (0.1 s) ...
HOLD_SEMITONES = 0.5  # ... have a period and stay within half a semitone of one another
# spectrum: ffmpeg's aspectralstats on 32 ms frames every 16 ms, of the track pre-emphasized as for the pitch
# (without it the few loudest low bins of a rumble decide alone, and a short stretch of it can read as steady).
# The flux between frames, divided by the frame's power, is about (4 - pi) / 2 for noise of any color (each
# bin's magnitude is new in every frame) and near 0 for a steady tone or chord; harmonic_ratio is 1 minus it
# over that noise value. Measured on drawn sounds (tests/test_sound.py): a chord 1.00; white, pink and brown
# noise 0.02 over 3 s and 0.00-0.09 in pauses of 0.23-0.54 s; a synthesized voice's words 0.00-0.12.
SPECTRUM_WIN = 512
NOISE_FLUX = (4 - math.pi) / 2
# hits: 10 ms levels of the track above 3 kHz (two 2-pole high-passes: 24 dB per octave), where a broadband
# hit keeps much of its energy and a voice's or a tone's partials little. On drawn sounds (clicks, noise bursts
# over a melody, a chord, noise of three colors, a synthesized voice) these values found every click and burst
# and nothing in the steady sounds; in speech they find some consonants
HIT_BLOCK = SR // 100
HIT_HIGHPASS_HZ = 3000
HIT_RISE_DB = 15  # the high band rises this much from the quietest of the 30 ms before ...
HIT_BEFORE = 3  # ... (blocks)
HIT_FLOOR_DB = -50  # ... to at least this level
HIT_SHARE_DB = -10  # and holds a tenth or more of the whole sound's power in that block (broadband)
HIT_GAP_S = 0.05  # hits closer than this are one
HIT_SHOWN = 6  # the summary shows this many hit times per window


def _prefix(xs):
    return list(accumulate(map(operator.mul, xs, xs), initial=0))


def _db(power):
    return 10 * math.log10(power / FULL) if power > 0 else -120.0


class Track:
    """Decoded samples and their power summed in steps of 1 ms (16 samples), which every level below is read
    from: every block, frame and window edge used here falls on a whole step, so the sums are exact (a 20 ms
    block's level is the one UNDER THE VOICE computes)."""

    STEP = SR // 1000

    def __init__(self, samples):
        self.s = samples
        self.n = len(samples)
        st = self.STEP
        steps = (samples[i : i + st] for i in range(0, self.n, st))
        self.cum = list(accumulate((sum(map(operator.mul, b, b)) for b in steps), initial=0))

    def level(self, a, b):
        """The level in dBFS of samples a..b (each rounded to a whole step)."""
        ka, kb = max(0, round(a / self.STEP)), min(len(self.cum) - 1, round(b / self.STEP))
        n = min(self.n, kb * self.STEP) - ka * self.STEP
        return _db((self.cum[kb] - self.cum[ka]) / n) if n > 0 else -120.0

    def blocks(self, step_s):
        W = round(step_s * SR)
        return [self.level(i, i + W) for i in range(0, self.n - W + 1, W)]


def high_band(video, end):
    """The first audio stream ended by `end` (audio.track_end) above HIT_HIGHPASS_HZ, as 16 kHz mono samples
    (as audio.mono_16k decodes it), or None when it does not decode."""
    hp = f"highpass=f={HIT_HIGHPASS_HZ},highpass=f={HIT_HIGHPASS_HZ}"
    r = run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-map", "0:a:0", "-af", (end + "," if end else "") + hp]
        + ["-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    )
    raw = r.stdout
    if r.returncode != 0 or len(raw) < 640:
        return None
    return struct.unpack("<%dh" % (len(raw) // 2), raw[: len(raw) // 2 * 2])


# ----------------------------------------------------------------------------- windows
def windows(words, dur, silences):
    """The windows measured: [kind, from, to, m0, m1], in order, where m0..m1 is the part measured for the
    bed and continuity. With words: each pause UNDER THE VOICE measures (its part 0.03 s in from the words;
    the first and last run to the track's edges) and each stretch of words between pauses (measured whole).
    With none: the `silences` and the stretches of sound between them, each measured 0.03 s in from its edges."""
    out = []
    if words:
        t = 0.0
        for g0, g1 in pause_spans(words, dur):
            if any(w["start"] <= g0 and w["end"] >= t for w in words):
                out.append(["words", t, g0, t, g0])
                start = g0
            else:
                start = t  # only the margin before the first pause: it runs from the track's start
            out.append(["pause", start, g1, g0, g1])
            t = g1
        if dur - t > 1e-9:
            if any(w["end"] >= t for w in words) or not out:
                out.append(["words", t, dur, t, dur])
            else:
                out[-1][2] = dur  # the margin after the last pause
    else:
        t = 0.0
        for a, b in silences:
            a, b = max(t, a), min(dur, b)
            if b - a <= 1e-9:
                continue
            if a - t > 1e-9:
                out.append(["sound", t, a])
            out.append(["silence", a, b])
            t = b
        if dur - t > 1e-9 or not out:
            out.append(["sound", t, dur])
        out = [[k, a, b, a + PAUSE_EDGE_S, b - PAUSE_EDGE_S] for k, a, b in out]
    return out


# ----------------------------------------------------------------------------- pitch
def _nacf(f, sq, i, lag):
    """The normalized autocorrelation of frame f (samples i.. of the signal whose running sums of squares are
    sq) at `lag`: the frame against itself `lag` samples later, over the samples both cover."""
    n = len(f)
    e0 = sq[i + n - lag] - sq[i]
    e1 = sq[i + n] - sq[i + lag]
    return sum(map(operator.mul, f, f[lag:])) / math.sqrt(e0 * e1) if e0 > 0 and e1 > 0 else 0.0


def pitch_frames(tr):
    """Every 40 ms frame every 20 ms: (start time, its period in Hz or None, the autocorrelation at that period,
    or its highest when it has none; None when the frame is quieter than SOUNDING_DB)."""
    h = [(a + b) * 0.5 for a, b in zip(tr.s[0::2], tr.s[1::2])]  # 8 kHz (averaging pairs low-passes it)
    x = [h[0]] + [b - PRE_EMPHASIS * a for a, b in zip(h, h[1:])] if h else []
    del h
    sq = _prefix(x)
    N = round(PITCH_FRAME_S * PITCH_SR)
    hop = round(PITCH_HOP_S * PITCH_SR)
    lo = int(PITCH_SR / PITCH_MAX_HZ)
    hi = int(math.ceil(PITCH_SR / PITCH_MIN_HZ))  # 160 of the frame's 320 samples: half the frame is compared
    out = []
    for i in range(0, len(x) - N + 1, hop):
        t = i / PITCH_SR
        if tr.level(2 * i, 2 * (i + N)) < SOUNDING_DB:
            out.append((t, None, None))
            continue
        f = x[i : i + N]
        r = {lag: _nacf(f, sq, i, lag) for lag in range(lo - 2, hi + 3, 2)}  # every other lag first
        peaks = [lag for lag in range(lo, hi + 1, 2) if r[lag] > r[lag - 2] and r[lag] >= r[lag + 2]]
        peaks = [lag for lag in peaks if r[lag] >= PERIODIC_MIN]
        if not peaks:
            out.append((t, None, max(r[lag] for lag in range(lo, hi + 1, 2))))
            continue
        best = max(r[lag] for lag in peaks)
        lag = min(lag for lag in peaks if r[lag] >= best - OCTAVE_SLACK)
        for k in (lag - 1, lag + 1):
            r[k] = _nacf(f, sq, i, k)
        if max(r[lag - 1], r[lag + 1]) > r[lag]:  # the peak sits on the odd lag beside it
            lag = lag - 1 if r[lag - 1] > r[lag + 1] else lag + 1
            for k in (lag - 1, lag + 1):
                r.setdefault(k, _nacf(f, sq, i, k))
        rl, rc, rr = r[lag - 1], r[lag], r[lag + 1]
        den = rl - 2 * rc + rr
        frac = 0.5 * (rl - rr) / den if den < 0 else 0.0  # parabolic interpolation of the peak
        out.append((t, PITCH_SR / (lag + frac), rc))
    return out


def pitch_held(frames):
    """The share of the sounding frames that lie in a held pitch: HOLD_FRAMES frames in a row with a period,
    within HOLD_SEMITONES of one another. None when no frame sounds."""
    sounding = [f for f in frames if f[2] is not None]
    if not sounding:
        return None
    held = set()
    for j in range(len(frames) - HOLD_FRAMES + 1):
        run_ = frames[j : j + HOLD_FRAMES]
        if all(f[1] for f in run_):
            st = [12 * math.log2(f[1]) for f in run_]
            if max(st) - min(st) <= HOLD_SEMITONES:
                held.update(range(j, j + HOLD_FRAMES))
    return len(held) / len(sounding)


# ----------------------------------------------------------------------------- spectrum
def spectrum_frames(video, end):
    """ffmpeg's aspectralstats over the 16 kHz mono track: [(center time, flux / power)] for each 32 ms frame
    every 16 ms (the flux is against the frame before), or (None, why) when ffmpeg gives none."""
    r = run(
        ["ffmpeg", "-nostdin", "-hide_banner", "-i", video, "-map", "0:a:0", "-af"]
        + [
            (end + "," if end else "")
            + f"aresample={SR},aformat=channel_layouts=mono,biquad=b0=1:b1=-{PRE_EMPHASIS}:b2=0:a0=1:a1=0:a2=0,"
            f"aspectralstats=win_size={SPECTRUM_WIN}:overlap=0.5:measure=mean+variance+flux,ametadata=print",
            "-f",
            "null",
            "-",
        ]
    )
    out, t, cur = [], None, {}
    for line in r.stderr.decode("utf-8", "ignore").splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            t, cur = float(m.group(1)), {}
            continue
        m = re.search(r"aspectralstats\.1\.(mean|variance|flux)=(\S+)", line)
        if m and t is not None:
            try:
                cur[m.group(1)] = float(m.group(2))
            except ValueError:
                continue
            if len(cur) == 3:
                power = (cur["variance"] + cur["mean"] ** 2) * (SPECTRUM_WIN // 2)
                out.append((t, cur["flux"] ** 2 / power if power > 0 else None))
                t = None
    if not out:
        tail = r.stderr.decode("utf-8", "ignore").strip().splitlines()[-1:] or ["no output"]
        return None, "ffmpeg measured no spectrum: " + tail[0][-200:]
    return out, None


def harmonic_ratio(tr, spec, m0, m1):
    """1 minus the median flux (over NOISE_FLUX) of the sounding spectrum frames inside m0..m1 whose frame
    before is inside too and sounds: 0 for noise, 1 for a spectrum that holds still. None when none sounds."""
    half = SPECTRUM_WIN / 2 / SR
    vals = []
    prev = None
    for t, flux in spec:
        inside = t - half >= m0 - 1e-6 and t + half <= m1 + 1e-6
        sounding = inside and tr.level(round((t - half) * SR), round((t + half) * SR)) >= SOUNDING_DB
        if sounding and prev and flux is not None:
            vals.append(flux)
        prev = sounding
    if not vals:
        return None
    return max(0.0, 1 - statistics.median(vals) / NOISE_FLUX)


# ----------------------------------------------------------------------------- hits
def hits(tr, hp):
    """Sharp broadband hits: a 10 ms block where the track above 3 kHz (`hp`, a Track of high_band) rises
    HIT_RISE_DB or more from the quietest of the HIT_BEFORE blocks before it, to HIT_FLOOR_DB or above, and
    holds HIT_SHARE_DB or more of the whole track's power there (`tr`). Each at the first sample (from the
    block before) that reaches half the largest high-band sample of the hit's first two blocks, with the rise."""
    hf = hp.blocks(0.01)
    lv = tr.blocks(0.01)
    out = []
    last = -1.0
    for k in range(HIT_BEFORE, min(len(hf), len(lv))):
        rise = hf[k] - max(-90.0, min(hf[k - HIT_BEFORE : k]))
        if rise < HIT_RISE_DB or hf[k] < HIT_FLOOR_DB or hf[k] - lv[k] < HIT_SHARE_DB:
            continue
        a, b = (k - 1) * HIT_BLOCK, min(hp.n, (k + 2) * HIT_BLOCK)
        peak = max(abs(v) for v in hp.s[a:b])
        t = next(i for i in range(a, b) if abs(hp.s[i]) * 2 >= peak) / SR
        if t - last < HIT_GAP_S:
            continue
        out.append({"t": round(t, 3), "rise_db": round(rise, 1)})
        last = t
    return out


# ----------------------------------------------------------------------------- the windows' numbers
def measure_sound(video, words, silences):
    """The sound windows of the first audio track, numbered sound:1.. in time order (sound.json). Words are
    the transcript's (none when there is none), silences the SOUND block's ([start, end], below -40 dB for
    0.3 s or more). None when the track does not decode."""
    end = track_end(video)
    samples = mono_16k(video, end)
    if samples is None:
        return None
    tr = Track(samples)
    db = tr.blocks(LEVEL_BLOCK_S)
    dur = len(db) * LEVEL_BLOCK_S  # as UNDER THE VOICE counts the track
    sp = speech_level(db, words) if words else None
    if words and sp is None:  # words, but no 20 ms block inside one: measured as a track without words
        words = []
    # with no words, the track is split at the silences SOUND lists that fall to near silence (a quiet bed
    # hovering about SOUND's -40 dB is one stretch of sound, not many)
    silences = [
        (a, b)
        for a, b in silences
        if min(db[round(a / LEVEL_BLOCK_S) : round(b / LEVEL_BLOCK_S)] or [0.0]) <= BED_SILENT_FLOOR_DB
    ]
    frames = pitch_frames(tr)
    spec, spec_why = spectrum_frames(video, end)
    hp = high_band(video, end)
    found = hits(tr, Track(hp)) if hp else None
    del hp
    wins = windows(words, dur, silences)
    out = []
    for n, (kind, a, b, m0, m1) in enumerate(wins, 1):
        un = {}
        v = db[round(m0 / LEVEL_BLOCK_S) : round(m1 / LEVEL_BLOCK_S)] if m1 > m0 else []
        bed = round(min(v), 1) if v else None
        cont = None
        if bed is None:
            un["bed_db"] = "the window is shorter than 20 ms once 0.03 s is left out at each edge"
            un["continuous"] = un["bed_db"]
        else:
            state = bed_kind(bed, sp) if sp is not None else absolute_kind(bed)
            cont = {"silent": False, "continues": True}.get(state)
            if cont is None:
                silent_at = BED_SILENT_FLOOR_DB if sp is None else max(sp - BED_SILENT_DB, BED_SILENT_FLOOR_DB)
                up_at = f"above {BED_UP_FLOOR_DB} dB" + ("" if sp is None else f" and {sp - BED_UP_DB:.0f} dB or more")
                un["continuous"] = (
                    f"its quietest 20 ms ({bed:.0f} dB) lies between near silence ({silent_at:.0f} dB or lower) and "
                    f"a sound that stays up ({up_at})"
                )
        inside = [f for f in frames if f[0] >= m0 - 1e-6 and f[0] + PITCH_FRAME_S <= m1 + 1e-6]
        held = pitch_held(inside) if len(inside) >= HOLD_FRAMES else None
        if held is None:
            un["pitch_stability"] = (
                f"the window is shorter than the {(HOLD_FRAMES - 1) * PITCH_HOP_S + PITCH_FRAME_S:.1f} s a held "
                "pitch needs"
                if len(inside) < HOLD_FRAMES
                else f"no 40 ms frame in it reaches {SOUNDING_DB} dB"
            )
        hr = harmonic_ratio(tr, spec, m0, m1) if spec else None
        if hr is None:
            un["harmonic_ratio"] = spec_why or f"no two 32 ms frames in a row in it reach {SOUNDING_DB} dB"
        last = n == len(wins)  # the last window also takes a hit past the end of the 20 ms blocks
        hs = None if found is None else [h for h in found if a - 1e-9 <= h["t"] and (h["t"] < b - 1e-9 or last)]
        if hs is None:
            un["transient"] = "the track above 3 kHz did not decode"
        out.append(
            {
                "id": f"sound:{n}",
                "kind": kind,
                "from": round(a, 2),
                "to": round(b, 2),
                "bed_db": bed,
                "continuous": cont,
                "pitch_stability": None if held is None else round(held, 2),
                "harmonic_ratio": None if hr is None else round(hr, 2),
                "transient": hs,
                "unresolved": un,
            }
        )
    return out


def absolute_kind(floor):
    """bed_kind with no speech to measure against: the floors alone."""
    if floor <= BED_SILENT_FLOOR_DB:
        return "silent"
    if floor > BED_UP_FLOOR_DB:
        return "continues"
    return "between"


# ----------------------------------------------------------------------------- record, ledger, summary
CONTINUOUS_WORDS = {True: "stays up", False: "falls to near silence", None: "in between"}


def window_text(w):
    """The numbers of one window, worded as measurements."""
    bed = "bed –" if w["bed_db"] is None else f"bed {w['bed_db']:.0f} dB, {CONTINUOUS_WORDS[w['continuous']]}"
    ps = "–" if w["pitch_stability"] is None else f"{w['pitch_stability']:.2f}"
    hr = "–" if w["harmonic_ratio"] is None else f"{w['harmonic_ratio']:.2f}"
    hs = w["transient"]
    hit = "sharp hits –" if hs is None else "no sharp hits"
    if hs:
        times = ", ".join(f"{h['t']:.2f} s" for h in hs[:HIT_SHOWN]) + (" …" if len(hs) > HIT_SHOWN else "")
        hit = f"{len(hs)} sharp hit{'s' if len(hs) != 1 else ''} at {times}"
    return f"{bed}; pitch stability {ps}; harmonic ratio {hr}; {hit}"


def window_values(w):
    """The numbers of one window as (kind, name, value), for a statement that cites it as measured: the bed level,
    pitch stability, harmonic ratio, how many sharp hits and each one's time and rise (a value not measured is
    left out of the ledger item)."""
    out = [("db", "bed_db", w.get("bed_db"))]
    out += [("share", k, w.get(k)) for k in ("pitch_stability", "harmonic_ratio")]
    if w.get("transient") is not None:
        out.append(("count", "sharp hits", len(w["transient"])))
        for k, h in enumerate(w["transient"], 1):
            out += [("time", f"hit {k} at", h.get("t")), ("db", f"hit {k} rise_db", h.get("rise_db"))]
    return out


def load_sound(out):
    """The windows scan wrote to DIR/sound.json, or None when it wrote none."""
    path = os.path.join(out, SOUND)
    return read_json(path, "sound windows") if os.path.exists(path) else None


def record_sound(out, wins):
    """Write DIR/sound.json and the windows' ledger items, sound:N (replacing an earlier scan's); with no
    windows (no audio track, or a track that does not decode), remove both."""
    path = os.path.join(out, SOUND)
    if wins is None:
        if os.path.exists(path):
            os.remove(path)
        if os.path.exists(ledger.ledger_path(out)):
            ledger.add(out, [], prefix="sound:")
        return
    write_json(path, wins, indent=1, ensure_ascii=False)
    items = [
        ledger.item(
            w["id"],
            "sound",
            (w["from"], w["to"]),
            f"{w['kind']} {w['from']:.2f}–{w['to']:.2f} s: {window_text(w)}",
            window_values(w),
        )
        for w in wins
    ]
    ledger.add(out, items, prefix="sound:")


def sound_lines(wins):
    """The scan summary's SOUND WINDOWS block."""
    has_words = any(w["kind"] in ("pause", "words") for w in wins or [])
    L = [
        "SOUND WINDOWS (measured; numbers, not what the sound is: what you infer from them, cite as "
        "inferred:sound:N; all of it in DIR/sound.json)",
        "  windows: "
        + (
            "each pause between words that UNDER THE VOICE measures (the first from the track's start, the last "
            "to its end) and each stretch of words between them"
            if has_words
            else f"with no words known, each stretch of sound and each silence (below -40 dB for 0.3 s or more, "
            f"falling to {BED_SILENT_FLOOR_DB} dB or lower); one window when the track has no such silence"
        ),
        "  bed: the quietest 20 ms (0.03 s in from the edges of a pause or of a window without words); "
        + (
            f"stays up or falls to near silence by the rule of UNDER THE VOICE (within {BED_UP_DB} dB of the "
            f"speech and above {BED_UP_FLOOR_DB} dB, or {BED_SILENT_DB} dB under it or {BED_SILENT_FLOOR_DB} dB "
            "or lower)"
            if has_words
            else f"stays up above {BED_UP_FLOOR_DB} dB, falls to near silence at {BED_SILENT_FLOOR_DB} dB or lower"
        )
        + "; in between = neither",
        f"  pitch stability: the share of the window's 40 ms frames (every 20 ms) at {SOUNDING_DB} dB or louder "
        f"that lie in {HOLD_FRAMES} frames in a row (0.1 s) with one period, within {HOLD_SEMITONES} semitone "
        f"({PITCH_MIN_HZ}-{PITCH_MAX_HZ} Hz, normalized autocorrelation {PERIODIC_MIN} or more)",
        "  harmonic ratio: 1 minus how much the 32 ms spectrum changes from one frame to the next, over how much "
        "noise changes: 0 for noise of any color, 1 for a spectrum that holds still",
        f"  sharp hits: moments where the sound above {HIT_HIGHPASS_HZ // 1000} kHz rises {HIT_RISE_DB} dB or "
        f"more within 30 ms, to {HIT_FLOOR_DB} dB or louder and a tenth or more of the whole sound's power "
        "(broadband), at the first sample of the rise; – = not measured (too short or too quiet; sound.json "
        "says which)",
    ]
    if wins is None:
        L.append("  not measured: the audio track did not decode")
        return L
    for w in wins:
        L.append(f"  {w['id']:<9} {w['kind']:<7} {w['from']:.2f}–{w['to']:.2f} s  {window_text(w)}")
    return L
