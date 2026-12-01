"""Cut test stem folders out of a stem set with known tempo/grid:
segment start s0 (seconds) and resample factor r. Expected tempo = bpm*r,
expected downbeat offset = (-s0 mod bar) / r."""
import os, sys
import numpy as np, soundfile as sf
from scipy.signal import resample_poly

src, out, s0, dur, up, down = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
os.makedirs(out, exist_ok=True)
for f in sorted(os.listdir(src)):
    if not f.endswith(".wav"):
        continue
    y, sr = sf.read(os.path.join(src, f), dtype="float32", always_2d=True)
    a = int(s0 * sr)
    seg = y[max(0, a):a + int(dur * sr)]
    if a < 0:
        seg = np.vstack([np.zeros((-a, y.shape[1]), np.float32), seg])
    if up != down:
        seg = resample_poly(seg, up, down, axis=0).astype(np.float32)   # played at sr: tempo * down/up
    sf.write(os.path.join(out, f), seg, sr)
print(out)
