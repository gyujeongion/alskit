"""Build a Live set from a folder of stems: one audio track per file, song
tempo set to the stems' BPM, clips placed so the first downbeat sits on a bar
line. stemclean then removes the silence from the result.

The set is built from your own Live template (User Library/Templates), so
returns, master chain and the default audio track come out as Live would make
them; clips are unwarped (the tempo matches, so nothing is stretched).
"""

import copy
import gzip
import math
import os
import re
import xml.etree.ElementTree as ET

import numpy as np
import soundfile as sf

from . import paths
from . import stemclean as sc

AUDIO_EXT = (".wav", ".aif", ".aiff", ".flac", ".mp3")
CLIP_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "audio_clip.xml")
DRUM_PATTERN = r"kick|kik|\bbd\b|snare|snr|\bsd\b|rim|clap|hat|\bhh\b|perc|shaker|tamb|tom|ride|top|drum|loop"
KICK_PATTERN = r"kick|kik|\bbd\b"
BPM_IN_NAME = re.compile(r"(?<![\d.])(\d{2,3}(?:\.\d+)?)\s*bpm", re.I)
PALETTE = [14, 1, 3, 5, 6, 8, 10, 12, 17, 19, 21, 23, 25, 26, 15, 2, 4, 7, 9, 11]  # Live clip colour indices
ON_GRID_SEC = 0.010      # a downbeat this close to the file start counts as "already on the grid"


# ------------------------------------------------------------------- input


def list_stems(folder):
    files = sorted(f for f in os.listdir(folder)
                   if f.lower().endswith(AUDIO_EXT) and not f.startswith("."))
    if not files:
        raise sc.StemCleanError("no audio files in %s" % folder)
    stems = []
    for f in files:
        p = os.path.join(folder, f)
        info = sf.info(p)
        stems.append({"path": p, "name": os.path.splitext(f)[0], "sr": info.samplerate,
                      "frames": info.frames, "seconds": info.frames / info.samplerate})
    rates = {s["sr"] for s in stems}
    if len(rates) > 1:
        raise sc.StemCleanError("stems have different sample rates: %s" % sorted(rates))
    return stems


def bpm_from_names(folder, stems):
    found = set()
    for text in [os.path.basename(os.path.normpath(folder))] + [s["name"] for s in stems]:
        for m in BPM_IN_NAME.finditer(text):
            v = float(m.group(1))
            if 50 <= v <= 220:
                found.add(v)
    return found.pop() if len(found) == 1 else None


def mix(stems, pattern=None):
    sel = [s for s in stems if pattern is None or re.search(pattern, s["name"], re.I)]
    if not sel:
        return None
    n = max(s["frames"] for s in sel)
    out = np.zeros(n, dtype=np.float32)
    for s in sel:
        data, _ = sf.read(s["path"], always_2d=True, dtype="float32")
        out[:len(data)] += data.mean(axis=1)
    return out


# ---------------------------------------------------------------- analysis


