# Example: red carpet (12 seconds, edited to music, nobody speaks on camera)

A video of ours: a young woman sits on a fire escape at dusk under the caption "can't tonight, way too much going on", kicks her sneaker up into the lens, and the picture fades out of white into a car at night, then cuts to a red-carpet arrival at a hotel. Watch it at https://riffkit.ai/showcase/hero-center-v2.mp4 (not included here). It was made with riffsheet 0.4.0: `riffsheet.json` is `format_version` 3.

## How this result was made

On 2026-12-03 a fresh coding agent followed `SKILL.md` with that skill, starting from the video file. By its own account it took about 10 minutes, from reading `SKILL.md` to its last build. It ran 29 of the tool's commands, in `commands.txt` in order, and opened 25 images. It wrote the account (`A.md`) and the readings file (`R.json`), and `build` put the tool's measured tables into the account to make `riffsheet.md` and `riffsheet.json`. Nothing it wrote was edited.

Along the way:

- It ran speech recognition six times. On the whole track, left to detect the language, the recognizer chose Korean (probability 0.40) and returned a stock phrase at 5.98–7.22 s, over the music, while the caption is English; in English (`transcribe --language en`) it returned "Sorry, I cannot hear you. I'm kind of busy" and then "I'm kind of busy" four more times. The agent then cut the audio at 4.25 s, where the fade begins, and ran the tool's speech recognition on each part, in English and with the language detected: on the part after the cut neither returned a word; on the first 4.25 s, in English, it returned the line once, and with the language detected, another stock Korean phrase. It scanned the video again with the English transcript of the first 4.25 s and said how it was made (`scan --transcript-by`), so the riffsheet says the words were not transcribed by the tool's tested path. It then ran again the commands whose results the new scan had cleared, which is why `commands.txt` holds the scan, a plain `build`, `text` and `camera` twice.
- Besides the tool, it used ffmpeg of its own to cut the audio and to take one frame at 1.0 s, and a few lines of Python on that frame's pixels to measure the caption's height, place and fill: the tool measured no style for the caption, since the picture behind it moves. Its readings say so.

To check that the result rebuilds, we replayed `commands.txt` in order, in a fresh folder, with the same video and the same readings and account files, using the released 0.4.0. Before the commands that read the cut audio, we made it with these two commands, which with ffmpeg 8.1 give the agent's two files byte for byte (it did not record its own):

```
mkdir own
ffmpeg -i red-carpet.mp4 -vn -af atrim=0:4.25 own/audio_0_4.25.wav
ffmpeg -ss 4.25 -i red-carpet.mp4 -vn own/audio_4.25_end.wav
```

All six transcripts, `riffsheet.md` and `riffsheet.json` came out byte for byte the same as the agent's. In `commands.txt`, `rs` is short for `python3 -I <skill folder>/scripts/riffsheet.py`, and the commands run in the video's folder, so the folders they name are relative to it. The agent built into `result/`. The `riffsheet.md` and `riffsheet.json` here are a later replay's, made the same way with 0.4.1 (`CHANGELOG.md`, 0.4.1). Replayed with the first changes made for 0.4.1, they differed from the agent's in one list: the rises, drops and peaks with no word under them are now set against the spoken lines' words only, and as the agent set every word aside as not speech, the list holds all 74 of the scan's loudness events, where the agent's held 69 (the five that lie under its words were left out); `riffsheet.md` calls it "Rises and drops with no word of a spoken line under them". Replayed with the changes after that, `riffsheet.md` came out the same, and `riffsheet.json` lists two more things to do (`_local.todo`): the two stretches of the first shot over which the camera's fit is unresolved for one or two frames (3.167–3.250 s and 4.167–4.208 s), to be looked at frame by frame (the agent's `frames` run over every frame from 3.6 to 4.45 s came before its second scan, which starts a new analysis). Replayed with the changes after that, `riffsheet.md` came out the same again, and those two items name the section of `references/METHOD.md` to read in its own words. Replayed with the latest changes, both came out the same.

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
3. [pictures/mouth_-0.15_3.33_30-18-72-42.jpg](pictures/mouth_-0.15_3.33_30-18-72-42.jpg): her mouth at each word of "Sorry, I cannot hear you. I'm kind of busy", closed on every one.
4. [pictures/frames_0.00_3.60_02.jpg](pictures/frames_0.00_3.60_02.jpg): the end of the agent's sheet of every fourth frame from the start: she looks into the lens at 3.000 s, and the sole of her sneaker comes up at it under the caption.
5. [pictures/cam.jpg](pictures/cam.jpg): the `camera` run with the caption and the people left out, its marks placed by each shot's measured path.

## What the run shows

- **No spoken lines.** The agent set every word the recognizer returned aside as not speech, with its reasons (`music_words` in `R.json`): the recognizer's own flag (no-speech probability 0.46), her lips closed on every word, the sound staying up in every pause, with a held pitch in two of three pause windows, and the first word held on a steady pitch. All word times are the recognizer's (marked `~`), since a sound stays up under the vocal in both pauses between its words.
- **Shots and flashes.** The tool finds 3 shots, joined by a fade (4.250–4.375 s) and a hard cut (6.375 s), and two flashes over one framing (7.292 s and 7.792 s) that start no shot. Both shot changes and both flashes land on a loudness peak or rise, against about 0.7 by chance; the caption's appearance does not, against about 0.2. The caption is on from 0.000 to 3.833 s, measured.
- **The camera.** With the caption and the people left out, the agent gives the push-in at the start (1.25x from 0.125 to 2.000 s) with a slow tilt down, which it calls its least certain number (only narrow strips of background are left beside her), and one in the car (1.25x from 4.500 to 6.250 s). It reads the push-in the `camera` run finds from 3.750 s as the sole arriving, not the camera, and the last shot's camera as still.
- **What the sound is** (a vocal over a soft tonal bed, a near-quiet lull with a sharp hit at 3.41 s, the drop at 4.36 s, then a low hit every 0.49 s) is inferred from the measurements. The account says nothing was heard.
- `build` left one item to do: six states of the caption region that show only the picture behind, which the agent left unread on purpose.

## From the sheet to your own version

A hand-drawn animation version of this video was made with [Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=example_readme) Swap. We have it only as a comparison picture, so we make no measured claim about it.

![The original and a hand-drawn animation version of the same shots, side by side](../../docs/media/swap_anime.jpg)
