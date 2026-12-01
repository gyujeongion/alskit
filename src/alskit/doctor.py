"""alskit doctor: what this machine has, what each feature needs, and the next setup step."""

import argparse
import importlib
import os
import platform
import shutil
import subprocess
import sys

from . import __version__, paths


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("ok" if ok else "--", label, ("  " + detail) if detail else ""))
    return ok


def node_major():
    node = shutil.which("node")
    if not node:
        return None
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout
        return int(out.strip().lstrip("v").split(".")[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main(argv=None):
    argparse.ArgumentParser(prog="alskit doctor", description=__doc__).parse_args(argv)
    print("alskit %s, Python %s on %s" % (__version__, platform.python_version(), platform.system()))
    check("Python 3.9+", sys.version_info >= (3, 9))
    audio = True
    for mod in ("numpy", "soundfile", "librosa"):
        try:
            m = importlib.import_module(mod)
            check(mod, True, getattr(m, "__version__", ""))
        except ImportError:
            audio = check(mod, False, "for 'stems' and 'voice' -> pip install 'alskit[audio]' (the plugin uses uv if present)") and audio
    if not audio and shutil.which("uv"):
        audio = check("uv", True, "the plugin's bin/alskit fetches the audio packages through uv")
    installs = paths.live_installs()
    check("Ableton Live install", bool(installs), installs[0] if installs else "not found (only needed for the fallback template)")
    lib = paths.user_library()
    check("User Library", os.path.isdir(lib), lib + ("" if os.path.isdir(lib) else "  (set ALSKIT_USER_LIBRARY)"))
    tpl = paths.default_template()
    check("template for 'alskit stems build'", bool(tpl), tpl or "none; pass --template <set.als>")

    try:
        import audio_separator  # noqa: F401
        sep = check("audio-separator", True, "for voice --lead/--dereverb")
    except ImportError:
        sep = check("audio-separator", False, "for voice --lead/--dereverb -> pip install 'alskit[separate]' "
                    "(about 2 GB with torch; the plugin uses uv if present)")
    ffmpeg = check("ffmpeg", bool(shutil.which("ffmpeg")), "needed by audio-separator" if not shutil.which("ffmpeg") else "")
    mdir = paths.model_dir()
    have = sorted(f for f in os.listdir(mdir) if f.endswith((".ckpt", ".onnx", ".pth"))) if os.path.isdir(mdir) else []
    check("separation models", bool(have), "%s (%d files)" % (mdir, len(have)) if have
          else "%s: none yet, about 0.9 GB each is downloaded on the first --lead / --dereverb" % mdir)

    cfg = paths.load_config()
    vcmd = cfg.get("voice_cmd")
    check("voice converter", bool(vcmd), vcmd or "not set -> alskit voice setup --cmd '<converter> ... {in} ... {out}'")

    scripts = paths.remote_scripts()
    mcp_scripts = [s for s in scripts if "mcp" in s.lower()]
    check("Remote Script for a Live MCP server", bool(mcp_scripts),
          ", ".join(mcp_scripts) if mcp_scripts else "none in User Library/Remote Scripts (ableton-mcp style servers install one)")
    ppal = paths.producer_pal_devices()
    nm = node_major()
    check("Producer Pal device", bool(ppal), ppal[0] if ppal else "Producer_Pal.amxd not in the User Library")
    check("Node.js 20+ (Producer Pal)", bool(nm and nm >= 20), "v%s" % nm if nm else "not found")

    print("\nfeatures:")
    print("  stem-export, mix, relink : ready (standard library only)")
    print("  stems                    : %s" % ("ready" if audio and tpl else "needs " + " and ".join(
        x for x, ok in (("the audio packages", audio), ("a template", tpl)) if not ok)))
    print("  voice                    : %s" % ("ready" if audio and vcmd else "needs " + " and ".join(
        x for x, ok in (("the audio packages", audio), ("a converter (alskit voice setup)", vcmd)) if not ok)))
    print("  voice --lead/--dereverb  : %s" % ("ready" if audio and ffmpeg and (sep or shutil.which("uv")) else "needs " + " and ".join(
        x for x, ok in (("the audio packages", audio), ("ffmpeg", ffmpeg),
                        ("audio-separator (pip install 'alskit[separate]')", sep or shutil.which("uv"))) if not ok)))
    live = bool(mcp_scripts or ppal)
    print("  open-set control, render : %s" % (
        "Live side installed; the MCP server must also be added to your agent (claude mcp list)" if live
        else "needs a Live MCP server (see README, 'Controlling the open set')"))
    print("\nconfig: %s" % paths.config_path())
    paths.save_config(doctor_ran=True, alskit_version=__version__)
    return 0
