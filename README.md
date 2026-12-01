# alskit

**Edit saved Ableton Live sets from the command line, or let Claude Code do it for you.**

![What alskit does](demo/overview.png)

The boring parts of a Live project, done in seconds and without touching your original file:

| Command | What it does |
|---|---|
| `alskit stems build` | Folder of stems -> a new Live set. Tempo from you, the file names, or detection; the first downbeat lined up on a bar; silence cut out; silent stems dropped; kick/snare/clap tracks split into one clip per hit with no fades. |
| `alskit stems run` | The same silence cleanup for a set that already holds stems. |
| `alskit stem-export` | Ready a set for *Export All Individual Tracks*: flatten groups and copy their gain and effect chains onto every track (bus compression and saturation cannot sum the same way; those groups are flagged), strip vocal inserts for raw vocals, name tracks for stem files, set the export range. |
| `alskit mix` | Tidy a set before mixing: delete dead tracks, dissolve folder groups, keep real buses, and sort vocals / kick / bass / drums / instruments / fx so kick and bass sit side by side. |
| `alskit voice` | Clean up a vocal (remove backing vocals and chorus, remove reverb) and/or run it through your own voice converter (RVC or anything that takes a file and writes a file), then put it on a copy of the track, clip for clip: same positions, edits, warps, fades and comps. The original is switched off for A/B. |
| `alskit relink` | Find missing samples (local folders or a NAS over SSH), copy them into the project, rewrite the paths. |
| `alskit doctor` | Check what your machine has. |

`stems`, `stem-export`, `mix` and `voice` write a **new** `.als` (`Song STEM.als`, `Song mix.als`, `Song CLEAN.als`, `Song voice.als`) and refuse to overwrite an existing file. `relink` is the one exception: it fixes the sets in place, after copying each one to `Backup/pre-relink_<time>/`, and it only copies samples, never moves or deletes them. Remote search over SSH uses your own `ssh` login; file names are passed quoted.

## Install

### As a Claude Code plugin (recommended)

```
/plugin marketplace add gyujeongion/alskit
/plugin install alskit@alskit
```

