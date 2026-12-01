"""Offline null test: re-render every track of the CLEAN set from its clip XML
(unwarped clips: sample seconds LoopStart..LoopEnd placed at Time) and subtract
the original stem placed where the source set had it. The residual is what the
cleanup removed; it must stay below the silence threshold."""
import gzip, sys
import numpy as np, soundfile as sf
import xml.etree.ElementTree as ET

def tracks(path):
    root = ET.fromstring(gzip.open(path).read())
    tempo = float(root.find("LiveSet/MainTrack/DeviceChain/Mixer/Tempo/Manual").get("Value"))
    out = {}
    for t in root.find("LiveSet/Tracks"):
        if t.tag != "AudioTrack":
            continue
        ev = t.find("DeviceChain/MainSequencer/Sample/ArrangerAutomation/Events")
        clips = []
        for c in ev.findall("AudioClip"):
            g = lambda p: float(c.find(p).get("Value"))
            fades = c.find("Fades")
            clips.append(dict(time=g("CurrentStart"), end=g("CurrentEnd"), ls=g("Loop/LoopStart"),
                              le=g("Loop/LoopEnd"), path=c.find("SampleRef/FileRef/Path").get("Value"),
                              default_fade_in=fades.find("IsDefaultFadeIn").get("Value")))
        out[t.find("Name/EffectiveName").get("Value")] = clips
    return tempo, out

def render(clips, tempo, sr, n):
    buf = np.zeros(n, dtype=np.float64)
    spb = 60 / tempo
    for c in clips:
        data, _ = sf.read(c["path"], always_2d=True)
        mono = data.mean(axis=1)
        a, b = int(round(c["ls"] * sr)), int(round(c["le"] * sr))
        pos = int(round(c["time"] * spb * sr))
        seg = mono[a:b]
        buf[pos:pos + len(seg)] += seg[:max(0, n - pos)]
        # timeline length and sample length must agree
        assert abs((c["end"] - c["time"]) * spb - (c["le"] - c["ls"])) < 1e-6, c
    return buf

src, clean = sys.argv[1:3]
tempo, before = tracks(src)
_, after = tracks(clean)
worst = -999
for name, clips in before.items():
    sr = sf.info(clips[0]["path"]).samplerate
    n = int((max(c["end"] for c in clips) * 60 / tempo + 1) * sr)
    ref = render(clips, tempo, sr, n)
    if name not in after:
        pk = 20 * np.log10(max(np.abs(ref).max(), 1e-12))
        print("%-26s DELETED   original peak %.1f dB" % (name, pk))
        worst = max(worst, pk)
        continue
    new = render(after[name], tempo, sr, n)
    res = np.abs(ref - new).max()
    db = 20 * np.log10(max(res, 1e-12))
    worst = max(worst, db)
    fades = {c["default_fade_in"] for c in after[name]}
    print("%-26s clips %4d  residual %7.1f dB  default fade-in %s" % (name, len(after[name]), db, "/".join(fades)))
print("worst residual %.1f dB" % worst)
sys.exit(0 if worst < -50 else 1)
