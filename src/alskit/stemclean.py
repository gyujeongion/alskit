#!/usr/bin/env python3
"""Clean up imported stems in an Ableton Live set.

Reads a .als, never modifies it, and writes "<name> CLEAN.als" next to it:

* every arrangement audio clip is cut down to the parts that actually sound;
  silent stretches are removed (region edges snap outward to the bar grid,
  gaps shorter than --min-gap-bars stay inside one clip)
* drum one-shot tracks (kick, snare, rim, clap, ...) are split into one clip
  per hit, starting exactly on the transient, with no fade-in
* audio tracks whose clips are all silent are deleted

Usage:
    stemclean.py scan "Song.als"
    stemclean.py run  "Song.als" [--dry-run] [-o OUT.als]
"""

import argparse
import copy
import gzip
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np
import soundfile as sf

DEFAULT_ONESHOT = r"kick|kik|\bbd\b|snare|snr|\bsd\b|rim|clap|tom|perc|crash|cymbal|impact"
BLOCK_SEC = 0.005          # envelope resolution
TAIL_SEC = 0.05            # sound kept after the last block above threshold
MIN_HIT_GAP_SEC = 0.03     # onsets closer than this are one hit


class StemCleanError(Exception):
    pass


# --------------------------------------------------------------------------- io


def load_set(path):
    try:
        with gzip.open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise StemCleanError("%s: not a gzip-compressed Live set (%s)" % (path, e))
    root = ET.fromstring(data)
    if root.tag != "Ableton" or root.find("LiveSet") is None:
        raise StemCleanError("%s: not an Ableton Live set" % path)
    return root


