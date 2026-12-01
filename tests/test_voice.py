"""alskit voice: converted audio replaces the samples on a copy of the track, clip for clip."""

import os
import shlex
import sys
import tempfile
import textwrap
import unittest
import xml.etree.ElementTree as ET

import fixtures as fx
from alskit import stemclean as sc
from alskit import voice

try:
    import numpy as np
    import soundfile as sf
except ImportError:  # pragma: no cover
    np = None

SR = 44100


def add_sample(clip, path, frames, sr=SR):
    ref = ET.SubElement(clip, "SampleRef")
    fr = ET.SubElement(ref, "FileRef")
    for tag, v in (("RelativePathType", "0"), ("RelativePath", ""), ("Path", path),
                   ("OriginalFileSize", "1"), ("OriginalCrc", "77")):
        ET.SubElement(fr, tag, Value=v)
    for tag, v in (("LastModDate", "0"), ("DefaultDuration", frames), ("DefaultSampleRate", sr)):
        ET.SubElement(ref, tag, Value=str(v))
    wm = ET.SubElement(clip, "WarpMarkers")
    ET.SubElement(wm, "WarpMarker", Id="0", SecTime="0.5", BeatTime="4")


@unittest.skipIf(np is None, "needs numpy and soundfile")
class Voice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.set = os.path.join(d, "Song.als")
        self.vox = os.path.join(d, "Samples", "Recorded", "vox take.wav")
        os.makedirs(os.path.dirname(self.vox))
        self.frames = SR * 2
        sf.write(self.vox, 0.1 * np.ones((self.frames, 2), dtype="float32"), SR)
        # fake converter: halves the level, drops 10 ms at the end (like a frame hop would)
        self.conv = os.path.join(d, "conv.py")
        with open(self.conv, "w") as f:
            f.write(textwrap.dedent("""
                import sys, soundfile as sf
                y, sr = sf.read(sys.argv[1], dtype="float32")
                sf.write(sys.argv[2], 0.5 * y[: len(y) - sr // 100], sr)
            """))
        self.cmd = "%s %s {in} {out}" % (shlex.quote(sys.executable), shlex.quote(self.conv))

    def tearDown(self):
        self.tmp.cleanup()

    def make_set(self):
        t = fx.track("AudioTrack", 1, "Lead Vox", clips=[(0, 8), (16, 24)])
        for c in t.iter("AudioClip"):
            add_sample(c, self.vox, self.frames)
        fx.write(fx.live_set([t, fx.track("AudioTrack", 2, "Kick", clips=[(0, 4)])]), self.set)

    def run_tool(self, *extra):
        args = voice.build_parser().parse_args(["run", self.set, "--track", "lead vox", "--cmd", self.cmd] + list(extra))
        return voice.run(args)

    def test_copy_plays_converted_file_at_same_positions(self):
        self.make_set()
        rep = self.run_tool("--tag", "B")
        root = sc.load_set(rep["output"])
        tracks = list(root.find("LiveSet/Tracks"))
        self.assertEqual([sc.name(t) for t in tracks], ["Lead Vox", "Lead Vox B", "Kick"])
        orig, dup = tracks[0], tracks[1]
        self.assertEqual(sc.val(orig, "DeviceChain/Mixer/Speaker/Manual"), "false")
        self.assertNotEqual(orig.get("Id"), dup.get("Id"))
        a = [(c.get("Time"), sc.val(c, "CurrentEnd")) for c in orig.iter("AudioClip")]
        b = [(c.get("Time"), sc.val(c, "CurrentEnd")) for c in dup.iter("AudioClip")]
        self.assertEqual(a, b)
        conv = os.path.join(self.tmp.name, "Samples", "Processed", "Voice", "vox take B.wav")
        for c in dup.iter("AudioClip"):
            self.assertEqual(sc.val(c, "SampleRef/FileRef/Path"), conv)
            self.assertEqual(sc.val(c, "SampleRef/FileRef/RelativePathType"), "3")
            self.assertEqual(sc.val(c, "SampleRef/FileRef/RelativePath"), "Samples/Processed/Voice/vox take B.wav")
            self.assertEqual(sc.val(c, "SampleRef/DefaultDuration"), str(self.frames))
            self.assertEqual(c.find("WarpMarkers/WarpMarker").get("SecTime"), "0.5")
        # the converter's 10 ms shortfall is padded back: same length as the source
        self.assertEqual(sf.info(conv).frames, self.frames)
        self.assertEqual(sc.validate(root), [])
        # original set untouched
        self.assertEqual(sc.val(sc.load_set(self.set).find("LiveSet/Tracks")[0], "DeviceChain/Mixer/Speaker/Manual"), "true")

    def test_refuses_converter_that_changes_length(self):
        with open(self.conv, "w") as f:
            f.write("import sys, soundfile as sf\ny, sr = sf.read(sys.argv[1])\nsf.write(sys.argv[2], y[: len(y) // 2], sr)\n")
        self.make_set()
        with self.assertRaises(voice.VoiceError):
            self.run_tool()
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "Song voice.als")))

    def test_missing_sample_and_bad_template(self):
        self.make_set()
        with self.assertRaises(voice.VoiceError):
            voice.command_for("conv {in}", "a", "b")
        os.remove(self.vox)
        with self.assertRaises(voice.VoiceError):
            self.run_tool()

    def test_never_overwrites(self):
        self.make_set()
        self.run_tool()
        with self.assertRaises(voice.VoiceError):
            self.run_tool()


