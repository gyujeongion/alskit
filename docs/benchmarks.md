# Controlling Live from Claude Code: a small measurement

One large set (507 scenes, 32 tracks). One task: read the devices of a 13-device track, then delete 12 rack devices from it. Live 12, macOS, Apple Silicon, October 2026.

| Route | Read | Delete 12 | Undo | Notes |
|---|---|---|---|---|
| [ableton-mcp](https://github.com/elleural/ableton-mcp) (Remote Script, TCP) | 0.83 s (whole set overview 0.16 s, all 32 tracks 2.0 s) | 2.58 s in one `batch` call | one step | Best for repetitive cleanup on the open set. |
| Editing the saved `.als` (Live closed or set saved) | 0.5 s | 1.6 s | original kept, new file | Best for big structural edits. This is what alskit does. |
| [Producer Pal](https://github.com/adamjmurray/producer-pal) (Max for Live) | fine for one track | fine, one call | one step | Built for clips, MIDI and the library. Reading every track of this set at once made Live unresponsive. |
| An agent-style server that plans and confirms every step | 4.6 s | 20.6 s | one step per edit | Not used further. |

Take it as a hint, not a ranking: one set, one kind of edit. Renaming, colours, mixer and clip edits were not timed.

Setup notes from the same session:
- The ableton-mcp Remote Script must be a real copy in Live's *Remote Scripts* folder, not a symlink, or Live does not list it. Another folder whose name starts the same (`AbletonMCP.backup`) makes Live load the wrong one. Restart Live after changing it.
- Producer Pal can be added to a set without clicking: create a MIDI track and load `Producer_Pal` from the browser through ableton-mcp, wait a few seconds, then connect.