def save_set(root, path):
    """Write atomically; the file is read back and checked before it replaces anything."""
    body = ET.tostring(root, encoding="unicode")
    data = ('<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n").encode("utf-8")
    tmp = path + ".part"
    with gzip.open(tmp, "wb") as f:
        f.write(data)
    problems = validate(load_set(tmp))
    if problems:
        os.remove(tmp)
        raise StemCleanError("written file failed re-validation, nothing written:\n  " + "\n  ".join(problems))
    os.replace(tmp, path)


def is_global_id_tag(tag):
    # set-wide "pointee" ids (automation, modulation, MIDI mapping); every
    # other Id is local to its parent list
    return tag.endswith("Target") or tag == "Pointee" or tag.startswith("ControllerTargets.")


def global_ids(root):
    return [int(e.get("Id")) for e in root.iter() if is_global_id_tag(e.tag) and e.get("Id") is not None]


class Ids:
    """Hands out new pointee ids starting at the set's NextPointeeId."""

    def __init__(self, root):
        self.el = root.find("LiveSet/NextPointeeId")
        self.next = max([int(self.el.get("Value"))] + [i + 1 for i in global_ids(root)])

    def reid(self, subtree):
        mapping = {}
        for e in subtree.iter():
            if is_global_id_tag(e.tag) and e.get("Id") is not None:
                mapping[e.get("Id")] = str(self.next)
                e.set("Id", str(self.next))
                self.next += 1
        for p in subtree.iter("PointeeId"):
            if p.get("Value") in mapping:
                p.set("Value", mapping[p.get("Value")])

    def commit(self):
        self.el.set("Value", str(self.next))


def validate(root):
    problems = []
    gids = global_ids(root)
    if len(gids) != len(set(gids)):
        problems.append("duplicate automation ids")
    if gids and max(gids) >= int(root.find("LiveSet/NextPointeeId").get("Value")):
        problems.append("NextPointeeId is not above the highest id")
    tracks = [t for t in root.find("LiveSet/Tracks")]
    ids = [t.get("Id") for t in tracks]
    if len(ids) != len(set(ids)):
        problems.append("duplicate track ids")
    alive = set(ids)
    for t in tracks:
        g = val(t, "TrackGroupId", "-1")
        if g != "-1" and g not in alive:
            problems.append("%s points to missing group %s" % (name(t), g))
    for parent in root.iter():
        local = [c.get("Id") for c in parent if c.get("Id") is not None and not is_global_id_tag(c.tag)]
        if len(local) != len(set(local)):
            problems.append("non-unique list ids inside <%s>" % parent.tag)
    for el in root.iter():
        v = el.get("Value", "")
        m = re.match(r"(?:AudioIn|MidiIn|AudioOut|MidiOut)/Track\.(\d+)", v)
        if m and m.group(1) not in alive:
            problems.append("routing %s points to a deleted track" % v)
    return problems


# ---------------------------------------------------------------- helpers


def val(el, path, default=None):
    node = el.find(path)
    return default if node is None else node.get("Value", default)


def set_val(el, path, value):
    node = el.find(path)
    if node is None:
        raise StemCleanError("missing element %s" % path)
    node.set("Value", value if isinstance(value, str) else "%.17g" % value)


def name(t):
    return val(t, "Name/EffectiveName") or val(t, "Name/UserName") or "?"


def fmt_bar(beat, bar):
    b = beat / bar
    whole = math.floor(b + 1e-9)
    beat_in = (beat - whole * bar) + 1
    return "%d.%g" % (whole + 1, round(beat_in, 2))


def tempo_and_bar(root):
    mixer = root.find("LiveSet/MainTrack/DeviceChain/Mixer")
    tempo = float(val(mixer, "Tempo/Manual"))
    v = int(float(val(mixer, "TimeSignature/Manual", "201")))
    num, den = v % 99 + 1, 2 ** (v // 99)
    # Live plays the tempo envelope when there is one (a set saved from a
    # template usually holds a single default event); a changing tempo would
    # make the beat <-> second mapping non-linear
    values = {e.get("Value") for e in tempo_events(root)}
    if len(values) > 1:
        raise StemCleanError("the set has tempo automation; stemclean needs a constant tempo")
    if values:
        tempo = float(values.pop())
    return tempo, num * 4.0 / den


def tempo_events(root):
    mixer = root.find("LiveSet/MainTrack/DeviceChain/Mixer")
    target = mixer.find("Tempo/AutomationTarget")
    if target is None:
        return []
    for env in root.find("LiveSet/MainTrack").iter("AutomationEnvelope"):
        if val(env, "EnvelopeTarget/PointeeId") == target.get("Id"):
            return [e for e in env.find("Automation/Events") if e.get("Value") is not None]
    return []


def set_tempo(root, bpm):
    set_val(root.find("LiveSet/MainTrack/DeviceChain/Mixer"), "Tempo/Manual", bpm)
    for e in tempo_events(root):
        e.set("Value", "%.17g" % bpm)


def arrangement_events(track):
    return track.find("DeviceChain/MainSequencer/Sample/ArrangerAutomation/Events")


def session_has_clips(track):
    slots = track.find("DeviceChain/MainSequencer/ClipSlotList")
    if slots is None:
        return False
    return any(s.find(".//AudioClip") is not None for s in slots)


def sample_path(clip, set_dir):
    ref = clip.find("SampleRef/FileRef")
    p = val(ref, "Path", "")
    if p and os.path.exists(p):
        return p
    rel = val(ref, "RelativePath", "")
    if rel and os.path.exists(os.path.join(set_dir, rel)):
        return os.path.join(set_dir, rel)
    return p or rel


# ------------------------------------------------------------ time mapping


class ClipTime:
    """Maps song beats <-> seconds in the sample for one unlooped arrangement clip."""

    def __init__(self, clip, tempo):
        self.clip = clip
        self.warped = val(clip, "IsWarped") == "true"
        self.start = float(val(clip, "CurrentStart"))
        self.end = float(val(clip, "CurrentEnd"))
        self.loop_start = float(val(clip, "Loop/LoopStart"))
        self.offset = self.loop_start + float(val(clip, "Loop/StartRelative", "0"))
        self.spb = 60.0 / tempo
        if self.warped:
            wm = sorted((float(m.get("BeatTime")), float(m.get("SecTime"))) for m in clip.iter("WarpMarker"))
            if len(wm) < 2:
                raise StemCleanError("warped clip with fewer than two warp markers")
            self.wb = np.array([b for b, _ in wm])
            self.ws = np.array([s for _, s in wm])

    # clip-local unit: beats if warped, seconds if not
    def song_to_local(self, b):
        if self.warped:
            return self.offset + (b - self.start)
        return self.offset + (b - self.start) * self.spb

    def local_to_sec(self, x):
        if not self.warped:
            return x
        return float(_interp(x, self.wb, self.ws))

    def sec_to_local(self, s):
        if not self.warped:
            return s
        return float(_interp(s, self.ws, self.wb))

    def song_to_sec(self, b):
        return self.local_to_sec(self.song_to_local(b))

    def sec_to_song(self, s):
        x = self.sec_to_local(s)
        if self.warped:
            return self.start + (x - self.offset)
        return self.start + (x - self.offset) / self.spb


def _interp(x, xs, ys):
    """Linear interpolation that extrapolates with the first/last segment slope."""
    if x <= xs[0]:
        return ys[0] + (x - xs[0]) * (ys[1] - ys[0]) / (xs[1] - xs[0])
    if x >= xs[-1]:
        return ys[-1] + (x - xs[-1]) * (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
    return np.interp(x, xs, ys)


# ----------------------------------------------------------------- analysis


class Audio:
    cache = {}

    @classmethod
    def load(cls, path):
        if path not in cls.cache:
            data, sr = sf.read(path, always_2d=True, dtype="float32")
            cls.cache[path] = (np.abs(data).max(axis=1), sr)
        return cls.cache[path]


def envelope(mono, sr):
    n = max(1, int(round(BLOCK_SEC * sr)))
    pad = (-len(mono)) % n
    m = np.pad(mono, (0, pad))
    return m.reshape(-1, n).max(axis=1), n


def sounding_regions(mono, sr, s0, s1, thr):
    """[(sec_start, sec_end)] where the sample is above thr, inside [s0, s1) seconds."""
    a, b = max(0, int(s0 * sr)), min(len(mono), int(math.ceil(s1 * sr)))
    if b <= a:
        return []
    env, n = envelope(mono[a:b], sr)
    on = env > thr
    if not on.any():
        return []
    edges = np.flatnonzero(np.diff(np.concatenate(([0], on.view(np.int8), [0]))))
    out = []
    for i in range(0, len(edges), 2):
        st = (a + edges[i] * n) / sr
        en = min((a + edges[i + 1] * n) / sr + TAIL_SEC, b / sr)
        out.append((st, en))
    return out


def detect_hits(mono, sr, s0, s1, thr):
    """[(sec_start, sec_end)] one per drum hit: start on the transient, end at
    the next hit or where the hit has decayed below thr."""
    a, b = max(0, int(s0 * sr)), min(len(mono), int(math.ceil(s1 * sr)))
    seg = mono[a:b]
    if len(seg) == 0:
        return []
    env, n = envelope(seg, sr)
    above = env > thr
    if not above.any():
        return []
    # onset = block whose level jumps clearly above the recent past
    db = 20 * np.log10(np.maximum(env, 1e-9))
    look = max(1, int(0.010 / BLOCK_SEC))
    past = np.concatenate((np.full(look, -180.0), db))
    prev_max = np.array([past[i:i + look].max() for i in range(len(db))])
    cand = np.flatnonzero(above & (db - prev_max > 6.0))
    if len(cand) == 0:
        cand = np.flatnonzero(above)[:1]
    onsets = []
    min_gap = max(1, int(MIN_HIT_GAP_SEC / BLOCK_SEC))
    for c in cand:
        if not onsets or c - onsets[-1] >= min_gap:
            onsets.append(int(c))
    hits = []
    for i, c in enumerate(onsets):
        # refine to the sample: first sample above 2% of the hit peak,
        # then back to the zero crossing (or quietest sample) just before it
        lo = c * n
        hi = min(len(seg), (c + look + 2) * n)
        peak = seg[lo:hi].max() if hi > lo else 0
        start = lo
        if peak > 0:
            idx = np.flatnonzero(seg[max(0, lo - n):hi] > 0.02 * peak)
            if len(idx):
                start = max(0, lo - n) + int(idx[0])
        w0 = max(0, start - int(0.002 * sr))
        back = seg[w0:start + 1]
        if len(back):
            start = w0 + int(np.argmin(back))
        nxt = onsets[i + 1] * n if i + 1 < len(onsets) else len(seg)
        # end: first block after the attack that stays below thr until the next hit
        end = nxt
        quiet = np.flatnonzero(~above[c + look:nxt // n + 1]) if nxt // n > c + look else []
        if len(quiet):
            q = c + look + int(quiet[0])
            if not above[q:nxt // n].any():
                end = min(nxt, int(q * n + TAIL_SEC * sr))
        hits.append(((a + start) / sr, (a + end) / sr))
    # next hit's refined start may now be earlier than this hit's end
    for i in range(len(hits) - 1):
        if hits[i][1] > hits[i + 1][0]:
            hits[i] = (hits[i][0], hits[i + 1][0])
    return hits


def snap_and_merge(regions_beats, bar, lo, hi, min_gap_bars, peak_db=None, edge_beats=0.25, edge_db=-50.0):
    """Snap region edges outward to bars and merge close regions.

    An edge that crosses a bar line by less than edge_beats is pulled back to
    that bar line when the sound in the sliver is quieter than edge_db (block
    rounding, a reverb tail running a few ms into the next bar)."""
    out = []
    for st, en in regions_beats:
        up = math.ceil(st / bar - 1e-9) * bar
        if 0 < up - st < edge_beats and (peak_db is None or peak_db(st, up) < edge_db):
            st = up
        down = math.floor(en / bar + 1e-9) * bar
        if 0 < en - down < edge_beats and (peak_db is None or peak_db(down, en) < edge_db):
            en = down
        st = max(lo, math.floor(st / bar + 1e-9) * bar)
        en = min(hi, math.ceil(en / bar - 1e-9) * bar)
        if en <= st:
            continue
        if out and st - out[-1][1] < min_gap_bars * bar - 1e-9:
            out[-1] = (out[-1][0], max(out[-1][1], en))
        else:
            out.append((st, en))
    return out


# ------------------------------------------------------------------ editing


def make_clip(src, ct, b0, b1, new_id, no_fades):
    c = copy.deepcopy(src)
    c.set("Id", str(new_id))
    c.set("Time", "%.17g" % b0)
    set_val(c, "CurrentStart", b0)
    set_val(c, "CurrentEnd", b1)
    l0, l1 = ct.song_to_local(b0), ct.song_to_local(b1)
    for tag, v in (("LoopStart", l0), ("LoopEnd", l1), ("OutMarker", l1),
                   ("HiddenLoopStart", l0), ("HiddenLoopEnd", l1)):
        if c.find("Loop/" + tag) is not None:
            set_val(c, "Loop/" + tag, v)
    set_val(c, "Loop/StartRelative", 0)
    if c.find("LomId") is not None:
        set_val(c, "LomId", "0")
    sc = c.find("ScrollerTimePreserver")
    if sc is not None:
        set_val(sc, "LeftTime", l0)
        set_val(sc, "RightTime", l1)
    if no_fades:
        f = c.find("Fades")
        if f is not None:
            for tag, v in (("FadeInLength", "0"), ("FadeOutLength", "0"),
                           ("IsDefaultFadeIn", "false"), ("IsDefaultFadeOut", "false")):
                if f.find(tag) is not None:
                    set_val(f, tag, v)
    return c


def references_track(root, track_id):
    pat = re.compile(r"(?:AudioIn|MidiIn)/Track\.%s(?:/|$)" % re.escape(track_id))
    return any(pat.match(el.get("Value", "")) for el in root.iter())


# --------------------------------------------------------------------- plan


def plan(root, set_path, args):
    tempo, bar = tempo_and_bar(root)
    thr = 10 ** (args.threshold / 20.0)
    oneshot = re.compile(args.oneshot, re.I)
    set_dir = os.path.dirname(os.path.abspath(set_path))
    rows = []
    for t in root.find("LiveSet/Tracks"):
        if t.tag != "AudioTrack":
            continue
        tname = name(t)
        row = {"track": t, "name": tname, "clips": [], "notes": [], "delete": False,
               "mode": "oneshot" if oneshot.search(tname) and not args.no_oneshot else "regions"}
        events = arrangement_events(t)
        clips = [c for c in (events if events is not None else []) if c.tag == "AudioClip"]
        if val(t, "Freeze", "false") == "true":
            row["notes"].append("frozen, left alone")
            rows.append(row)
            continue
        if not clips:
            rows.append(row)
            continue
        sounding_any = False
        for c in clips:
            entry = {"src": c, "pieces": None}
            if val(c, "Loop/LoopOn") == "true":
                row["notes"].append("looped clip at %s left alone" % fmt_bar(float(val(c, "CurrentStart")), bar))
                sounding_any = True
                row["clips"].append(entry)
                continue
            path = sample_path(c, set_dir)
            if not os.path.exists(path):
                row["notes"].append("missing sample %s, clip left alone" % path)
                sounding_any = True
                row["clips"].append(entry)
                continue
            ct = ClipTime(c, tempo)
            mono, sr = Audio.load(path)
            s0, s1 = sorted((ct.song_to_sec(ct.start), ct.song_to_sec(ct.end)))
            if row["mode"] == "oneshot":
                secs = detect_hits(mono, sr, s0, s1, thr)
                beats = [(max(ct.start, ct.sec_to_song(a)), min(ct.end, ct.sec_to_song(b))) for a, b in secs]
                pieces = [(a, b) for a, b in beats if b - a > 1e-6]
            else:
                secs = sounding_regions(mono, sr, s0, s1, thr)
                beats = [(ct.sec_to_song(a), ct.sec_to_song(b)) for a, b in secs]
                def peak_db(b0, b1, ct=ct, mono=mono, sr=sr):
                    x0, x1 = sorted((ct.song_to_sec(b0), ct.song_to_sec(b1)))
                    a, b = max(0, int(x0 * sr)), min(len(mono), int(math.ceil(x1 * sr)))
                    pk = mono[a:b].max() if b > a else 0.0
                    return 20 * math.log10(max(float(pk), 1e-9))
                pieces = snap_and_merge(beats, bar, ct.start, ct.end, args.min_gap_bars, peak_db)
            entry["pieces"] = pieces
            entry["ct"] = ct
            if pieces:
                sounding_any = True
            row["clips"].append(entry)
        if not sounding_any:
            if session_has_clips(t):
                row["notes"].append("silent in the arrangement but has Session clips: kept")
            elif references_track(root, t.get("Id")):
                row["notes"].append("silent but another track takes input from it: kept")
            elif args.keep_silent_tracks:
                row["notes"].append("silent (kept: --keep-silent-tracks)")
            else:
                row["delete"] = True
        rows.append(row)
    return rows, tempo, bar


def apply(root, rows):
    tracks_el = root.find("LiveSet/Tracks")
    for row in rows:
        t = row["track"]
        if row["delete"]:
            tracks_el.remove(t)
            continue
        events = arrangement_events(t)
        if events is None:
            continue
        next_id = max([int(c.get("Id", "0")) for c in events] + [0]) + 1
        new_children = []
        for entry in row["clips"]:
            if entry["pieces"] is None:
                new_children.append(entry["src"])
                continue
            for b0, b1 in entry["pieces"]:
                new_children.append(make_clip(entry["src"], entry["ct"], b0, b1, next_id,
                                              no_fades=row["mode"] == "oneshot"))
                next_id += 1
        for c in list(events):
            if c.tag == "AudioClip":
                events.remove(c)
        for c in sorted(new_children, key=lambda c: float(val(c, "CurrentStart"))):
            events.append(c)


def print_plan(rows, tempo, bar):
    print("tempo %g BPM, bar = %g beats" % (tempo, bar))
    for r in rows:
        if r["delete"]:
            print("  DELETE  %s  (silent)" % r["name"])
            continue
        if not r["clips"]:
            print("  -       %s  (no arrangement clips)" % r["name"])
            continue
        n_in = len(r["clips"])
        pieces = [p for e in r["clips"] if e["pieces"] for p in e["pieces"]]
        kept = sum(1 for e in r["clips"] if e["pieces"] is None)
        if r["mode"] == "oneshot":
            desc = "%d hits, no fade-in" % len(pieces)
        else:
            desc = ", ".join("%s-%s" % (fmt_bar(a, bar), fmt_bar(b, bar)) for a, b in pieces) or "nothing"
        extra = (" + %d untouched" % kept) if kept else ""
        print("  %-7s %s  %d clip(s) -> %s%s" % (r["mode"].upper()[:7], r["name"], n_in, desc, extra))
        for n in r["notes"]:
            print("            note: %s" % n)


# ---------------------------------------------------------------------- cli


def default_output(path):
    base, ext = os.path.splitext(path)
    return base + " CLEAN" + (ext or ".als")


def build_parser():
    p = argparse.ArgumentParser(prog="alskit stems", description="Build a Live set from a folder of stems, and remove silence from stems in a set.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, positional="als"):
        if positional:
            sp.add_argument(positional)
        sp.add_argument("--threshold", type=float, default=-60.0,
                        help="dBFS below which audio counts as silence (default -60)")
        sp.add_argument("--min-gap-bars", type=float, default=2.0,
                        help="silent gaps shorter than this stay inside one clip (default 2)")
        sp.add_argument("--oneshot", default=DEFAULT_ONESHOT,
                        help="regex on track names split into one clip per hit")
        sp.add_argument("--no-oneshot", action="store_true", help="treat every track as regions")
        sp.add_argument("--keep-silent-tracks", action="store_true")

    common(sub.add_parser("scan", help="show what would change"))
    r = sub.add_parser("run", help="write <name> CLEAN.als")
    common(r)
    r.add_argument("-o", "--output")
    r.add_argument("--dry-run", action="store_true")
    b = sub.add_parser("build", help="make a new set from a folder of stems, then clean it")
    b.add_argument("folder")
    common(b, positional=None)
    b.add_argument("-o", "--output", help="output .als (default: the project that holds the stems, "
                                          "else <out-dir>/<folder> Project/<folder>.als)")
    b.add_argument("--out-dir", help="where a new project folder goes (default: next to the stem folder)")
    b.add_argument("--project", help="existing Live project to fork into: the stems move to "
                                     "<project>/Samples/Stems/<folder> and the set is written in the project root")
    b.add_argument("--bpm", type=float, help="override the tempo (default: from the names, else detected)")
    b.add_argument("--at-bar", type=int, default=9, help="bar where the music starts: the first sound, snapped to the beat grid (default 9, leaving 8 bars for anything that comes in early)")
    b.add_argument("--template", help="Live set to start from (default: your User Library default set, else the empty set of your Live install)")
    b.add_argument("--no-clean", action="store_true", help="only build, keep the stems whole")
    return p


def is_project(path):
    return os.path.isdir(os.path.join(path, "Ableton Project Info"))


def project_holding(folder):
    """The Live project whose Samples folder contains `folder`, or None."""
    d = os.path.dirname(folder)
    while d != os.path.dirname(d):
        if os.path.basename(d) == "Samples" and is_project(os.path.dirname(d)):
            return os.path.dirname(d)
        d = os.path.dirname(d)
    return None


def build_main(args):
    import shutil
    from . import stembuild
    folder = os.path.abspath(args.folder.rstrip("/"))
    title = os.path.basename(folder)
    project = project_holding(folder)
    if args.project:
        target = os.path.abspath(args.project.rstrip("/"))
        if not is_project(target):
            raise StemCleanError("%s is not a Live project (no 'Ableton Project Info')" % target)
        if project != target:
            dest = os.path.join(target, "Samples", "Stems", title)
            if os.path.exists(dest):
                raise StemCleanError("%s already exists" % dest)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(folder, dest)
            print("moved stems to %s" % dest)
            folder = dest
        project = target
    if args.output:
        out = args.output
    elif project:
        out = os.path.join(project, "%s.als" % title)
    else:
        out = os.path.join(args.out_dir or os.path.dirname(folder), "%s Project" % title, "%s.als" % title)
    if os.path.exists(out):
        raise StemCleanError("%s already exists" % out)
    from . import paths
    template = args.template or paths.default_template()
    if not template:
        raise StemCleanError("no Live template found; pass --template <set.als> (looked in: %s)"
                             % ", ".join(paths.template_candidates()))
    builtin = not args.template and "Builtin" in template
    print("template: %s%s" % (template, " (empty set from the Live install)" if builtin else ""))
    root, rep = stembuild.build(folder, template=template, bpm=args.bpm, at_bar=args.at_bar,
                                drop_empty_midi=builtin)
    _, bar = tempo_and_bar(root)
    print("%d stems, %g BPM (%s; detected %g)" % (rep["stems"], rep["bpm"], rep["bpm_source"], rep["bpm_detected"]))
    if rep.get("bpm_warning"):
        print("  warning: " + rep["bpm_warning"])
    off = rep["downbeat_offset_sec"]
    print("beat grid %.1f ms into the files; music starts %.1f ms in (grid %.1f ms) and lands on bar %d; "
          "clips start at bar %s" % (off * 1000, rep["music_start_sec"] * 1000, rep["music_start_grid_sec"] * 1000,
                                     args.at_bar, fmt_bar(rep["clip_start_beats"], bar)))
    for k in ("downbeat_warning", "start_warning"):
        if rep.get(k):
            print("  warning: " + rep[k])
    if not args.no_clean:
        rows, tempo, bar = plan(root, out, args)
        print_plan(rows, tempo, bar)
        apply(root, rows)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if not project:
        # without it Live refuses Cmd+S ("located outside of a Project folder")
        os.makedirs(os.path.join(os.path.dirname(out), "Ableton Project Info"), exist_ok=True)
    save_set(root, out)
    print("wrote %s" % out)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "build":
            build_main(args)
            return 0
        root = load_set(args.als)
        rows, tempo, bar = plan(root, args.als, args)
        print_plan(rows, tempo, bar)
        if args.cmd == "scan" or args.dry_run:
            return 0
        out = args.output or default_output(args.als)
        if os.path.abspath(out) == os.path.abspath(args.als):
            raise StemCleanError("output would overwrite the input set")
        apply(root, rows)
        save_set(root, out)
        print("wrote %s" % out)
        return 0
    except StemCleanError as e:
        print("error: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
