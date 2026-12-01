---
name: voice
description: Put a converted voice (RVC or any voice-conversion tool) back into an Ableton Live set at exactly the same place. Converts every file the chosen vocal track plays with the user's own converter command, duplicates the track next to the original and points each clip at the converted file, so clip positions, edits, warp markers, fades and comp lanes stay as they were; the original is switched off for A/B. Writes "<set> voice.als". Use for "convert this vocal to another voice and put it in the session", "swap the vocal for the RVC version", "same position, new voice", "목소리 바꿔서 같은 위치에 넣어줘", "보이스 변환해서 세션에 고정".
---

# voice

Optional clean-up stages run first, on this machine, with python-audio-separator: `--lead` removes backing vocals and chorus (keeps the lead), `--dereverb` removes reverb. `--no-convert` stops after them. A converter gives better results on a dry lead, so suggest both before converting a vocal that has doubles or reverb printed in. They need `alskit[separate]` (about 2 GB with torch, models about 0.9 GB each on first use): tell the user the size and get their OK before installing.

The converter is the user's choice: any command that reads one audio file and writes one audio file of the same length. alskit runs it once per source file (whole file, not per clip, so edits and comps survive) and does the set editing.

```bash
A="${CLAUDE_PLUGIN_ROOT}/bin/alskit"
"$A" voice plan "<set>.als" --track "<vocal track>"
"$A" voice run  "<set>.als" --track "<vocal track>" [--voice "<model>"] [--pitch N]   # saved converter
"$A" voice run  "<set>.als" --track "<vocal track>" --cmd '<converter> ... {in} ... {out}'   # one-off converter
"$A" voice run  "<set>.als" --track "<vocal track>" --lead --dereverb [--voice "<model>"]   # clean up, then convert
"$A" voice run  "<set>.als" --track "<vocal track>" --dereverb --no-convert                 # clean up only
```
`{in}` is the source file, `{out}` the file the converter must write (wav), `{voice}` and `{pitch}` come from `--voice` and `--pitch`. The new track is named after `--tag`, else the voice name. The command runs without a shell; wrap it in `sh -c '...'` only if it needs one. `--track` repeats for several tracks (`#id` when names repeat). Needs `alskit[audio]` (soundfile, numpy).

## Setting up a converter (once)

`alskit voice setup --show` prints the saved converter. If there is none:

1. Ask what the user already uses (an RVC install, Applio, a command-line tool, a cloud service with a CLI). Prefer what they have.
2. If they have nothing, suggest an open-source RVC command-line tool such as [rvc-python](https://github.com/daswer123/rvc-python) (`pip install rvc-python`; `python -m rvc_python cli -i INPUT -o OUTPUT -mp MODEL.pth`). Install only with their OK.
3. Read the tool's `--help` and build one command line from it with the placeholders `{in}`, `{out}` and, if the tool takes them, `{voice}` (model path or name) and `{pitch}` (semitones). Do not guess flags.
4. Save it: `alskit voice setup --cmd '<command>'`. Test on a short file with `voice run` before a whole session.
5. The user supplies the voice models. Only use models they have the right to use.

## Steps

1. **Saved set.** Unsaved changes in Live -> ask the user to save first. Frozen tracks are refused: unfreeze and save.
2. **Plan.** Shows the source files per track and where the converted files go (`<project>/Samples/Processed/Voice/<file> <tag>.wav`). Missing samples -> run the `relink` skill first.
3. **Converter and voice.** No converter saved -> "Setting up a converter" above. Ask which voice model, and the key: a model trained on a different range may need a pitch shift (often +-12 semitones between male and female voices). Only use voice models the user has the right to use.
4. **Run.** Converted files that already exist are reused (`--force` to convert again). Each result is checked against its source: within 0.25 s the length is padded or trimmed back to the source length; a larger difference stops the run, because the converter must have trimmed or padded the audio and the timing could not be trusted.
5. **Report** the new track names, the converted files, any length correction, and the output set. The user opens it in Live and compares the two tracks by ear (the original is switched off; `--keep-on` leaves it on).

## Notes

- Effects, sends and automation on the track are copied to the new track as they are.
- A converter that adds latency (shifts the audio later) keeps the length but not the timing. If the new track sounds late, measure the offset and nudge the clips, or fix the converter.
