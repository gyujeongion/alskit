import os
import tempfile
import unittest

import fixtures as fx
from alskit import mixprep as mp
from alskit import stemprep as sp


class MixPrep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "Song.als")

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, tracks, *extra):
        fx.write(fx.live_set(tracks), self.src)
        args = mp.build_parser().parse_args(["run", self.src] + list(extra))
        args.dry_run = False
        if args.bass_color is not None and args.bass_color < 0:
            args.bass_color = None
        rep = mp.run(args)
        return rep, sp.load_set(rep["output"])

    def names(self, root):
        return [sp.name(t) for t in sp.SetModel(root).tracks]

    def test_order_puts_kick_next_to_bass(self):
        rep, root = self.run_tool([
            fx.track("AudioTrack", 1, "pad", clips=[(0, 16)]),
            fx.track("AudioTrack", 2, "bass 808", clips=[(0, 16)]),
            fx.track("AudioTrack", 3, "snare", clips=[(0, 16)]),
            fx.track("AudioTrack", 4, "riser", clips=[(0, 16)]),
            fx.track("AudioTrack", 5, "Kick A", clips=[(0, 16)]),
            fx.track("AudioTrack", 6, "lead vox", clips=[(0, 16)]),
        ])
        self.assertEqual(self.names(root), ["lead vox", "kick", "bass 808", "snare", "pad", "riser"])
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "Song mix.als")))

    def test_custom_order(self):
        _, root = self.run_tool([
            fx.track("AudioTrack", 1, "bass", clips=[(0, 16)]),
            fx.track("AudioTrack", 2, "kick", clips=[(0, 16)]),
            fx.track("AudioTrack", 3, "vox", clips=[(0, 16)]),
        ], "--order", "kick,bass,drums,inst,fx,vocal")
        self.assertEqual(self.names(root), ["kick", "bass", "vox"])

    def test_dead_tracks_removed(self):
        rep, root = self.run_tool([
            fx.track("AudioTrack", 1, "kick", clips=[(0, 16)]),
            fx.track("AudioTrack", 2, "old kick", on=False, clips=[(0, 16)]),
            fx.track("AudioTrack", 3, "empty", clips=[]),
        ])
        self.assertEqual(self.names(root), ["kick"])
        self.assertEqual(sorted(d["reason"] for d in rep["deleted"]), ["no clips", "track deactivated"])

    def test_folder_group_dissolved_with_gain(self):
        g = fx.track("GroupTrack", 10, "Drop", vol=0.5)
        rep, root = self.run_tool([
            g,
            fx.track("AudioTrack", 11, "kick", group=10, vol=1.0, clips=[(0, 16)], out="AudioOut/GroupTrack"),
            fx.track("AudioTrack", 12, "pad", group=10, vol=0.5, clips=[(0, 16)], out="AudioOut/GroupTrack"),
        ])
        m = sp.SetModel(root)
        self.assertFalse(m.groups())
        vols = {sp.name(t): sp.volume(t) for t in m.tracks}
        self.assertAlmostEqual(vols["kick"], 0.5)
        self.assertAlmostEqual(vols["pad"], 0.25)

    def test_original_untouched_and_no_overwrite(self):
        tracks = [fx.track("AudioTrack", 1, "kick", clips=[(0, 16)])]
        self.run_tool(tracks)
        with open(self.src, "rb") as f:
            before = f.read()
        args = mp.build_parser().parse_args(["run", self.src])
        args.dry_run = False
        with self.assertRaises(mp.MixPrepError):
            mp.run(args)
        with open(self.src, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_bad_order_rejected(self):
        with self.assertRaises(SystemExit):
            mp.build_parser().parse_args(["run", "x.als", "--order", "kick,bass"])


if __name__ == "__main__":
    unittest.main()
