---
name: stems-to-set
description: Turn a folder of stems into a ready Ableton Live set, or clean up stems already in a set. Sets the tempo (given, from file names, or detected), lines the first downbeat up with a bar, removes silent stretches and fully silent stems, splits drum one-shot tracks into one clip per hit with no fades. Use for "put these stems in Ableton", "build a set from this stem folder", "remove the silence from my stems", "split the kick hits", "스템 올려줘", "스템 정리", "무음 지워줘", "원샷 분리".
---

# stems-to-set

```bash
A="${CLAUDE_PLUGIN_ROOT}/bin/alskit"
"$A" stems build "<stem folder>"                       # new set next to the folder
"$A" stems build "<stem folder>" --project "<Live project>"   # stems belong to an existing project
"$A" stems scan "<set>.als"                            # cleanup plan for a set that already has stems
"$A" stems run  "<set>.als"                            # writes "<set> CLEAN.als"
```
Needs numpy, soundfile and librosa; the wrapper fetches them with `uv` when missing. Run `"$A" doctor` if anything fails.

## build: where the set goes

- Stems that came out of an existing Live project: pass `--project "<that project folder>"`. The stem folder moves into `<project>/Samples/Stems/<folder>` and the new `.als` goes in the project root, so the song stays in one project. **Tell the user the folder will be moved before running.**
- Stems already inside some project's `Samples/`: that project is used automatically.
- Anything else (stems someone sent): a new `<folder> Project/` next to the folder, or `--out-dir`.
- Template: the user's default set (User Library `Templates/`), else the empty set of their Live install. `--template x.als` to choose.

## build: what to check in the output

- `N stems, X BPM (source; detected Y)`. If the source is a file name or `--bpm` and the detected value disagrees (not just double/half), say so. Override with `--bpm`.
- `beat grid N ms into the files; music starts N ms in ... and lands on bar 9`. The beat grid comes from the kick (a stem whose name has kick/kik/bd) or the low end; the first sound, snapped to that grid, is put on bar 9 (`--at-bar N` to change), so a pickup or intro that starts early still fits before it. A `downbeat_warning` means the kick and the first sound disagree by a beat or more: check with the user.
- `warning:` lines.

## Cleanup rules (build and run)

- Silence threshold `--threshold -60` dBFS. Region edges snap outward to bars; gaps shorter than `--min-gap-bars 2` stay in one clip.
- One-shot tracks (name matches `--oneshot`, default kick, snare, rim, clap, tom, perc, crash, cymbal, impact) become one clip per hit starting on the transient, fades off. Hats, shakers and rolls stay as regions so a set does not get thousands of clips; add them to `--oneshot` if the user wants. `--no-oneshot` turns it off.
- Fully silent audio tracks are deleted unless they have Session clips or feed another track (`--keep-silent-tracks` keeps all).
- Clips stay unwarped (the song tempo matches the stems). Sets with tempo automation are refused. Looped clips, frozen tracks and missing samples are left alone and reported.

## Finish

Open the result in Live if an MCP `open_set` tool is connected (ask before discarding unsaved changes of the set the user has open). Report: output path, tempo and its source, downbeat offset, what was cut per track, deleted tracks.