def detect_bpm(y, sr, lo=70.0, hi=180.0):
    """Tempo whose 16th-note grid explains the most onset strength.

    Autocorrelation latches onto repeating syncopated figures (a dotted kick
    pattern at 125 BPM reads as 83.3), so every tempo in range is scored by the
    share of onset strength that lands on its 16th grid, minus what a grid that
    dense would catch by chance; the winner is refined to 0.005 BPM."""
    import librosa
    hop = 128
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop)
    times = librosa.frames_to_time(frames, sr=sr, hop_length=hop)
    weights = env[frames]
    if len(times) < 8:
        raise sc.StemCleanError("too few onsets to detect the tempo; pass --bpm")

    total = weights.sum()

    def grid_fit(bpm, tol, div):
        # best phase (1 ms steps) by onset strength within tol of a grid line;
        # sorted onset phases + prefix sums instead of a phases x onsets matrix
        step = 60.0 / bpm / div
        phases = np.arange(0, step, 0.001)
        r = np.mod(times, step)
        order = np.argsort(r)
        r = r[order]
        w = weights[order]
        r3 = np.concatenate([r - step, r, r + step])
        c = np.concatenate([[0.0], np.cumsum(np.concatenate([w, w, w]))])
        lo = np.searchsorted(r3, phases - tol, side="right")
        hi = np.searchsorted(r3, phases + tol, side="left")
        caught = (c[hi] - c[lo]).max() / total
        return caught - min(1.0, 2 * tol / step)

    def score(bpm, tol):
        # quarter, 8th and 16th grids together: swung 16ths can fit a wrong
        # tempo's 16th grid, but not its quarter grid as well
        return sum(grid_fit(bpm, tol, div) for div in (1, 2, 4))

    coarse = np.arange(lo, hi, 0.1)
    tempo = max(coarse, key=lambda b: score(b, 0.012))
    fine = np.arange(tempo - 0.3, tempo + 0.3, 0.005)
    tempo = float(max(fine, key=lambda b: grid_fit(b, 0.004, 4) + grid_fit(b, 0.004, 1)))
    return float(round(tempo)) if abs(tempo - round(tempo)) < 0.06 else round(tempo, 2)


def downbeat_offset(y_drums, y_kick, sr, tempo, beats_per_bar):
    """Seconds into the file of a downbeat (0 <= offset < one bar).

    Beat phase: the offset whose beat grid collects the most onset strength.
    Downbeat: of the beats_per_bar candidates, the one where the kick (or the
    low end of the drums) is strongest."""
    import librosa
    hop = 64
    env = librosa.onset.onset_strength(y=y_drums, sr=sr, hop_length=hop, lag=1, max_size=1)
    fps = sr / hop
    beat = 60.0 / tempo * fps          # frames per beat
    phases = np.arange(0, beat, fps * 0.001)

    def grid_score(e, phase, period):
        idx = phase + np.arange(0, (len(e) - 1 - phase) / period) * period
        return np.interp(idx, np.arange(len(e)), e).sum()

    scores = [grid_score(env, p, beat) for p in phases]
    phase = phases[int(np.argmax(scores))]
    low = y_kick if y_kick is not None else _lowpass(y_drums, sr)
    lenv = librosa.onset.onset_strength(y=low, sr=sr, hop_length=hop, lag=1, max_size=1)
    # off-beat hats can out-score the kick and put the grid half a beat off:
    # the beat is where the low end hits, not the brightest onset
    off = (phase + beat / 2) % beat
    if grid_score(lenv, off, beat) > grid_score(lenv, phase, beat):
        phase = off
    bar_frames = beat * beats_per_bar
    cands = [phase + j * beat for j in range(beats_per_bar)]
    best = max(cands, key=lambda p: grid_score(lenv, p, bar_frames))
    return best / fps


def _lowpass(y, sr, cutoff=150.0):
    spec = np.fft.rfft(y)
    freqs = np.fft.rfftfreq(len(y), 1.0 / sr)
    spec[freqs > cutoff] = 0
    return np.fft.irfft(spec, len(y)).astype(np.float32)


def refine_offset(y, sr, offset, beat_sec, tol=0.025):
    """Move the grid onto the transients: median distance of every hit within
    tol of a beat line, hits found the same way stemclean slices one-shots."""
    mono = np.abs(y)
    hits = sc.detect_hits(mono, sr, 0, len(mono) / sr, 10 ** (-60 / 20.0))
    t = np.array([a for a, _ in hits])
    if len(t) == 0:
        return offset
    r = (t - offset + beat_sec / 2) % beat_sec - beat_sec / 2
    r = r[np.abs(r) < tol]
    return offset + float(np.median(r)) if len(r) else offset


# ------------------------------------------------------------------- build


def load_template(path):
    root = sc.load_set(path)
    return root


