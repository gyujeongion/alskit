"""Build a test set: one audio track per stem in a folder, each a full-length
unwarped clip at bar 9 (as Live places a dragged-in stem), tempo 125.
Template = any Live 12 set with at least one arrangement audio clip."""
import copy, gzip, os, sys
import xml.etree.ElementTree as ET

template, stem_dir, out = sys.argv[1:4]
root = ET.fromstring(gzip.open(template).read())
tracks = root.find("LiveSet/Tracks")
src = next(t for t in tracks if t.tag == "AudioTrack"
           and t.find("DeviceChain/MainSequencer/Sample/ArrangerAutomation/Events/AudioClip") is not None)
mixer = root.find("LiveSet/MainTrack/DeviceChain/Mixer")
mixer.find("Tempo/Manual").set("Value", "125")
for t in list(tracks):
    tracks.remove(t)
max_id = 0
wavs = sorted(f for f in os.listdir(stem_dir) if f.endswith(".wav"))
for i, f in enumerate(wavs):
    t = copy.deepcopy(src)
    t.set("Id", str(1000 + i))
    t.find("Name/EffectiveName").set("Value", f[:-4])
    t.find("Name/UserName").set("Value", f[:-4])
    t.find("TrackGroupId").set("Value", "-1")
    ev = t.find("DeviceChain/MainSequencer/Sample/ArrangerAutomation/Events")
    clip = ev.find("AudioClip")
    for c in list(ev):
        ev.remove(c)
    ev.append(clip)
    length = 109.44
    clip.set("Time", "32")
    for tag, v in (("CurrentStart", 32), ("CurrentEnd", 32 + length / 0.48)):
        clip.find(tag).set("Value", str(v))
    for tag in ("LoopStart", "HiddenLoopStart"):
        clip.find("Loop/" + tag).set("Value", "0")
    for tag in ("LoopEnd", "OutMarker", "HiddenLoopEnd"):
        clip.find("Loop/" + tag).set("Value", str(length))
    clip.find("Loop/StartRelative").set("Value", "0")
    clip.find("Name").set("Value", f[:-4])
    p = os.path.join(stem_dir, f)
    fr = clip.find("SampleRef/FileRef")
    fr.find("Path").set("Value", p)
    fr.find("RelativePathType").set("Value", "0")
    fr.find("RelativePath").set("Value", "")
    fr.find("OriginalFileSize").set("Value", str(os.path.getsize(p)))
    clip.find("SampleRef/DefaultDuration").set("Value", "4826304")
    tracks.append(t)
data = ('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")).encode()
gzip.open(out, "wb").write(data)
print("wrote", out, len(wavs), "tracks")
