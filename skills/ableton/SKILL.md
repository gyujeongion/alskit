---
name: ableton
description: Start here for any Ableton Live request ("in Ableton…", "my Live set…", "에이블톤 ~해줘"). Picks the right route - edit the saved .als file with alskit (stems to a set, stem-export prep, mix prep, missing samples) or control the open set through a Live MCP server (track cleanup, devices, mixer, clips, MIDI, composing) - and hands over to the matching alskit skill.
---

# Ableton Live: pick the route

Two ways to change a Live set. Choose before touching anything.

| The job | Route |
|---|---|
| Folder of stems -> a ready set (tempo, first downbeat on a bar, silence removed, one-shots split) | `stems-to-set` skill |
| Prepare stems for export (flatten groups with gain and effects, raw vocals, export range) | `stem-export` skill |
| Tidy a set before mixing (dead tracks out, folder groups dissolved, kick next to bass) | `mix-prep` skill |
| Convert a vocal to another voice (RVC etc.) and put it back at the same place | `voice` skill |
| "Missing Media Files", broken sample paths | `relink` skill |
| Change the set that is open right now: rename, colour, delete devices, mixer, sends, clips, MIDI, composing | Live MCP server (below) |

Rule of thumb: big structural edits of a **saved** set -> alskit (deterministic, fast, never touches the original). Small or creative edits of the **open** set -> MCP.

## Running alskit

```bash
"${CLAUDE_PLUGIN_ROOT}/bin/alskit" doctor      # what this machine has
"${CLAUDE_PLUGIN_ROOT}/bin/alskit" <command> -h
```
If the user installed the package instead (`pip install alskit` / `uv tool install`), plain `alskit` works the same. On Windows use `python -m alskit`.

## First run (setup)

Do this the first time alskit is used on a machine (the plugin's session hook says so), or whenever a command fails for a missing piece. Run `alskit doctor` and read its `features:` block. Set up only what the user's request needs, one piece at a time, and confirm each with `doctor` again. Explain each step in a sentence; run the commands yourself when the user agrees; never install something the user did not agree to.

| Feature | Needs | How |
|---|---|---|
| `stem-export`, `mix`, `relink` | Python 3.9+ | nothing else |
| `stems`, `voice` | numpy, soundfile, librosa | automatic if `uv` is installed; else `pip install "alskit[audio]"` |
| `stems build` | a starting set | the user's default set in the User Library, else the empty set of the Live install; else `--template` |
| `voice` | a voice converter | see the `voice` skill, "Setting up a converter": install one the user chooses, then `alskit voice setup --cmd '...'` once |
| control the open set, render a range | a Live MCP server | pick one with the user (below), install its Live side and add it to Claude Code (`claude mcp add ...`), then restart the session and check that its tools appear |

Live MCP servers (follow the project's own README for the exact current steps; check them, do not guess):
- [ableton-mcp](https://github.com/ahujasid/ableton-mcp): a Remote Script copied into Live (then chosen under Settings > Link, Tempo & MIDI > Control Surface) plus a Python server run with `uvx`. Works on every Live edition.
- [Producer Pal](https://github.com/adamjmurray/producer-pal): a Max for Live device (`Producer_Pal.amxd`) dropped on a MIDI track plus `npx producer-pal`. Needs Live Suite or Max for Live and Node.js 20+.

`doctor` sees the Live side only (Remote Script folder, Producer Pal device). Whether the server is connected to Claude Code shows in `claude mcp list` and in whether its tools are available in the session.

Ground rules for every alskit command:
- The file on disk is the **last saved** state. If the set is open in Live with unsaved changes, ask the user to save (Cmd/Ctrl+S) first.
- alskit only writes **new** files (`<name> STEM.als`, `<name> mix.als`, `<name> CLEAN.als`). It refuses to overwrite; use `-o` for another name, `--force` only after the user agrees.
- Run the plan/dry-run first, show the user the few decisions that need them, then run.
- After writing, re-scan the output and report from that, not from the plan.
- Do not patch a set that is open in Live (`relink` rewrites in place after a backup): ask the user to close it.

## Controlling the open set (MCP)

alskit does not talk to a running Live. For that, use whichever Live MCP server the user has connected:

- **ableton-mcp** (Remote Script over TCP, tools named like `get_song_overview`, `batch`, `delete_device`): best for repetitive cleanup - renaming, colours, deleting devices across many tracks, mixer values. Group many edits into one `batch` call (one round trip, one undo step).
- **Producer Pal** (Max for Live device, tools named `ppal-*`): best for writing clips and MIDI, browsing the library, composing. It needs `Producer_Pal.amxd` on a MIDI track in the set. On large sets (hundreds of scenes) avoid reading every track at once; read track by track.

If neither is connected, say so and suggest one; do not drive the screen with clicks unless the user asks for it.

Open-set habits:
- Read before you write: get the track/device first, change, read back to confirm.
- Indices are 0-based in both servers; the user's "track 3" is index 2.
- Ask before deleting tracks or clips you did not create in this session.
- Saving is the user's call. Say "save the set to keep this" at the end.
- To open an alskit output in Live, use the MCP `open_set` tool if available. If the current set has unsaved changes Live asks to save: ask the user, never answer that dialog yourself.

Measured speed of the routes is in `docs/benchmarks.md` of this repo (one large set, one task type; treat as a hint, not a ranking).
