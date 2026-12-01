"""Synthetic stems with a known tempo and first downbeat."""

import os
import tempfile
import unittest

np = None
try:
    import numpy as np
    import soundfile as sf
except ImportError:  # pragma: no cover
    pass

SR = 44100


def kick(sr=SR):
    t = np.arange(int(0.25 * sr)) / sr
    return (0.9 * np.sin(2 * np.pi * (50 + 100 * np.exp(-t * 30)) * t) * np.exp(-t * 12)).astype(np.float32)


def hat(sr=SR, seed=0):
    n = int(0.04 * sr)
    rng = np.random.default_rng(seed)
    return (0.3 * rng.standard_normal(n) * np.exp(-np.arange(n) / (0.008 * sr))).astype(np.float32)


def place(length, hits, sound):
    y = np.zeros(length, np.float32)
    for s in hits:
        a = int(round(s * SR))
        b = min(length, a + len(sound))
        if 0 <= a < length:
            y[a:b] += sound[:b - a]
    return y


@unittest.skipIf(np is None, "numpy and soundfile needed")
class Stems(unittest.TestCase):
    BPM = 124.0
    OFFSET = 0.4387  # first downbeat this many seconds into every file

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.tmp.name, "My Song stems")
        os.makedirs(self.folder)
        beat = 60.0 / self.BPM
        bars = 16
        length = int((self.OFFSET + bars * 4 * beat + 2) * SR)
        kicks = [self.OFFSET + i * beat for i in range(bars * 4)]
        # a crash on every downbeat makes beat 1 of the bar unambiguous
        crashes = [self.OFFSET + i * 4 * beat for i in range(bars)]
        # hats on the off-beats, but silent for bars 5-12 (a gap to remove)
        hats = [self.OFFSET + (i + 0.5) * beat for i in range(bars * 4) if not 16 <= i < 48]
        sf.write(os.path.join(self.folder, "Kick.wav"), place(length, kicks, kick()), SR)
        sf.write(os.path.join(self.folder, "Hats.wav"), place(length, hats, hat()), SR)
        sf.write(os.path.join(self.folder, "Kick Sub.wav"), place(length, crashes, kick() * 0.8), SR)
        sf.write(os.path.join(self.folder, "Silent FX.wav"), np.zeros(length, np.float32), SR)

    def tearDown(self):
        self.tmp.cleanup()

    def test_detect_bpm_and_downbeat(self):
        from alskit import stembuild as sb
        stems = sb.list_stems(self.folder)
        y = sb.mix(stems, sb.DRUM_PATTERN)
        bpm = sb.detect_bpm(y, SR)
        self.assertAlmostEqual(bpm, self.BPM, delta=0.5)

    def test_build_places_downbeat_on_bar(self):
        from alskit import paths
        from alskit import stemclean as sc
        template = paths.default_template()
        if not template:
            self.skipTest("no Live template on this machine")
        out = os.path.join(self.tmp.name, "out", "Song.als")
        code = sc.main(["build", self.folder, "-o", out, "--template", template])
        self.assertEqual(code or 0, 0)
        root = sc.load_set(out)
        tempo, bar = sc.tempo_and_bar(root)
        self.assertAlmostEqual(tempo, self.BPM, delta=0.5)
        names = [sc.name(t) for t in root.find("LiveSet/Tracks") if t.tag == "AudioTrack"]
        self.assertIn("Kick", names)
        self.assertNotIn("Silent FX", names)  # silent stem removed
        tracks = {sc.name(t): t for t in root.find("LiveSet/Tracks") if t.tag == "AudioTrack"}
        kick_clips = sc.arrangement_events(tracks["Kick"]).findall("AudioClip")
        self.assertGreater(len(kick_clips), 32)  # one clip per hit
        first = min(float(c.get("Time")) for c in kick_clips)
        # the first sound lands on the default start bar 9
        self.assertAlmostEqual(first, 8 * bar, delta=0.02)
        hat_clips = sc.arrangement_events(tracks["Hats"]).findall("AudioClip")
        self.assertEqual(len(hat_clips), 2)  # the 8-bar gap is cut out

    def test_build_from_the_live_install_template(self):
        from alskit import paths
        from alskit import stemclean as sc
        builtin = next((paths.builtin_template(i) for i in paths.live_installs() if paths.builtin_template(i)), None)
        if not builtin:
            self.skipTest("no Live install on this machine")
        out = os.path.join(self.tmp.name, "out2", "Song.als")
        # no --template: point the User Library somewhere empty so the install's set is used
        os.environ["ALSKIT_USER_LIBRARY"] = os.path.join(self.tmp.name, "nolib")
        try:
            self.assertEqual(sc.main(["build", self.folder, "-o", out]) or 0, 0)
        finally:
            del os.environ["ALSKIT_USER_LIBRARY"]
        root = sc.load_set(out)
        kinds = [t.tag for t in root.find("LiveSet/Tracks")]
        self.assertNotIn("MidiTrack", kinds)  # the install's empty MIDI tracks are dropped
        self.assertEqual(sorted(sc.name(t) for t in root.find("LiveSet/Tracks") if t.tag == "AudioTrack"),
                         ["Hats", "Kick", "Kick Sub"])


if __name__ == "__main__":
    unittest.main()


def test_music_start_finds_first_sound():
    import numpy as np
    from alskit.stembuild import music_start
    sr = 44100
    y = np.zeros(sr * 2, dtype=np.float32)
    y[int(sr * 0.5):] = 0.1  # silence, then sound from 0.5 s
    assert abs(music_start(y, sr) - 0.5) < 0.001
    assert music_start(np.zeros(sr, dtype=np.float32), sr) == 0.0
