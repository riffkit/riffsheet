# Example: red carpet (12 seconds, edited to music, nobody speaks)

A video of ours: a young woman slumps on a fire escape at dusk under the caption "can't tonight, way too much going on", kicks her sneaker into the lens, and the picture fades into a car at night, then a red-carpet arrival at a hotel. Watch it at https://riffkit.ai/showcase/hero-center-v2.mp4 (not included here). It was made, and last rebuilt, with riffsheet 0.3.2 and earlier releases: its `judgment.json` and its `riffsheet.json` (`format_version` 2) are in the form of those releases, not in the account and readings of 0.4.

## How this result was made

A coding agent that had never seen the project followed `SKILL.md` with the code in this repository, starting from the video file alone. It took about 6 to 7 minutes, 38 commands and 21 images opened. Nothing it wrote was edited, except one time in its judgment file for riffsheet 0.3.0 (below).

The agent ran on a file called `video.mp4`, and the report's heading is taken from the file name. The result here was rebuilt from the same video named `red-carpet.mp4`, by replaying its commands in order (`commands.txt`) with its judgment file (`judgment.json`). The rebuilt `riffsheet.md` and `riffsheet.json` were identical to the agent's except for the heading. Since then one line of `riffsheet.md` has changed with a fix to the tool: the line under the heading said "no speech (en)", as if the speech were in English; it now says "no speech · on-screen text in en". With riffsheet 0.2.0, `riffsheet.md` also says near its top that the sound was not judged (no hearing check was taken in that run) and lists, in a section of its own, what the agent recorded as missing from the tool; `riffsheet.json` records how each optional stage ran and that no hearing check was taken. In `commands.txt`, `rs` is short for `python3 -I <skill folder>/scripts/riffsheet.py`, the tool's full path written out, and the commands run in the video's folder, so the folders they name are relative to it.

With riffsheet 0.3.0 the result was rebuilt the same way, with a fresh transcript, and with the one edit to the judgment file. The agent ended its fourth segment and its third slot at `"S4.end"`, the end of shot 4 as the tool then counted shots: the second flash, at 7.792 s, started shot 5. Since 0.3.0 a flash over one framing starts no shot, so the scan has 3 shots and `build` stops on a shot the scan does not have. In both places `"S4.end"` is replaced by the time it stood for, `7.792`, so every beat keeps its times. Two lines of `riffsheet.md` changed, and a paragraph was added:

- The line under the heading says `3 shots` instead of `5 shots`: the flashes at 7.292 and 7.792 s no longer start shots.
- The line on sound and picture counts the shot changes, `2 of 2 shot changes (1 cut, 1 fade)`, and the flashes, `2 of 2 flashes`, apart, each against its own chance figure (about 0.5), instead of `4 of 4 cuts` against about 0.9.
- Under the line under the heading, a paragraph (**Set aside as not speech.**) gives the Korean words the agent set aside, with their times and its reason, where the file had said only `no speech`.

In `riffsheet.json`, `format_version` is 2; `_local.cuts` holds 4.25 and 6.375, and the two flashes are under `_local.non_cut_changes` and `_local.sound_at_picture.flashes`; the measured claims say `fade at 00:04.2` and `flash at 00:07.3` and `00:07.8`; `camera_still_share` covers S1 to S3; `metadata._src.speaking_mode` is `inferred`, since `none` rests on the agent's judgment that those words are not speech; and the caption no longer carries the fill #76ACDA, the box and the size measured from the sky, which the tool now withdraws with its reason (its note reads `style withdrawn:`). The agent's own words are unchanged, so they describe the run it made: its tool gaps about the flash frames and the fixed-layer test, its caption's `why`, and the measurements its prose quotes from that scan. The wide shot's still share of 0.92 and the 0.42 and 0.40 in the first two seconds of the last stretch were measured on shots 3 and 5 of that scan; the scan of 0.3.0 has one shot from 6.375 s to the end, still 0.37 (0.90, 0.23, 0.49, 0.34, 0.18 and 0.12 for each second). The change at 4.250 s that the prose calls a measured gradual change is now named a fade. The pictures in `pictures/` are the ones it saw.

