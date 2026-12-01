"""alskit command line: one entry point for every tool."""

import importlib
import sys

from . import __version__

COMMANDS = {
    "stems": ("stemclean", "build a set from a stem folder (tempo, first downbeat), remove silence, split one-shots"),
    "stem-export": ("stemprep", "prepare a set for stem export: flatten groups, keep gain and effects, raw vocals"),
    "mix": ("mixprep", "tidy a set before mixing: drop dead tracks, dissolve folder groups, kick next to bass"),
    "voice": ("voice", "convert a vocal with your own converter, on a copy of the track, clip for clip"),
    "relink": ("relink", "find missing samples, copy them into the project, rewrite the paths"),
    "doctor": ("doctor", "check Python, audio packages, Live install, User Library and template"),
}
NEEDS_AUDIO = {"stems"}


def usage():
    lines = ["alskit %s - edit saved Ableton Live sets" % __version__, "", "usage: alskit <command> ...", ""]
    for k, (_, help_) in COMMANDS.items():
        lines.append("  %-12s %s" % (k, help_))
    lines += ["", "Every command that writes a set writes a NEW file; your original .als is never touched.",
              "Run 'alskit <command> -h' for the options of a command."]
    return "\n".join(lines)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(usage())
        return 0
    if argv[0] in ("-V", "--version"):
        print(__version__)
        return 0
    cmd = argv.pop(0)
    if cmd not in COMMANDS:
        print("unknown command %r\n\n%s" % (cmd, usage()), file=sys.stderr)
        return 2
    try:
        mod = importlib.import_module("." + COMMANDS[cmd][0], __package__)
    except ImportError as e:
        if cmd in NEEDS_AUDIO:
            print("'alskit %s' reads audio and needs numpy, soundfile and librosa:\n  pip install 'alskit[audio]'\n(%s)"
                  % (cmd, e), file=sys.stderr)
            return 1
        raise
    return mod.main(argv) or 0


if __name__ == "__main__":
    sys.exit(main())
