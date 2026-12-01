"""Creates throw-away demo material in /tmp/alskit-demo for the terminal GIF:
a stem folder with a known tempo and downbeat, and a messy set to tidy."""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))
import fixtures as fx  # noqa: E402
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
from test_stems import SR, hat, kick, place  # noqa: E402

root = "/tmp/alskit-demo"
shutil.rmtree(root, ignore_errors=True)
stems = os.path.join(root, "Night Drive stems")
os.makedirs(stems)

bpm, offset, bars = 124.0, 0.52, 24
beat = 60.0 / bpm
n = int((offset + bars * 4 * beat + 2) * SR)
kicks = [offset + i * beat for i in range(bars * 4)]
hats = [offset + (i + 0.5) * beat for i in range(bars * 4) if not 32 <= i < 64]
sub = [offset + i * 4 * beat for i in range(bars)]
t = np.arange(n) / SR
bass = (0.4 * np.sin(2 * np.pi * 55 * t)).astype(np.float32)
bass[: int((offset + 32 * beat) * SR)] = 0  # bass comes in at bar 9
sf.write(os.path.join(stems, "Kick.wav"), place(n, kicks, kick()), SR)
sf.write(os.path.join(stems, "Hats.wav"), place(n, hats, hat()), SR)
sf.write(os.path.join(stems, "Kick Sub.wav"), place(n, sub, kick() * 0.8), SR)
sf.write(os.path.join(stems, "Bass.wav"), bass, SR)
sf.write(os.path.join(stems, "Unused FX.wav"), np.zeros(n, np.float32), SR)

G = "AudioOut/GroupTrack"
fx.write(fx.live_set([
    fx.track("GroupTrack", 10, "Drop", vol=0.7079),
    fx.track("AudioTrack", 11, "Pad wide", group=10, out=G, clips=[(0, 64)]),
    fx.track("AudioTrack", 12, "Kick 909", group=10, out=G, clips=[(0, 64)]),
    fx.track("AudioTrack", 13, "Riser 8bar", clips=[(56, 64)]),
    fx.track("AudioTrack", 14, "old take", on=False, clips=[(0, 64)]),
    fx.track("AudioTrack", 15, "Sub Bass", clips=[(0, 64)]),
    fx.track("AudioTrack", 16, "Audio 7", clips=[]),
    fx.track("AudioTrack", 17, "Lead Vox", clips=[(16, 64)]),
]), os.path.join(root, "Night Drive.als"))
