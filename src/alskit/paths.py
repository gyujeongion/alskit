"""Where Live keeps things on this machine: User Library, templates, installs.

Everything can be overridden with environment variables:
    ALSKIT_USER_LIBRARY   path of the User Library
    ALSKIT_TEMPLATE       Live set used as the starting point by `alskit stems build`
"""

import glob
import os
import re
import sys


def user_library():
    env = os.environ.get("ALSKIT_USER_LIBRARY")
    if env:
        return env
    if sys.platform == "win32":
        return os.path.join(os.path.expanduser("~"), "Documents", "Ableton", "User Library")
    return os.path.expanduser("~/Music/Ableton/User Library")


def _version_key(path):
    m = re.search(r"Live (\d+)(?:\.(\d+))?", path)
    return (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)


def live_installs():
    """Installed Live versions, newest first."""
    if sys.platform == "darwin":
        found = glob.glob("/Applications/Ableton Live *.app") + glob.glob(os.path.expanduser("~/Applications/Ableton Live *.app"))
    elif sys.platform == "win32":
        base = os.environ.get("ProgramData", r"C:\ProgramData")
        found = glob.glob(os.path.join(base, "Ableton", "Live *"))
    else:
        found = []
    return sorted(found, key=_version_key, reverse=True)


def builtin_template(install):
    if sys.platform == "darwin":
        p = os.path.join(install, "Contents", "App-Resources", "Builtin", "Templates", "DefaultLiveSet.als")
    else:
        p = os.path.join(install, "Resources", "Builtin", "Templates", "DefaultLiveSet.als")
    return p if os.path.isfile(p) else None


def template_candidates():
    """Starting sets in order of preference: your own default set first, then
    the empty set that ships with your Live install."""
    out = []
    env = os.environ.get("ALSKIT_TEMPLATE")
    if env:
        out.append(env)
    lib = user_library()
    for n in ("Untitled.als", "DefaultLiveSet.als", "Default Live Set.als"):
        out.append(os.path.join(lib, "Templates", n))
    for inst in live_installs():
        b = builtin_template(inst)
        if b:
            out.append(b)
    return out


def default_template():
    for p in template_candidates():
        if os.path.isfile(p):
            return p
    return None


def default_audio_track():
    p = os.path.join(user_library(), "Defaults", "Creating Tracks", "Audio Track", "Default Audio Track.als")
    return p if os.path.isfile(p) else None


# ------------------------------------------------------------------- config


def config_dir():
    """ALSKIT_CONFIG_DIR, else %APPDATA%\\alskit on Windows, else $XDG_CONFIG_HOME/alskit (~/.config/alskit)."""
    env = os.environ.get("ALSKIT_CONFIG_DIR")
    if env:
        return env
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "alskit")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "alskit")


def config_path():
    return os.path.join(config_dir(), "config.json")


def load_config():
    import json
    try:
        with open(config_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(**changes):
    import json
    data = load_config()
    data.update(changes)
    os.makedirs(config_dir(), exist_ok=True)
    tmp = config_path() + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, config_path())
    return data


# ----------------------------------------------------- open-set control (MCP)


def remote_scripts():
    """Folders in the User Library's Remote Scripts (where ableton-mcp style servers install)."""
    d = os.path.join(user_library(), "Remote Scripts")
    return sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n))) if os.path.isdir(d) else []


def producer_pal_devices():
    """Producer_Pal*.amxd where people usually keep it (no full library walk: libraries can be huge)."""
    lib = user_library()
    spots = [lib, os.path.join(lib, "Presets", "MIDI Effects", "Max MIDI Effect"), os.path.join(lib, "Producer Pal")]
    out = []
    for d in spots:
        out += sorted(glob.glob(os.path.join(glob.escape(d), "Producer_Pal*.amxd")))
    return out


def model_dir():
    """Where separation models are kept: ALSKIT_MODEL_DIR, else the user cache folder."""
    env = os.environ.get("ALSKIT_MODEL_DIR")
    if env:
        return env
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
    return os.path.join(base, "alskit", "models")
