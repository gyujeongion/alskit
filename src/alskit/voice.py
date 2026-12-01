"""Clean up and convert a vocal, then put the result back in the set at the same place.

Every source file a track's clips play is processed whole, in this order:
  --lead      remove backing vocals / chorus, keep the lead (separation model)
  --dereverb  remove reverb (separation model)
  convert     your voice converter command (RVC or any file-in, file-out tool)
Separation runs on this machine with python-audio-separator ('alskit[separate]');
conversion runs the command you give or saved with 'alskit voice setup'.

The track is duplicated next to the original and each clip of the copy points
at the processed file. Clip positions, start/end, loops, warp markers, fades,
gain and comp lanes stay exactly as they were. The original track is switched
off for A/B.

  alskit voice plan Song.als --track "Lead Vox" --lead --dereverb
  alskit voice run  Song.als --track "Lead Vox" --lead --dereverb --voice my_model.pth
  alskit voice run  Song.als --track "Lead Vox" --dereverb --no-convert

Writes "<set> voice.als" and never overwrites. Processed files go to
<project>/Samples/Processed/Voice/ and are reused on the next run unless
--force.
"""

import argparse
import copy
import os
import re
import shlex
import subprocess
import sys

from . import paths
from . import stemclean as sc

# a converter may round the length (frame hop); more than this means it
# trimmed or padded the audio and the timing could not be trusted
MAX_LENGTH_DRIFT_SEC = 0.25


class VoiceError(sc.StemCleanError):
    pass


def _sf():
    try:
        import soundfile
    except ImportError:
        raise VoiceError("'alskit voice' reads audio and needs soundfile and numpy: pip install 'alskit[audio]'")
    return soundfile


# ------------------------------------------------------------------ the set


def audio_tracks(root):
    return [t for t in root.find("LiveSet/Tracks") if t.tag == "AudioTrack"]


def find_tracks(root, specs):
    tracks = audio_tracks(root)
    out = []
    for spec in specs:
        if spec.startswith("#"):
            hit = [t for t in tracks if t.get("Id") == spec[1:]]
        else:
            hit = [t for t in tracks if sc.name(t).strip().lower() == spec.strip().lower()]
        if not hit:
            raise VoiceError("no audio track %r (audio tracks: %s)" % (spec, ", ".join(sc.name(t) for t in tracks)))
        if len(hit) > 1:
            raise VoiceError("%r matches %d tracks; use #id (%s)"
                             % (spec, len(hit), ", ".join("#" + t.get("Id") for t in hit)))
        t = hit[0]
        if sc.val(t, "Freeze", "false") == "true":
            raise VoiceError("%s is frozen; unfreeze it in Live and save first" % sc.name(t))
        if t not in out:
            out.append(t)
    return out


def clips_with_samples(track):
    return [c for c in track.iter("AudioClip") if c.find("SampleRef/FileRef") is not None]


def sources(track, set_dir):
    """Ordered unique source files the track plays; raises if one is missing."""
    seen, missing = [], []
    for c in clips_with_samples(track):
        p = sc.sample_path(c, set_dir)
        if not p or not os.path.isfile(p):
            missing.append(p or "(empty path)")
        elif p not in seen:
            seen.append(p)
    if missing:
        raise VoiceError("%s: missing sample(s), run 'alskit relink' first:\n  %s"
                         % (sc.name(track), "\n  ".join(sorted(set(missing)))))
    return seen


def safe_tag(tag):
    return re.sub(r'[\\/:*?"<>|]+', "_", tag).strip() or "voice"


def stage_path(src, set_dir, labels):
    base = os.path.splitext(os.path.basename(src))[0]
    return os.path.join(set_dir, "Samples", "Processed", "Voice",
                        "%s %s.wav" % (base, " ".join(safe_tag(l) for l in labels)))


def converted_path(src, set_dir, tag):
    return stage_path(src, set_dir, [tag])


def new_track_id(root):
    ids = [int(t.get("Id")) for t in root.find("LiveSet/Tracks")]
    return str(max(ids + [0]) + 1)


def set_track_name(t, new):
    sc.set_val(t, "Name/EffectiveName", new)
    sc.set_val(t, "Name/UserName", new)


