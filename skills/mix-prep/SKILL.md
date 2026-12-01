---
name: mix-prep
description: Tidy an Ableton Live set before mixing. Deletes dead tracks (deactivated, all clips muted, no clips), dissolves folder and section groups while keeping their gain and effects, keeps real buses and layer stacks, and reorders tracks vocals / kick / bass / other drums / instruments / fx so kick and bass sit next to each other. Writes a new "<set> mix.als". Use for "I'm about to mix, clean up the project", "mix prep", "put kick and bass together", "sort the tracks", "믹싱할 거니까 정리해놔", "믹싱 준비", "킥 베이스 모아줘".
---

# mix-prep

Unlike stem export, groups are not all flattened: tracks are sorted into sections and only groups that are folders get dissolved. The point is to have the two most important mix elements, kick and bass, right next to each other.

```bash
A="${CLAUDE_PLUGIN_ROOT}/bin/alskit"
"$A" mix plan "<set>.als"            # classification, deletions, group decisions, final order
"$A" mix plan "<set>.als" --json     # same with track ids, for map files
"$A" mix run  "<set>.als" [--map map.json] [--rename rename.json]
```

Default order top to bottom: `vocal,kick,bass,drums,inst,fx`. Change with `--order` (each section once), e.g. `--order kick,bass,drums,inst,vocal,fx`. Inside a section the original order is kept.

## Steps

1. **Current file.** Unsaved changes in Live -> ask the user to save first.
2. **Plan**, then review it yourself. The classifier reads track names, then sample file names, then group names. Check every line whose reason is `sample ...`, `group ...` or `unknown`, and names that mix words (`bass_hoover` is a synth lead, `sub drop` is fx). Kick and bass matter most: if you are not sure, look at the sample names or ask.
3. **Fix with a map** (`#id` when names repeat):
   ```json
   {"#123": "bass", "Hoover Bass Hi": "inst", "Audio 38": "delete", "Verse Theme": "keep"}
   ```
   Values: `vocal kick bass drums inst fx` (section), `delete`, `keep` (do not delete or dissolve), `dissolve` (force).
4. **Optional rename map** for short readable names (drop pack prefixes, BPM, numbers; keep the sound): `{"72-XX_bass_woop_Eb": "bass woop Eb"}`. Kicks are renamed `kick`, `kick2`… automatically. Bass tracks get one colour (`--bass-color 42`, `-1` to leave).
5. **Run**, then check the output with `"$A" stem-export scan "<set> mix.als"`.

## What it decides

- Delete: deactivated track; every arrangement clip muted; no clips. A deactivated group goes with everything inside. Never deleted: the vocal group and its contents, tool/reference tracks (`no export`, `reference`, Producer Pal), tracks another track takes audio from. Frozen tracks with some muted clips are only listed as "maybe delete".
- Keep a group: vocal group; group with effects (a real bus); automated group fader; a layer stack of one sound (three snares). Without effects its gain moves onto the children and the group goes to 0 dB.
- Dissolve: group holding groups, group of one track, group of mixed sounds, group named like a section (`Drop`, `Verse`, `FX`, `Group`). Gain folds into the children, effects are copied to each child.

## Report

Deleted (by reason), maybe-delete, groups kept/dissolved with gain moved, renames, final order by section, warnings (copied compressors/saturators react differently per track), output path. Never overwrites the original or an existing `mix.als` without the user's OK.
