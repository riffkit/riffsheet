# Example: in this town (12 seconds, narrated, and drawn again by code)

A video of ours, made with Riffkit from a written prompt: in a toy town built of blocks everybody wears a yellow bucket, "even the mailman", "even the dog", and the last shot is a bare-headed man in a green hoodie: "except me". Watch it at https://riffkit.ai/showcase/in-this-town-opening.mp4 (not included here). The breakdown was made with riffsheet 0.4.2: `riffsheet.json` is `format_version` 3. The folder also holds a version of the video drawn by code, in `code/` ([below](#from-the-sheet-to-your-own-version)).

## How this result was made

On 2026-12-29 a fresh coding agent followed `SKILL.md` with that skill, starting from the video file; it was not told that a version in code existed. By the shell clock it took about 5 minutes. It ran 42 of the tool's commands, in `commands.txt` in order: 4 of them print help, and 5 failed on a wrong argument and were run again right (marked `# failed`). It opened 31 images. It wrote the account (`A.md`) and the readings file (`R.json`), and `build` put the tool's measured tables into the account to make `riffsheet.md` and `riffsheet.json`. Nothing it wrote was edited. Besides the tool, it used ffmpeg and a short Python script to print the sound's level every 10 ms around each spoken line, and set the lines' starts and ends on those levels; no command of the tool read what the script printed.

To check that the result rebuilds, we replayed `commands.txt` in order, in a fresh folder, with the same video and the same readings and account files, using the released 0.4.2. Both transcripts, `riffsheet.md` and `riffsheet.json` came out byte for byte the same as the agent's. In `commands.txt`, `rs` is short for `python3 -I <skill folder>/scripts/riffsheet.py`, and the commands run in the video's folder, so the folders they name are relative to it. The agent built into `result/`; its `riffsheet.md` and `riffsheet.json` are here at the top.

| file | what it is |
|---|---|
| `riffsheet.md` | the account a person reads, with the tool's measured tables in it |
| `riffsheet.json` | the data, with where each value came from |
| `A.md` | the account as the agent wrote it, with the placeholders `build` fills |
| `R.json` | the agent's readings: the spoken lines with their times, speaker and spelling fixes, and the captions |
| `commands.txt` | every command of the tool the agent ran, in order |
| `pictures/` | four of the pictures it worked from (below) |
| `code/` | the version drawn by code, which another agent wrote the day before |

Look first at:

1. `riffsheet.md`: the paragraph for each shot under Shots, then Beats and why it holds, and What your version has to keep, twelve questions to answer with yes or no.
2. [pictures/overview_01.jpg](pictures/overview_01.jpg): the first overview sheet, one cell every half second, with the words the recognizer placed in each.
3. [pictures/s2hand_01.jpg](pictures/s2hand_01.jpg): every fourth frame of the letter changing hands.
4. [pictures/cap3.jpg](pictures/cap3.jpg): each state of the third caption's region. The caption is on the dog's bucket, and the tool still measures when it comes and goes: 7.417 and 8.375 s.
5. [pictures/s4pass.jpg](pictures/s4pass.jpg): the last two people with buckets walk out of the picture behind the man, before he says his line.

## What the run shows