def point_clip_at(clip, path, set_dir, frames, sr):
    fr = clip.find("SampleRef/FileRef")
    sc.set_val(fr, "RelativePathType", "3")
    sc.set_val(fr, "RelativePath", os.path.relpath(path, set_dir).replace(os.sep, "/"))
    sc.set_val(fr, "Path", path)
    sc.set_val(fr, "OriginalFileSize", str(os.path.getsize(path)))
    if fr.find("OriginalCrc") is not None:
        sc.set_val(fr, "OriginalCrc", "0")
    ref = clip.find("SampleRef")
    for tag, v in (("LastModDate", int(os.path.getmtime(path))), ("DefaultDuration", frames),
                   ("DefaultSampleRate", sr)):
        if ref.find(tag) is not None:
            sc.set_val(ref, tag, str(v))


# ---------------------------------------------------------------- converting


PLACEHOLDERS = ("{in}", "{out}", "{voice}", "{pitch}")


def check_template(template):
    if "{in}" not in template or "{out}" not in template:
        raise VoiceError("the converter command needs both {in} and {out}, e.g. 'conv --input {in} --output {out}'")
    try:
        shlex.split(template)
    except ValueError as e:
        raise VoiceError("cannot parse the converter command: %s" % e)


def command_for(template, src, dst, voice=None, pitch=0):
    check_template(template)
    if "{voice}" in template and not voice:
        raise VoiceError("the converter command uses {voice}: pass --voice <model>")
    values = {"{in}": src, "{out}": dst, "{voice}": voice or "", "{pitch}": "%d" % pitch}
    out = []
    for part in shlex.split(template):
        for k, v in values.items():
            part = part.replace(k, v)
        out.append(part)
    return out


def fit_length(produced, source, dst, what):
    """Write `produced` to `dst` at exactly the source's length (in seconds), or refuse."""
    sf = _sf()
    import numpy as np
    info = sf.info(source)
    y, sr = sf.read(produced, always_2d=True, dtype="float32")
    want = int(round(info.frames * sr / float(info.samplerate)))
    drift = abs(len(y) - want) / float(sr)
    if drift > MAX_LENGTH_DRIFT_SEC:
        raise VoiceError("%s output for %s is %.2f s %s than the source; it must keep the length "
                         "(no trimming of silence)" % (what, os.path.basename(source), drift,
                                                       "shorter" if len(y) < want else "longer"))
    if len(y) < want:
        y = np.concatenate([y, np.zeros((want - len(y), y.shape[1]), dtype=y.dtype)])
    sf.write(dst, y[:want], sr, subtype="PCM_24")
    return want, sr, drift


