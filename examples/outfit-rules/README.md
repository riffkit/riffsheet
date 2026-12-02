# Example: outfit rules (8 seconds, Spanish, spoken to camera)

A video of ours: a young woman faces the camera in a sunny white room and, in four quick shots, one outfit per shot, says in Spanish which pairings of fitted and loose pieces work, with each pairing written as a caption and a check-mark emoji for each "yes". Watch it at https://riffkit.ai/showcase/riff-3-v2.mp4 (not included here). It was made with riffsheet 0.4.0 as it stood at commit 3eeb170, before the change to speech times under a steady sound that the released 0.4.0 makes (below): `riffsheet.json` is `format_version` 3.

## How this result was made

On 2026-12-02 a fresh coding agent followed `SKILL.md` with that skill, starting from the video file. By the shell clock it took about 10 minutes, from its first command to its last build. It ran 34 of the tool's commands, in `commands.txt` in order, and opened 23 images. It wrote the account (`A.md`) and the readings file (`R.json`), and `build` put the tool's measured tables into the account to make `riffsheet.md` and `riffsheet.json`. Nothing it wrote was edited. Besides the tool, it used a few lines of Python of its own to read the scan's sound events from `index.json` and to change wording in its account.

To check that the result rebuilds, we replayed `commands.txt` in order, in a fresh folder, with the same video and the same readings and account files, using the same skill. Both transcripts, `riffsheet.md` and `riffsheet.json` came out byte for byte the same as the agent's. Replayed with the released 0.4.0, which measures a word's edges under a steady sound where the voice stands out of it, the transcripts come out the same, but the scan measures 16 of the 34 word edges on the sound and moves 12 of the 17 words' times, and with them the spoken lines' times and pace and what is set against the words in `riffsheet.md` and `riffsheet.json`. It also finds whether a steady sound stays up under her voice unsettled: it does in 3 of the 6 pauses between the recognizer's words, half, but 3 of the 6 lie within 3 dB of the line it is counted by. So it sets the edges against that sound as if it stays up, keeps the recognizer's times at the two word ends where her voice does not stand out of it, and lists the times the sound gives them (4.010 and 7.320 s). In `commands.txt`, `rs` is short for `python3 -I <skill folder>/scripts/riffsheet.py`, and the commands run in the video's folder, so the folders they name are relative to it. The agent built into `result/`; its two files are here at the top.

| file | what it is |
|---|---|
| `riffsheet.md` | the account a person reads, with the tool's measured tables in it |
| `riffsheet.json` | the data, with where each value came from |
| `A.md` | the account as the agent wrote it, with the placeholders `build` fills |
| `R.json` | the agent's readings: the spoken lines with their speaker and spelling fixes, the captions and the three check marks |
| `commands.txt` | every command of the tool the agent ran, in order |
| `pictures/` | four of the pictures it worked from (below) |

Look first at:

1. `riffsheet.md`: the Shots table and the paragraph for each shot, then On-screen text and Graphics, whose times are measured but for one.
2. [pictures/overview_01.jpg](pictures/overview_01.jpg): the first overview sheet, one cell every half second, with the words spoken in each.
3. [pictures/cap.jpg](pictures/cap.jpg): each state of the rule caption's region, with its measured on and off times and the words spoken over it.
4. [pictures/frames_5.24_5.55_36-42-64-60.jpg](pictures/frames_5.24_5.55_36-42-64-60.jpg): the second check mark popping in, frame by frame.
5. [pictures/mouth_-0.15_7.93_38-25-62-36.jpg](pictures/mouth_-0.15_7.93_38-25-62-36.jpg): her mouth at each word and pause, the check that she is the one speaking.

## What the run shows, and one thing it did that the procedure does not intend

- **The spoken lines' times are marked "(read)", but were not read on frames.** In the readings file a line's `time` is for a start and end the agent read on frames (`references/METHOD.md`, section 6). On this video the tool kept the speech recognizer's time for every word (marked `~`): a steady sound, which the agent infers is the room's own noise, stays up under her voice in 3 of the 6 pauses, within 20 dB of the speech and above -50 dBFS, so the tool does not tell the voice's edges from it. Where a line's start or end matters and is marked `~`, the procedure has the agent read it on frames with `mouth` or `frames` (section 5); this agent gave each line's start and end from the edges of the tool's quiet stretches instead. The account says so under Spoken lines and Limits, but the Spoken lines table marks those times "(read)", and Checks lists the ten as not measured, since the tool has no measured edge for them. The README's picture of this example draws them in black, under a key that says they came from the tool's quiet stretches.
- **Spelling from the captions.** The recognizer heard "holgado" as "olado" or "olvado" four times. A second run hinted with the captions' words heard two of them right; the agent gave all four in the captions' spelling as fixes.
- **Captions and check marks.** The five captions' times are measured. The tool measured no caption style (the picture behind holds still), so their color, size and place are the agent's reading, said so in each caption's `why`. The first two check marks' times are measured; the third's on time is read on frames, 7.083 s, two frames after the `element` run's 7.000 s, and Checks lists that difference. The `track` runs gave no entrance numbers for the check marks (a one-frame pop, a grow from nothing, a check lost partway), so the account describes the entrances from frames.
- **Colors.** The agent measured colors against the ceiling as a neutral reference, then marked two of them uncertain: against the ceiling the cream sweatshirt measured light gray and the off-white top a bluish white, where the picture shows both warm off-white.
- **Sound and picture, as measured.** 0 of 3 cuts land on a loudness peak or rise, against about 1.1 by chance; 2 of 5 caption appearances do, against about 1.8. The agent infers from the measurements that the sound is her voice alone over the room's own noise, and says it did not hear the audio.

## From the sheet to your own version

A version of this video on a beach boardwalk was made with [Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=example_readme) Swap: the same shots, with the place changed.

![The original in a sunny white room and the Swap version on a beach boardwalk, frame by frame](../../docs/media/swap_background.jpg)

We ran riffsheet's measuring commands on that version (`scan`, then `text` with the agent's two caption boxes) and set its times next to the original's. We measured them first with 0.3.1 and again with 0.4.0, which gives the same times for both versions. Both are 8.042 s at 24 frames per second; one frame is 0.042 s. The version we measured is at half resolution and has no sound.

| measured | original | Swap version |
|---|---|---|
| cuts | 2.375, 4.125, 6.167 | 2.375, 4.167, 6.167 |
| header "acuérdate..." | 0.000–8.042 | 0.000–8.042 |
| "ajustado con holgado" | 0.000–2.333 | 0.000–2.292 |
| "holgado con ajustado" | 2.542–4.125 | 2.542–4.167 |
| "ajustado con ajustado" | 4.208–5.917 | 4.250–5.917 |
| "holgado con holgado" | 6.167–8.042 | 6.167–8.042 |

Caption times are on and off: the first frame showing it and the first frame not showing it. Two of the three cuts, and 7 of the 10 caption on and off times, fall on the same frame in both. The second cut comes one frame later in the new version, and the second caption leaves with it; the first caption leaves two frames before the first cut instead of one; the third caption appears one frame later.
