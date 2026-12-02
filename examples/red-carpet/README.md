# Example: red carpet (12 seconds, edited to music, nobody speaks on camera)

A video of ours: a young woman sits on a fire escape at dusk under the caption "can't tonight, way too much going on", kicks her sneaker up into the lens, and the picture fades out of white into a car at night, then cuts to a red-carpet arrival at a hotel. Watch it at https://riffkit.ai/showcase/hero-center-v2.mp4 (not included here). It was made with riffsheet 0.4.0 as it stood at commit 3eeb170, before the change to speech times under a steady sound that the released 0.4.0 makes (below): `riffsheet.json` is `format_version` 3.

## How this result was made

On 2026-12-02 a fresh coding agent followed `SKILL.md` with that skill, starting from the video file. By the shell clock it took about 9.5 minutes, from its first command to its last build. It ran 33 of the tool's commands, in `commands.txt` in order, and opened 24 images. It wrote the account (`A.md`) and the readings file (`R.json`), and `build` put the tool's measured tables into the account to make `riffsheet.md` and `riffsheet.json`. Nothing it wrote was edited.

Along the way:

- It ran speech recognition twice. Left to detect the language, the recognizer chose Korean (probability 0.40) and returned a stock phrase at 5.98–7.22 s, while her lips are closed and the caption is English. Run again in English (`transcribe --language en`), it returned "Sorry, I cannot hear you. I'm kind of busy" and then "I'm kind of busy" four more times. The agent scanned the video again with that transcript, and then ran again the commands whose results the new scan had cleared. That is why `commands.txt` holds the scan and several later commands twice.
- Besides the tool, it used ffmpeg of its own for a spectrogram of the track and to cut the audio from 4.30 s, and it ran the tool's speech recognition on that cut. Given only the music after the drop, the recognizer returned other words. The account says so under Limits. Those files are not included here, and `build` reads none of them.
- It read part of the tool's code (`scripts/riffsheet_lib/build.py`) to find how to write the words it set aside as not speech. The readings example in `references/METHOD.md` shows that form.

To check that the result rebuilds, we replayed `commands.txt` in order, in a fresh folder, with the same video, the same readings and account files and the cut of the audio, using the same skill. The transcripts, `riffsheet.md` and `riffsheet.json` came out byte for byte the same as the agent's. Replayed with the released 0.4.0, which measures a word's edges under a steady sound where the voice stands out of it, the transcripts come out the same, but the scan measures 6 of the 50 word edges on the sound and moves 6 of the 25 words' times, and `riffsheet.md` and `riffsheet.json` differ, in the sound measures far more than in the words. This track's speech level stands 6.0 dB over its floor, the line below which the tool takes the gaps between words as the pauses instead of finding them in the level, and the moved words take it under that line by less than a thousandth of a dB. So the released 0.4.0 finds one quiet stretch instead of nine, does not measure what lies under the voice, finds no rise or drop, which are measured from each band's level in the pauses (18 loudness events instead of 75), and counts 17 peaks and rises in 12.0 s instead of 28: the shot changes and flashes still all land on one, against about 0.5 by chance instead of 0.7. The nine pauses, the deepest drops and the pulse that the account and the readings quote come from this example's scan. Scanning the video with no transcript, or with the one the recognizer gave when left to choose the language, the released 0.4.0 finds the same 28 peaks and rises as this example. The cut of the audio is not included here, so if you replay the commands yourself, command 28, which transcribes it, fails; we replayed them that way too, and both transcripts, `riffsheet.md` and `riffsheet.json` still came out the same. In `commands.txt`, `rs` is short for `python3 -I <skill folder>/scripts/riffsheet.py`, and the commands run in the video's folder, so the folders they name are relative to it. The agent built into `result/`; its two files are here at the top.

| file | what it is |
|---|---|
| `riffsheet.md` | the account a person reads, with the tool's measured tables in it |
| `riffsheet.json` | the data, with where each value came from |
| `A.md` | the account as the agent wrote it, with the placeholders `build` fills |
| `R.json` | the agent's readings: the words it set aside as not speech, and the caption it read |
| `commands.txt` | every command of the tool the agent ran, in order |
| `pictures/` | four of the pictures it worked from (below) |

Look first at:

1. `riffsheet.md`: the Shots table and the paragraph under it for each shot, then Spoken lines, where the words are set aside as not speech, with why.
2. [pictures/overview_01.jpg](pictures/overview_01.jpg): the first overview sheet, one cell every half second, with the words the recognizer returned in each.
3. [pictures/mouth_-0.15_3.55_35-22-72-42.jpg](pictures/mouth_-0.15_3.55_35-22-72-42.jpg): her mouth at each word of "Sorry, I cannot hear you. I'm kind of busy", closed on every one.
4. [pictures/frames_2.75_4.25_01.jpg](pictures/frames_2.75_4.25_01.jpg): every second frame of the kick into the lens, the caption gone from 3.833 s, and the sole washing to white.
5. [pictures/cam.jpg](pictures/cam.jpg): the `camera` run with the caption and the people left out, its marks placed by each shot's measured path.

## What the run shows

- **No spoken lines.** The agent set every word the recognizer returned aside as not speech, with its reasons (`music_words` in `R.json`): the recognizer's own flag (no-speech probability 0.41), her lips closed on every word, a steady pitch in the pauses, a produced beat drop at 4.36 s. All word times are the recognizer's (marked `~`), since a sound stays up under the voice.
- **Shots and flashes.** The tool finds 3 shots, joined by a fade (4.250–4.375 s) and a hard cut (6.375 s), and two flashes over one framing (7.292 s and 7.792 s) that start no shot. Both shot changes and both flashes land on a loudness peak or rise, against about 0.7 by chance. The caption is on from 0.000 to 3.833 s, measured.
- **The camera.** With the caption and the people left out, the agent gives the push-in at the start (1.25x from 0.125 to 2.042 s) and one in the car (1.21x from 4.500 to 6.250 s). It reads the whole picture's push of 2.87x at the end of the first shot as the sole coming at the lens, and it leaves out a pull-out, a pan and a tilt the `camera` run read on the thin strips of background around her, since the frames show the fire escape holding its place.
- **What the sound is** (a vocal intro over a tonal bed, a kick on a steady 0.49 s beat, the drop) is inferred from the measurements and its own spectrogram. The account says it did not hear the audio.
- `build` left one item to do: eight states of the caption region that show only the picture behind, which the agent left unread on purpose.

## From the sheet to your own version

A hand-drawn animation version of this video was made with [Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=example_readme) Swap. We have it only as a comparison picture, so we make no measured claim about it.

![The original and a hand-drawn animation version of the same shots, side by side](../../docs/media/swap_anime.jpg)