def convert(template, src, dst, voice=None, pitch=0, source=None):
    """Run the converter into a temp file, match the source length, then move into place."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst[:-4] + ".converting.wav"
    if os.path.exists(tmp):
        os.remove(tmp)
    r = subprocess.run(command_for(template, src, tmp, voice, pitch))
    if r.returncode != 0:
        raise VoiceError("converter exited with %d for %s" % (r.returncode, src))
    if not os.path.isfile(tmp) or os.path.getsize(tmp) == 0:
        raise VoiceError("converter wrote nothing to {out} for %s" % src)
    try:
        return fit_length(tmp, source or src, dst, "converter")
    finally:
        os.remove(tmp)


# ------------------------------------------------------------- separation

# (model file in the python-audio-separator registry, stem to keep). Weights are
# downloaded by audio-separator on first use; check each model's licence.
SEPARATION = {
    "lead": ("mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt", "Vocals"),
    "dereverb": ("dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt", "noreverb"),
}
LABELS = {"lead": "lead", "dereverb": "dry"}


class Separators:
    """One loaded audio-separator model per stage, created on first use, writing into one work folder."""

    def __init__(self, models):
        import tempfile
        self.models = models
        self.loaded = {}
        self.work = tempfile.mkdtemp(prefix="alskit-sep-")

    def close(self):
        import shutil
        shutil.rmtree(self.work, ignore_errors=True)

    def _separator(self, stage):
        if stage in self.loaded:
            return self.loaded[stage]
        import logging
        try:
            from audio_separator.separator import Separator
        except ImportError as e:
            raise VoiceError("--%s needs python-audio-separator (about 2 GB with torch): "
                             "pip install 'alskit[separate]' (%s)" % (stage, e))
        model, stem = self.models[stage]
        sep = Separator(output_dir=self.work, model_file_dir=paths.model_dir(), output_format="WAV",
                        output_single_stem=stem, log_level=logging.WARNING)
        sep.load_model(model)
        self.loaded[stage] = sep
        return sep

    def separate(self, stage, src, dst, source):
        sep = self._separator(stage)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        files = [f if os.path.isabs(f) else os.path.join(self.work, f) for f in sep.separate(src)]
        try:
            files = [f for f in files if os.path.isfile(f)]
            if len(files) != 1:
                raise VoiceError("%s: expected one '%s' file from %s, got %s"
                                 % (stage, self.models[stage][1], self.models[stage][0], files))
            return fit_length(files[0], source, dst, stage)
        finally:
            for f in files:
                if os.path.isfile(f):
                    os.remove(f)


# -------------------------------------------------------------------- run


def default_output(path):
    stem, _ = os.path.splitext(path)
    return stem + " voice.als"


def stages_of(args):
    """Ordered stages: [(kind, label)], kind is 'lead', 'dereverb' or 'convert'."""
    out = [(k, LABELS[k]) for k in ("lead", "dereverb") if getattr(args, k, False)]
    if not getattr(args, "no_convert", False):
        out.append(("convert", args.tag))
    if not out:
        raise VoiceError("nothing to do: --no-convert needs --lead and/or --dereverb")
    return out


def plan(root, set_dir, tracks, stages):
    rows = []
    for t in tracks:
        files = []
        for src in sources(t, set_dir):
            chain, labels = [], []
            for kind, label in stages:
                labels.append(label)
                path = stage_path(src, set_dir, labels)
                chain.append({"stage": kind, "path": path, "exists": os.path.exists(path)})
            files.append({"source": src, "chain": chain, "final": chain[-1]["path"]})
        rows.append({"track": sc.name(t), "id": t.get("Id"), "clips": len(clips_with_samples(t)), "files": files})
    return rows


def print_plan(rows, suffix):
    for r in rows:
        print("%s (#%s): %d clip(s), %d source file(s) -> new track %r"
              % (r["track"], r["id"], r["clips"], len(r["files"]), "%s %s" % (r["track"], suffix)))
        for f in r["files"]:
            print("  %s" % f["source"])
            for step in f["chain"]:
                print("    %-8s -> %s%s" % (step["stage"], step["path"], "  (exists, reused)" if step["exists"] else ""))


def setup(args):
    if args.show or not args.convert:
        cmd = paths.load_config().get("voice_cmd")
        print(cmd or "no converter set. Example:\n  alskit voice setup --cmd 'my-converter --input {in} --output {out} "
                     "--model {voice} --pitch {pitch}'")
        return {"voice_cmd": cmd}
    check_template(args.convert)
    paths.save_config(voice_cmd=args.convert)
    print("saved to %s:\n  %s" % (paths.config_path(), args.convert))
    return {"voice_cmd": args.convert}


def run(args):
    if args.cmd == "setup":
        return setup(args)
    converting = not getattr(args, "no_convert", False)
    template = getattr(args, "convert", None) or paths.load_config().get("voice_cmd")
    if args.cmd == "run" and converting:
        if not template:
            raise VoiceError("no converter: pass --cmd, or save one once with: alskit voice setup --cmd "
                             "'<converter> ... {in} ... {out}' (or --no-convert to only clean up)")
        check_template(template)
    voice_name = os.path.splitext(os.path.basename(getattr(args, "voice", None) or ""))[0]
    args.tag = args.tag or voice_name or "voice"
    stages = stages_of(args)
    suffix = " ".join(label for _, label in stages)
    src_set = os.path.abspath(args.als)
    set_dir = os.path.dirname(src_set)
    root = sc.load_set(src_set)
    tracks = find_tracks(root, args.track)
    rows = plan(root, set_dir, tracks, stages)
    print_plan(rows, suffix)
    if args.cmd == "plan":
        return {"rows": rows}

    out = os.path.abspath(args.out) if args.out else default_output(src_set)
    if os.path.exists(out):
        raise VoiceError("%s already exists" % out)
    if os.path.dirname(out) != set_dir:
        raise VoiceError("write the new set next to the original (relative sample paths): %s" % set_dir)

    seps = Separators(dict(SEPARATION, lead=(args.lead_model or SEPARATION["lead"][0], SEPARATION["lead"][1]),
                           dereverb=(args.dereverb_model or SEPARATION["dereverb"][0], SEPARATION["dereverb"][1])))
    done = {}
    try:
        for r in rows:
            for f in r["files"]:
                if f["source"] in done:
                    continue
                cur, redo = f["source"], args.force
                for step in f["chain"]:
                    if step["exists"] and not redo:
                        cur = step["path"]
                        continue
                    redo = True  # everything after a redone stage is redone too
                    print("%s %s" % (step["stage"], os.path.basename(f["source"])), flush=True)
                    if step["stage"] == "convert":
                        _, _, drift = convert(template, cur, step["path"], args.voice, args.pitch, source=f["source"])
                    else:
                        _, _, drift = seps.separate(step["stage"], cur, step["path"], f["source"])
                    if drift > 0.001:
                        print("  length off by %.1f ms, matched to the source" % (drift * 1000))
                    cur = step["path"]
                info = _sf().info(cur)
                done[f["source"]] = (cur, info.frames, info.samplerate)
    finally:
        seps.close()

    ids = sc.Ids(root)
    tracks_el = root.find("LiveSet/Tracks")
    for t in tracks:
        dup = copy.deepcopy(t)
        dup.set("Id", new_track_id(root))
        ids.reid(dup)
        set_track_name(dup, "%s %s" % (sc.name(t), suffix))
        for c in clips_with_samples(dup):
            path, frames, sr = done[sc.sample_path(c, set_dir)]
            point_clip_at(c, path, set_dir, frames, sr)
        tracks_el.insert(list(tracks_el).index(t) + 1, dup)
        if not args.keep_on:
            sc.set_val(t, "DeviceChain/Mixer/Speaker/Manual", "false")
    ids.commit()
    sc.save_set(root, out)
    print("wrote %s" % out)
    return {"rows": rows, "output": out}


def build_parser():
    p = argparse.ArgumentParser(prog="alskit voice", description=(
        "Clean up (--lead, --dereverb) and convert the voice on audio tracks, and put the result on a copy of "
        "each track, clip for clip, in a new set."))
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run"):
        sp = sub.add_parser(name)
        sp.add_argument("als")
        sp.add_argument("--track", action="append", required=True,
                        help="audio track name or #id (repeat for several)")
        sp.add_argument("--tag", help="name of the conversion in track and file names (default: the --voice name, else 'voice')")
        sp.add_argument("--lead", action="store_true", help="first remove backing vocals / chorus, keep the lead")
        sp.add_argument("--dereverb", action="store_true", help="remove reverb (after --lead)")
        sp.add_argument("--no-convert", action="store_true", help="only the clean-up stages, no voice conversion")
        sp.add_argument("--voice", help="fills {voice} in the converter command (model name or path)")
    r = sub.choices["run"]
    r.add_argument("--cmd", dest="convert",
                   help="converter command with {in} and {out} (also {voice}, {pitch}); run without a shell. "
                        "Default: the one saved with 'alskit voice setup'")
    r.add_argument("--lead-model", help="audio-separator model for --lead (default %s)" % SEPARATION["lead"][0])
    r.add_argument("--dereverb-model", help="audio-separator model for --dereverb (default %s)" % SEPARATION["dereverb"][0])
    r.add_argument("--pitch", type=int, default=0, help="fills {pitch}: semitones (default 0)")
    s = sub.add_parser("setup", help="save the converter command once, so 'run' needs no --cmd")
    s.add_argument("--cmd", dest="convert", help="converter command with {in} and {out}, optional {voice} {pitch}")
    s.add_argument("--show", action="store_true", help="print the saved command")
    r.add_argument("--out", help="new set path (default: '<set> voice.als' next to the original)")
    r.add_argument("--keep-on", action="store_true", help="leave the original track switched on")
    r.add_argument("--force", action="store_true", help="process again even if the files exist")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        run(args)
    except sc.StemCleanError as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    return 0