def track_template(root):
    for t in root.find("LiveSet/Tracks"):
        if t.tag == "AudioTrack":
            return t
    default_track = paths.default_audio_track()
    if not default_track:
        raise sc.StemCleanError("the template has no audio track to copy; pass --template with a set that has one")
    other = sc.load_set(default_track)
    return next(t for t in other.find("LiveSet/Tracks") if t.tag == "AudioTrack")


def new_track(tpl, track_id, name, ids):
    t = copy.deepcopy(tpl)
    t.set("Id", str(track_id))
    sc.set_val(t, "Name/EffectiveName", name)
    sc.set_val(t, "Name/UserName", name)
    if t.find("TrackGroupId") is not None:
        sc.set_val(t, "TrackGroupId", "-1")
    ev = sc.arrangement_events(t)
    for c in list(ev):
        ev.remove(c)
    for slot in t.iter("ClipSlot"):
        inner = slot.find("ClipSlot")
        if inner is not None:
            for v in list(inner):
                if v.tag == "Value":
                    for c in list(v):
                        v.remove(c)
    ids.reid(t)
    return t


def new_clip(stem, time_beats, tempo, clip_id):
    c = ET.fromstring(open(CLIP_TEMPLATE).read())
    secs = stem["seconds"]
    spb = 60.0 / tempo
    c.set("Id", str(clip_id))
    c.set("Time", "%.17g" % time_beats)
    sc.set_val(c, "CurrentStart", time_beats)
    sc.set_val(c, "CurrentEnd", time_beats + secs / spb)
    for tag in ("LoopStart", "HiddenLoopStart"):
        sc.set_val(c, "Loop/" + tag, 0.0)
    for tag in ("LoopEnd", "OutMarker", "HiddenLoopEnd"):
        sc.set_val(c, "Loop/" + tag, secs)
    sc.set_val(c, "Loop/StartRelative", 0.0)
    sc.set_val(c, "Loop/LoopOn", "false")
    sc.set_val(c, "Name", stem["name"])
    sc.set_val(c, "IsWarped", "false")
    sc.set_val(c, "ScrollerTimePreserver/LeftTime", 0.0)
    sc.set_val(c, "ScrollerTimePreserver/RightTime", secs)
    fr = c.find("SampleRef/FileRef")
    sc.set_val(fr, "RelativePathType", "0")
    sc.set_val(fr, "RelativePath", "")
    sc.set_val(fr, "Path", stem["path"])
    sc.set_val(fr, "OriginalFileSize", str(os.path.getsize(stem["path"])))
    sc.set_val(fr, "OriginalCrc", "0")
    sc.set_val(c, "SampleRef/LastModDate", str(int(os.path.getmtime(stem["path"]))))
    sc.set_val(c, "SampleRef/DefaultDuration", str(stem["frames"]))
    sc.set_val(c, "SampleRef/DefaultSampleRate", str(stem["sr"]))
    wm = c.find("WarpMarkers")
    for m in list(wm):
        wm.remove(m)
    ET.SubElement(wm, "WarpMarker", Id="0", SecTime="0", BeatTime="0")
    ET.SubElement(wm, "WarpMarker", Id="1", SecTime="%.17g" % (0.03125 * spb), BeatTime="0.03125")
    return c


def music_start(y, sr, thr_db=-60.0, win_sec=0.010):
    """Seconds into the file where the first sound (10 ms RMS over thr_db) begins."""
    w = max(1, int(sr * win_sec))
    n = len(y) // w * w
    rms = np.sqrt((y[:n].reshape(-1, w) ** 2).mean(axis=1))
    loud = np.nonzero(rms > 10 ** (thr_db / 20.0))[0]
    if not len(loud):
        return 0.0
    i = int(loud[0]) * w
    seg = np.abs(y[i:i + w])
    hit = np.nonzero(seg > 10 ** (thr_db / 20.0))[0]
    return (i + (int(hit[0]) if len(hit) else 0)) / sr


