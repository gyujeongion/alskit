---
name: stem-export
description: Prepare an Ableton Live set for stem export (Export Audio/Video > All Individual Tracks). Flattens instrument groups while carrying their gain and effects onto each track, keeps vocals raw, names tracks for stem files and sets the export range (song start -2 bars to end +4 bars). Writes a new "<set> STEM.als". Use for "prepare stems for the mix engineer", "flatten groups for stems", "stem export prep", "STEM 뽑게 정리", "그룹 풀고 이펙트 복사".
---

# stem-export

Goal: a set where exporting all individual tracks gives correct stems. Never export, render or save inside Live; never write over the original.

```bash
A="${CLAUDE_PLUGIN_ROOT}/bin/alskit"
"$A" stem-export scan "<set>.als"                 # tree: groups, gain, devices, vocal flags, what blocks a group
"$A" stem-export run  "<set>.als" --dry-run [options]
"$A" stem-export run  "<set>.als" [options]       # writes "<set> STEM.als" next to the original
```

1. **Current file.** The .als on disk is the last save. Unsaved changes in Live -> ask the user to save first.
2. **Scan** and decide what needs the user:
   - Vocals are found by name (`vox|vocal|voc|acapella|adlib`). A vocal-named sample inside an instrument group, or a vocal track called "Audio 12", is misread. Fix with `--vocal NAME` / `--not-vocal NAME`.
   - `--strip-vocal-fx` removes every device from vocal audio tracks (raw vocals). Show the list first. Vocal group effects are never copied unless the user asks (`--copy-vocal-fx`).
   - Groups with bus compression, limiting, saturation, glue or sidechain ducking: copied per track they do not sum like the bus. Say so; `--keep-nonlinear` exports such a group as one stem instead.
   - Track names: build `--rename map.json` (`{"old name or #id": "new name"}`) only for names you can read from clip/sample names (`vox lead`, `vox dub`, `kick1`, `hh loop`). List the rest as "needs a name".
   - Reference/guide tracks: `--range-exclude NAME` so they do not stretch the range. `--range none` leaves the selection alone.
3. **Dry run**, show the plan in a few lines, ask only the open questions.
4. **Run**, then `scan` the output: no groups left except the reported ones, vocals as intended, names.
5. The user opens `<set> STEM.als`, selects all tracks (selection is not saved in a file), compares by ear with the original, and exports. Stems belong in the project's `Samples/Stems/<set>/`.

Groups left as they are, with the reason in the report: group used as an audio source, automated group mixer, non-centre or split-stereo pan, active sends, gain that would exceed +6 dB on a child. Accept them as stem buses or handle them by hand.

What the tool does exactly: gain multiplies onto children (linear), group effects are copied onto each child behind a "STEM pre-gain" Utility that keeps the child's old fader level, automation is re-pointed to the copies, ids are renumbered, and the file is validated before it is written.

## Report

```text
Output: <absolute path of "<set> STEM.als">
Flattened: <group: old gain -> applied, effects copied>
Left as is: <group: reason>
Vocals raw: <tracks>    Still processed: <tracks + why>
Range: bar X to bar Y
Renamed: <old -> new>   Needs a name: <tracks>
Not done: export, render, saving over the original
```
