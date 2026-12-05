# Example: outfit rules (8 seconds, Spanish, spoken to camera)

A video of ours: a young woman faces the camera in a sunny white room and, in four quick shots, one outfit per shot, says in Spanish which pairings of fitted and loose pieces work, with each pairing written as a caption and a check-mark emoji for each "yes". Watch it at https://riffkit.ai/showcase/riff-3-v2.mp4 (not included here). It was made with riffsheet 0.4.0: `riffsheet.json` is `format_version` 3.

## How this result was made

On 2026-12-03 a fresh coding agent followed `SKILL.md` with that skill, starting from the video file. By the shell clock it took about 6.5 minutes. It ran 24 of the tool's commands, in `commands.txt` in order, and opened 18 images. It wrote the account (`A.md`) and the readings file (`R.json`), and `build` put the tool's measured tables into the account to make `riffsheet.md` and `riffsheet.json`. Nothing it wrote was edited. Besides the tool, it used two small scripted text replacements in its account and readings file.

To check that the result rebuilds, we replayed `commands.txt` in order, in a fresh folder, with the same video and the same readings and account files, using the released 0.4.0. Both transcripts came out byte for byte the same as the agent's. `riffsheet.md` and `riffsheet.json` here are the replay's; the agent's, built before the release's last changes, differ from them in what those changes corrected. The first check mark's `element` run now puts its box around the whole emoji (0.407,0.460,0.592,0.564; the agent's run gave 0.420,0.481,0.577,0.558, which cut off its top) and measures it gone at 2.375 s, the frame of the cut, where the agent read it on frames (its run gave 2.333 s, as its account still says under Limits). In `riffsheet.json`, the second spoken line's times are now marked `recognizer` (its end is the speech recognizer's time), and the words of the three lines whose spelling the agent fixed are marked `seen` (the agent's); the agent's file marked all four `measured`. Replayed again the same way with the first changes made for 0.4.1 (`CHANGELOG.md`, 0.4.1), `riffsheet.md` reads "outline not found, box not found" for three captions where 0.4.0 wrote "outline none, box none" (their states were measured, and no outline or box held in half of their frames); `riffsheet.json` came out the same. Replayed once more with the later changes, the spoken-line legends of `riffsheet.md` say that `~` marks a time not settled on the voice, and the fourth line's pause reads `~7.22–7.54`: its start is the speech recognizer's end of a word, kept as if a sound stays up under the voice (the time the sound gives it, 7.32 s, is in the scan's summary); `riffsheet.json` came out the same again. Replayed with the changes after that, `riffsheet.md` came out the same, and `riffsheet.json` lists one more thing to do (`_local.todo`): the second line has no time of the agent's, and its end, 3.96 s, is the speech recognizer's, kept as if a sound stays up under the voice, which the scan leaves unsettled (the sound gives it 4.01 s, which holds if nothing lies under her voice there). Replayed with the changes after that, the word-by-word legend of `riffsheet.md` adds that where a sound stays up, the voice can lie further in than the time the sound gives, and that to-do item says to give the line its `time` where the voice's end lies elsewhere than 3.96 s, and that where 3.96 s stands nothing more is needed. Replayed with the latest changes, that legend adds that where the time the sound gives falls on a rise or band peak the scan lists with no word under it, what it falls on follows (no such time here falls on one), and in `riffsheet.json` the note on each of the three spelling fixes the agent gave (`_notes`) reads "(the agent's fix)" where it read "(as a caption writes it)", as a fix no longer comes only from a caption. In `commands.txt`, `rs` is short for `python3 -I <skill folder>/scripts/riffsheet.py`, and the commands run in the video's folder, so the folders they name are relative to it. The agent built into `result/`; the later replay's `riffsheet.md` and `riffsheet.json` are here at the top.

| file | what it is |
|---|---|
| `riffsheet.md` | the account a person reads, with the tool's measured tables in it |
| `riffsheet.json` | the data, with where each value came from |
| `A.md` | the account as the agent wrote it, with the placeholders `build` fills |
| `R.json` | the agent's readings: the spoken lines with their speaker and spelling fixes, the captions and the three check marks |
| `commands.txt` | every command of the tool the agent ran, in order |
| `pictures/` | four of the pictures it worked from (below) |

Look first at:

1. `riffsheet.md`: the Shots table and the paragraph for each shot, then Spoken lines, On-screen text and Graphics.
2. [pictures/overview_01.jpg](pictures/overview_01.jpg): the first overview sheet, one cell every half second, with the words spoken in each.
3. [pictures/cap.jpg](pictures/cap.jpg): each state of the rule caption's region, with its measured on and off times and the words spoken over it.
4. [pictures/pop2.jpg](pictures/pop2.jpg): the second check mark coming in, frame by frame, as `track` follows it.
5. [pictures/mouth_0.09_7.98_36-20-64-38.jpg](pictures/mouth_0.09_7.98_36-20-64-38.jpg): her mouth at each word and pause, the check that she is the one speaking.

## What the run shows

- **The spoken lines, measured on her voice.** Four lines, one per shot, the opening "Acuérdate," in the first. The tool measures 16 of the 34 word edges on her voice; of the others, 16 lie between two words with no quiet between them and keep the speech recognizer's time, marked `~`. Whether a steady sound stays up under her voice it cannot tell: by the count the scan's summary gives, it does in 3 of the 6 pauses between the recognizer's words and 2 of the 6 between the measured ones, but 3 and 2 of those pauses lie within 3 dB of the line it is counted by (the Sound table's Under the voice counts the pauses its own way, and says unclear: 1 of 5). So it sets the edges against that sound as if it stays up, keeps the recognizer's time at the two word ends where her voice does not stand out of it, marked `~`, and lists the time the sound gives each: the end of "no," at 3.96 s (4.01 s by the sound), which ends the second line, and the end of the last "holgado" at 7.22 s (7.32 s), which starts the pause inside the fourth. The agent names both under Limits. Every other line start and end is measured on her voice.
- **Spelling from the captions.** The recognizer heard "holgado" as "olado" or "olvado" four times. A second run hinted with the captions' words heard two of them right; the agent gave all four in the captions' spelling as fixes.
- **Captions and check marks.** The five captions' times are measured. The tool measured the style of two of the four pairing captions; for the header and the other two, where her hair, the necklace or a printed sweatshirt behind the letters kept it from measuring one, the agent gives its own reading of the fill (and of the header's place and size), and says so in each caption's `why`. The second check mark's times are measured. The first's and the third's are read on frames from the `track` sheets, and Checks sets them against the `element` runs' edges: three agree, and the third's on time, 7.083 s, is two frames after the measured 7.000 s. The `track` runs give how each check mark comes in: the second grows from 0.38x of its size, overshoots and settles over five frames.
- **Sound and picture, as measured.** 0 of 3 cuts land on a loudness peak or rise, against about 1.1 by chance; 2 of 5 caption appearances do, against about 1.8. The agent infers from the measurements that the sound is her voice alone over a low recording floor, with no music and no added effects, and says nothing was heard.
- `build` left two items to do, both on purpose: the fourth line kept whole across its 0.32 s pause, and four states of the caption region that show no caption.