Then just talk: *"build a Live set from ~/Downloads/Track stems"*, *"I'm about to mix, tidy up Song.als"*, *"prepare stems for the mix engineer"*, *"Live says 12 files are missing"*, *"convert Lead Vox with my RVC model and put it back in the session"*. The plugin adds six skills (`ableton`, `stems-to-set`, `stem-export`, `mix-prep`, `voice`, `relink`) and runs the tool from the plugin folder; nothing else to install for `stem-export`, `mix` and `relink` (Python 3.9+ only). `stems` and `voice` read audio and need numpy, soundfile and librosa; if [uv](https://docs.astral.sh/uv/) is installed they are fetched automatically.

### As a command-line tool

```bash
pipx install "alskit[audio] @ git+https://github.com/gyujeongion/alskit"
# or: uv tool install "alskit[audio] @ git+https://github.com/gyujeongion/alskit"
alskit doctor
```
Leave out `[audio]` if you do not need `alskit stems`.

## First run

After installing, the plugin's session hook asks Claude to offer a setup check until `alskit doctor` has run once. You can also run it yourself:

```bash
alskit doctor
```
It lists what this machine has and what each feature still needs. Most features need nothing beyond Python. The optional pieces:

- **Audio packages** for `stems` and `voice`: automatic with [uv](https://docs.astral.sh/uv/), else `pip install "alskit[audio]"`.
- **A voice converter** for `voice`: any command that reads one audio file and writes one of the same length. Save it once, with `{in}` and `{out}` (and optionally `{voice}`, `{pitch}`):
  ```bash
  alskit voice setup --cmd 'python -m rvc_python cli -i {in} -o {out} -mp {voice}'
  alskit voice run "Song.als" --track "Lead Vox" --voice ~/models/my_voice.pth
  ```
  Check your converter's `--help` for its flags. The setting lives in `~/.config/alskit/config.json` (`%APPDATA%\alskit` on Windows).
- **Separation models** for `voice --lead` / `--dereverb`: `pip install "alskit[separate]"` (python-audio-separator with torch, about 2 GB) and ffmpeg. Models (about 0.9 GB each) download on first use. Check each model's licence before commercial use; several separation models are non-commercial or GPL.
- **A Live MCP server** to control the open set (see below).

## Quick start

![alskit demo: stems to a set, then mix prep](demo/demo.gif)

```bash
alskit stems build "~/Music/Stems/My Song"              # -> My Song Project/My Song.als
alskit stems build "Exported stems" --project "My Song Project"   # stems that came from an existing project
alskit stem-export run "Song.als" --dry-run --strip-vocal-fx      # see the plan
alskit stem-export run "Song.als" --strip-vocal-fx                # -> Song STEM.als
alskit mix plan "Song.als"                                        # see the plan
alskit mix run  "Song.als"                                        # -> Song mix.als
alskit voice run "Song.als" --track "Lead Vox" --tag "voice B" \
    --cmd 'my-converter --input {in} --output {out}'              # -> Song voice.als
alskit voice run "Song.als" --track "Lead Vox" --lead --dereverb --no-convert   # clean-up only
alskit relink run "Song Project" --search ~/Music/Samples         # fix Missing Media Files
```
Save the set in Live first: the tools read the file on disk, which is your last save.

## How it works (and why files, not clicks)

A `.als` is gzipped XML. alskit reads it, changes the structure the way you would by hand, renumbers ids, re-points automation, validates the result (unique ids, no orphan groups, no broken automation, routings intact) and only then writes a new file. That is deterministic and fast, and it does what Live's API cannot: the Live Object Model can neither relink samples nor copy a group's effect chain onto its tracks reliably.

Details worth knowing:

- **Group gain** is multiplied onto the children as a linear value; a group's effects are copied onto each child behind a `STEM pre-gain` Utility that keeps the child's original fader level, so the effect sees the same input it saw on the bus.
- **Not everything survives flattening.** Compressors, limiters, saturators and glue react to the *summed* signal; per track they sound different. alskit says so in the report and can leave such a group as one stem (`--keep-nonlinear`). Groups it cannot reproduce exactly (automated group mixer, panned group, active sends, used as a sidechain source) are left alone, with the reason.
- **Tempo detection** scores every tempo from 70 to 180 BPM by how much onset strength its quarter, 8th and 16th grids catch, minus chance. Autocorrelation alone reads a dotted house kick at 125 as 83.3; a 16th grid alone is fooled by swing.
- **First downbeat**: beat phase from the drum onsets, checked against the low end (off-beat hats otherwise pull the grid half a beat off), the bar position from the kick, then refined to the median kick transient.
- **One-shots** start exactly on the transient with fade-in and fade-out off, the same values Live saves when you drag a fade away.
- **Voice conversion** converts each source file whole, never clip by clip, so comps and edits survive; the copy of the track keeps every clip setting and only the sample changes. The converted file is padded or trimmed back to the source length (a converter's frame hop leaves a few ms); a difference over 0.25 s stops the run. alskit ships no converter and no voice models: use ones you have the right to use.
- **Silence** edges snap outward to bars; a tail that crosses a bar line by less than a 16th and is quieter than -50 dBFS is pulled back to the bar.

## Controlling the open set

alskit edits saved files. To change the set that is open right now (rename, colours, devices, mixer, clips, MIDI), connect a Live MCP server to Claude Code, for example [ableton-mcp](https://github.com/elleural/ableton-mcp) or [Producer Pal](https://github.com/adamjmurray/producer-pal). The `ableton` skill tells Claude which route to take for which job. Some measurements are in [docs/benchmarks.md](docs/benchmarks.md).

## Compatibility

- Sets saved by Live 12 (tested on 12.4). Live 11 sets work for `stem-export`, `mix` and `relink`; Live 10 and older are refused (open and re-save them in Live 12).
- macOS and Windows. The User Library and Live install are found in the default places; override with `ALSKIT_USER_LIBRARY` and `ALSKIT_TEMPLATE`.
- Python 3.9+. `stem-export`, `mix`, `relink` use the standard library only.

## Limits

- Structure is validated; sound is not. Always compare the new set with the original by ear before you export or mix.
- Track classification (vocal, kick, bass ...) is by name, sample file name and group name. The `--map` option corrects it; the skills tell Claude to check the uncertain ones with you.
- `voice` trusts the converter to keep the timing. One that adds latency keeps the length but plays late.
- `stems build` places clips unwarped at one tempo. Songs with tempo changes are refused.
- Nothing is exported or rendered; Live has no export API. You export.

## Development

```bash
pip install -e ".[test]"
pytest
```
Tests build synthetic Live sets and synthetic stems with a known tempo and downbeat. One test uses your own Live template if it finds one and is skipped otherwise. `tools/null_test.py` renders two sets offline and subtracts them, to prove a cleanup removed only silence.

## License

MIT. Not affiliated with or endorsed by Ableton AG. "Ableton" and "Live" are trademarks of Ableton AG.

[한국어 README](README.ko.md)