- **Cuts and captions, measured.** The three cuts and the four captions' on and off times are the tool's. Three captions stand over pictures from which it could not separate their style, so the agent gives its own reading of their color, outline, size and place, and says so in each caption's `why`.
- **Where a line starts: the tool was wrong on three, and the agent caught it.** The speech recognizer starts each line's first word too early, and on three of the four the tool's own start for that word then stands on a small sound before the voice: at 0.13, 3.64 and 6.05 s, where the voice comes in at 0.72, 4.08 and 7.49 s. It marks only the first with `~`. The agent set each line's start and end on the sound's level instead: at the start of each line it jumps by about 40 dB within a few hundredths of a second. We measured the four starts again the same way and found the same times. `riffsheet.md` marks these times "read"; its legend says "read on frames", but these were read on the sound, as the account says under Limits.
- **A rate the table gets wrong.** The Rate column counts from the recognizer's word starts, so it is too low for the first three lines (1.36 words/s for the third). The agent says so under the table and gives the rates on its own times: 3.2, 3.2, 3.9 and 3.3 words a second.
- **What the sound is** (one voice, no music, a swish as the letter is handed over, clicks in step with the dog's paws) is inferred from the measurements. The account says nothing was heard.
- `build` left four items to do, all on purpose: the states of the four caption regions that show no caption.

## From the sheet to your own version

On 2026-12-28, the day before this run, another coding agent (Claude Code, running Opus 5.6) drew the same video again in code: about 200 lines of [three.js](https://threejs.org) that build the town and the figures, and a Chrome with no window that draws each frame.

![One frame of each shot of the original, over the same frames of the version drawn by code](../../docs/media/code_town.jpg)

**What it had.** It first measured the video with the same release: the three cuts and two of the captions are the tool's times, and it read the other two captions' times on the frames with a short script of its own. The rest it took from the pictures: it set its first stills beside the original's frames and corrected them. It had no written account to go by: it wrote its own after the code was done, and the one in this folder is from the day after. The times it wrote into the code (`CUT` and `CAPS` at the top of `code/town.js`) are the ones this folder's run measures.

**How long.** About 24 minutes, from setting up the folder to the finished video, two renders that stalled included.

**The times.** We scanned the new version, read its captions with `text` and set it against this folder's riffsheet with `compare`:

| measured | original | drawn by code |
|---|---|---|
| length | 12.042 | 12.042 |
| cuts | 3.458, 5.875, 8.542 | 3.458, 5.875, 8.542 |
| "In this town, everybody wears a bucket." | 0.583–3.083 | 0.583–3.083 |
| "Even the mailman." | 4.000–5.083 | 4.000–5.083 |
| "Even the dog." | 7.417–8.375 | 7.417–8.375 |
| "Except me." | 10.750–12.042 | 10.750–12.042 |

Every one falls on the same frame. That is what code is good at: the times are written into it, so this shows that a video can be built on them, not how accurate they are.

**What differs.** `compare` does not look at the pictures. We did:

- The colors are flatter, and the heads and the hair are squarer.
- The camera backs away a little at the start of the first shot and moves in a little at the start of the last. In the original it holds still in both.
- People with buckets stay in sight behind the man to the end. In the original they are gone before he speaks, and the account in this folder lists that among the things to keep (question 9). By our reading the new version meets the other eleven.
- The sound is the original's own track, the narrator included. Code draws pictures; it does not make a voice.

This is one version of one video, whose figures are made of blocks. A look like that can be drawn; footage of people, places and products cannot, and needs a camera or a video model.

**Draw it yourself.** `sh code/make.sh` draws the 289 frames and joins them into `code/town.mp4`, 1080x1920, in about 75 seconds on a Mac with an M6 chip. It needs macOS with Google Chrome, Node and ffmpeg, and downloads three.js and the original video, whose sound it uses. We have run it only on that Mac; on another system, start with the line of `code/server.mjs` that opens Chrome. For a town of your own, change the figures and the shots in `code/town.js`, and put your own voice under it.

We changed three things in the agent's code. The page sent each frame to be saved as a `Blob`, which Chrome keeps in memory, so a full render stopped after 207 of the 289 frames, at 500 MiB; it now sends plain bytes, and the code that tried again when that failed is gone. `package.json` is cut down to the one library. And `make.sh` holds the commands the agent had typed. On our Mac the 289 frames and the finished video come out byte for byte the same as the agent's.

The captions are set in TikTok Sans (`code/TikTokSans36pt-ExtraBold.ttf`, © 2024 TikTok Inc.), under the SIL Open Font License 1.1 in `code/OFL.txt`. The rest of the folder is under this repository's MIT license.