## From the sheet to your own version

A version of this video on a beach boardwalk was made with [Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=example_readme) Swap: the same shots, with the place changed.

![The original in a sunny white room and the Swap version on a beach boardwalk, frame by frame](../../docs/media/swap_background.jpg)

We ran riffsheet's measuring commands on that version (`scan`, then `text` with a box around each of the two caption places) and set its times next to the original's. We measured them first with 0.3.1 and again with the released 0.4.0, which gives the same times for both versions. Both are 8.042 s at 24 frames per second; one frame is 0.042 s. The version we measured is at half resolution and has no sound.

| measured | original | Swap version |
|---|---|---|
| cuts | 2.375, 4.125, 6.167 | 2.375, 4.167, 6.167 |
| header "acuérdate..." | 0.000–8.042 | 0.000–8.042 |
| "ajustado con holgado" | 0.000–2.333 | 0.000–2.292 |
| "holgado con ajustado" | 2.542–4.125 | 2.542–4.167 |
| "ajustado con ajustado" | 4.208–5.917 | 4.250–5.917 |
| "holgado con holgado" | 6.167–8.042 | 6.167–8.042 |

Caption times are on and off: the first frame showing it and the first frame not showing it. Two of the three cuts, and 7 of the 10 caption on and off times, fall on the same frame in both. The second cut comes one frame later in the new version, and the second caption leaves with it; the first caption leaves two frames before the first cut instead of one; the third caption appears one frame later.