class VoiceSetup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = os.environ.get("ALSKIT_CONFIG_DIR")
        os.environ["ALSKIT_CONFIG_DIR"] = self.tmp.name

    def tearDown(self):
        if self.env is None:
            os.environ.pop("ALSKIT_CONFIG_DIR", None)
        else:
            os.environ["ALSKIT_CONFIG_DIR"] = self.env
        self.tmp.cleanup()

    def test_setup_saves_and_placeholders_fill(self):
        from alskit import paths
        voice.main(["setup", "--cmd", "conv -i {in} -o {out} -m {voice} -p {pitch}"])
        self.assertEqual(paths.load_config()["voice_cmd"], "conv -i {in} -o {out} -m {voice} -p {pitch}")
        cmd = voice.command_for(paths.load_config()["voice_cmd"], "a b.wav", "c.wav", "My Voice", -12)
        self.assertEqual(cmd, ["conv", "-i", "a b.wav", "-o", "c.wav", "-m", "My Voice", "-p", "-12"])
        with self.assertRaises(voice.VoiceError):
            voice.command_for("conv {in} {out} {voice}", "a", "b")
        self.assertEqual(voice.main(["setup", "--cmd", "conv {in}"]), 1)

    def test_run_without_converter_says_how_to_set_one(self):
        args = voice.build_parser().parse_args(["run", "x.als", "--track", "v"])
        with self.assertRaises(voice.VoiceError) as e:
            voice.run(args)
        self.assertIn("voice setup", str(e.exception))

    @unittest.skipIf(sys.platform == "win32", "the hook is a bash script")
    def test_doctor_marks_first_run_done(self):
        import subprocess
        from alskit import doctor, paths
        hook = os.path.join(os.path.dirname(__file__), "..", "hooks", "first_run.sh")
        before = subprocess.run(["bash", hook], capture_output=True, text=True, env=dict(os.environ)).stdout
        self.assertIn("not set up", before)
        doctor.main([])
        self.assertTrue(paths.load_config().get("doctor_ran"))
        after = subprocess.run(["bash", hook], capture_output=True, text=True, env=dict(os.environ)).stdout
        self.assertEqual(after, "")


@unittest.skipIf(np is None, "needs numpy and soundfile")
class VoiceStages(Voice):
    """--lead / --dereverb run before the converter, each on the previous stage's output."""

    def setUp(self):
        super().setUp()
        self.calls = []
        test = self

        class FakeSeparators:
            def __init__(self, models):
                pass

            def close(self):
                pass

            def separate(self, stage, src, dst, source):
                test.calls.append((stage, os.path.basename(src)))
                y, sr = sf.read(src, always_2d=True, dtype="float32")
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                sf.write(dst + ".tmp.wav", 0.5 * y[: len(y) - sr // 200], sr)  # 5 ms short
                try:
                    return voice.fit_length(dst + ".tmp.wav", source, dst, stage)
                finally:
                    os.remove(dst + ".tmp.wav")

        self.orig = voice.Separators
        voice.Separators = FakeSeparators

    def tearDown(self):
        voice.Separators = self.orig
        super().tearDown()

    def test_chain_lead_dereverb_convert(self):
        self.make_set()
        rep = self.run_tool("--lead", "--dereverb", "--tag", "B")
        self.assertEqual(self.calls, [("lead", "vox take.wav"), ("dereverb", "vox take lead.wav")])
        root = sc.load_set(rep["output"])
        dup = list(root.find("LiveSet/Tracks"))[1]
        self.assertEqual(sc.name(dup), "Lead Vox lead dry B")
        final = os.path.join(self.tmp.name, "Samples", "Processed", "Voice", "vox take lead dry B.wav")
        for c in dup.iter("AudioClip"):
            self.assertEqual(sc.val(c, "SampleRef/FileRef/Path"), final)
        self.assertEqual(sf.info(final).frames, self.frames)
        # second run reuses every stage
        self.calls.clear()
        os.remove(rep["output"])
        self.run_tool("--lead", "--dereverb", "--tag", "B")
        self.assertEqual(self.calls, [])

    def test_clean_only(self):
        self.make_set()
        args = voice.build_parser().parse_args(["run", self.set, "--track", "Lead Vox", "--dereverb", "--no-convert"])
        rep = voice.run(args)
        dup = list(sc.load_set(rep["output"]).find("LiveSet/Tracks"))[1]
        self.assertEqual(sc.name(dup), "Lead Vox dry")
        self.assertEqual(self.calls, [("dereverb", "vox take.wav")])
        with self.assertRaises(voice.VoiceError):
            voice.run(voice.build_parser().parse_args(["run", self.set, "--track", "Lead Vox", "--no-convert"]))