def build(folder, template=None, bpm=None, at_bar=9, keep_template_audio=False, drop_empty_midi=False):
    """Returns (root, report dict)."""
    stems = list_stems(folder)
    template = template or paths.default_template()
    if not template:
        raise sc.StemCleanError("no Live template found; pass --template <set.als> (looked in: %s)"
                                % ", ".join(paths.template_candidates()))
    root = load_template(template)
    _, bar = sc.tempo_and_bar(root)
    beats_per_bar = int(round(bar))
    sr = stems[0]["sr"]

    report = {"stems": len(stems)}
    name_bpm = bpm_from_names(folder, stems)
    y_drums = mix(stems, DRUM_PATTERN)
    y_all = mix(stems)
    y_ref = y_drums if y_drums is not None else y_all
    detected = detect_bpm(y_ref, sr)
    if bpm:
        tempo, report["bpm_source"] = float(bpm), "given"
    elif name_bpm:
        tempo, report["bpm_source"] = name_bpm, "file name"
    else:
        tempo, report["bpm_source"] = detected, "detected"
    report["bpm"] = tempo
    report["bpm_detected"] = detected
    if abs(detected - tempo) > 0.5 and abs(detected * 2 - tempo) > 1 and abs(detected / 2 - tempo) > 1:
        report["bpm_warning"] = "detected %.2f BPM, using %.2f" % (detected, tempo)

    y_kick = mix(stems, KICK_PATTERN)
    offset = downbeat_offset(y_ref, y_kick, sr, tempo, beats_per_bar)
    spb = 60.0 / tempo
    offset = refine_offset(y_kick if y_kick is not None else y_ref, sr, offset, spb)
    bar_sec = bar * spb
    offset %= bar_sec
    if offset < ON_GRID_SEC or bar_sec - offset < ON_GRID_SEC:
        offset = 0.0
    report["downbeat_offset_sec"] = offset
    # the music starts on bar at_bar: the first sound, snapped to the beat grid,
    # is the downbeat (the kick-picked downbeat can be a beat off)
    start = music_start(y_all, sr)
    start_grid = offset + round((start - offset) / spb) * spb
    if start_grid < 0:
        start_grid += spb
    report["music_start_sec"] = start
    report["music_start_grid_sec"] = start_grid
    beats_off = ((start_grid - offset) / spb) % beats_per_bar
    if min(beats_off, beats_per_bar - beats_off) > 0.05:
        report["downbeat_warning"] = ("kick-based downbeat differs from the music start by %.0f beat(s); "
                                      "using the music start" % round(beats_off))
    clip_time = (at_bar - 1) * bar - start_grid / spb
    while clip_time < 0:
        clip_time += bar
        report["start_warning"] = "music starts too late in the files to land on bar %d" % at_bar
    report["clip_start_beats"] = clip_time

    # song tempo
    sc.set_tempo(root, tempo)

    tracks_el = root.find("LiveSet/Tracks")
    tpl = track_template(root)
    if not keep_template_audio:
        for t in list(tracks_el):
            if (t.tag == "AudioTrack" or (drop_empty_midi and t.tag == "MidiTrack")) and not _has_clips(t):
                tracks_el.remove(t)
    ids = sc.Ids(root)
    next_track = max(int(t.get("Id")) for t in root.iter() if t.tag in
                     ("AudioTrack", "MidiTrack", "GroupTrack", "ReturnTrack")) + 1
    insert_at = max((i for i, t in enumerate(tracks_el) if t.tag in ("AudioTrack", "MidiTrack", "GroupTrack")),
                    default=-1) + 1
    for i, s in enumerate(stems):
        t = new_track(tpl, next_track + i, s["name"], ids)
        clip = new_clip(s, clip_time, tempo, 0)
        color = str(PALETTE[i % len(PALETTE)])
        sc.set_val(t, "Color", color)
        sc.set_val(clip, "Color", color)
        sc.arrangement_events(t).append(clip)
        tracks_el.insert(insert_at + i, t)
    ids.commit()
    return root, report


def _has_clips(t):
    ev = sc.arrangement_events(t)
    return (ev is not None and len(ev)) or sc.session_has_clips(t)