With riffsheet 0.3.1 the result was rebuilt the same way (#12). The caption's off time is 3.833 s, where the frames show it gone, instead of 4.042 s: two lines of `riffsheet.md` give it as `00:00.0–00:03.8` instead of `00:00.0–00:04.0`, and in `riffsheet.json` its time range ends at 3.833. The withdrawn fill its note names, measured over the now shorter state, is #79ADDB instead of #76ACDA.

| file | what it is |
|---|---|
| `riffsheet.md` | the account a person reads, beat by beat |
| `riffsheet.json` | the complete data, with where each value came from |
| `judgment.json` | what the agent wrote: its reading of the pictures |
| `commands.txt` | every command the agent ran, in order |
| `pictures/` | five of the pictures it worked from (below) |

Look first at:

1. `riffsheet.md`.
2. [pictures/overview_01.jpg](pictures/overview_01.jpg): the first overview sheet, one cell every half second.
3. [pictures/top_caption.jpg](pictures/top_caption.jpg): the caption, with its measured on and off times.
4. [pictures/frames_3.25_4.50_01.jpg](pictures/frames_3.25_4.50_01.jpg): consecutive frames of the kick into the lens (the first of two pages).
5. [pictures/mouth_5.90_6.37_50-28-78-44.jpg](pictures/mouth_5.90_6.37_50-28-78-44.jpg): her mouth at every frame while speech recognition reports words.
6. [pictures/zoom_5.00_00-00-100-75.jpg](pictures/zoom_5.00_00-00-100-75.jpg): a close view the dress and gloves were checked on.

## What the agent was unsure of, and what went wrong on the way

- Nobody speaks, but speech recognition returned a short Korean phrase. The agent checked her mouth frame by frame (closed), set the phrase aside as not speech with its reasons (under `music_words`), and wrote no spoken lines. It listed whether the phrase is a sung lyric, a voice in the track or a misrecognition as not judged. We checked that later, outside its run: two larger speech recognition models, given no hint, returned English words from the track and neither returned this phrase, so it is most likely a misrecognition. Since 0.3.0 the scan flags these words POSSIBLY NOT SPEECH: the recognizer's own no-speech probability for them is 0.41.
- The caption was not found as a fixed layer (the picture behind it moved too little for the test); the agent took its box by eye from the overview and read it with `text`. Since 0.3.0 the scan names the seconds that test did not cover (0.000–3.000, 5.000–6.000 and 8.000–12.042 s) and says to take the box of a caption the overview shows there from the overview, as the agent did.
- The caption's measured color was wrong: it came from the sky behind the first letters. The agent gave its own reading, white lettering with a faint shadow, and said why in the caption's `why`. Since 0.3.0 `text` withdraws that measurement (the measured layer reaches the left edge of the box, and the region has no other color to check it against) and prints NO STYLE MEASURED with the reason for each state.
- Up to 0.3.0 the caption's measured off time was 5 frames late, and the agent did not catch it: `text` gave 4.042 s (`00:04.0` in `riffsheet.md`), but the caption is gone from 3.833 s, while the sole fills the picture behind it; the tool missed that change of the caption over the sole. Since 0.3.1 it gives 3.833 s (#12).
- Two points are left uncertain: whether the woman in the wide shots is the same woman as in the close views, and whether the camera starts to move in the last second.
- Sound and picture, as measured: both shot changes (the fade out of the white frame and one hard cut) land on a loudness peak or rise, against about 0.5 expected by chance, and so do both flash frames, which the agent describes as flashes, against about 0.5. Up to 0.2.0 the tool counted all four as cuts (4 of 4, against about 0.9). The tool measures when sound events happen, not what they are.

## From the sheet to your own version

A hand-drawn animation version of this video was made with [Riffkit](https://riffkit.ai/?utm_source=riffsheet&utm_medium=github&utm_campaign=riffsheet&utm_content=example_readme) Swap. We have it only as a comparison picture, so we make no measured claim about it.

![The original and a hand-drawn animation version of the same shots, side by side](../../docs/media/swap_anime.jpg)
