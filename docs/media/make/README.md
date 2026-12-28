# Drawing the pictures

`make.py` draws every picture in `docs/media` but the icon: the ones that show what riffsheet measured on red-carpet and outfit-rules, three of videos made with Riffkit, and one of in-this-town and its version drawn by code. Draw them again after a release that changes a result in `examples/`, once the examples are rebuilt, so that no picture shows an older number.

| file | where it is shown |
|---|---|
| [hero.gif](../hero.gif), [hero_still.png](../hero_still.png) (red-carpet at 9.5 s) | the README |
| [example2_still.png](../example2_still.png) (outfit-rules at 1.92 s) | the README |
| [swap_anime.jpg](../swap_anime.jpg), [swap_background.jpg](../swap_background.jpg), [more_swaps.jpg](../more_swaps.jpg) (videos made with Riffkit next to their originals) | the README, and the first two in the examples' READMEs |
| [code_town.jpg](../code_town.jpg) (four frames of in-this-town over the same frames drawn by `examples/in-this-town/code`) | the README and that example's README |
| [social_preview.png](../social_preview.png) (red-carpet at 5.8 s) | links to this repository |
| `riffsheet-red-carpet-VERSION.mp4`: every frame, 1280x720 at 24 frames a second, no sound | [riffkit.ai/riffsheet](https://riffkit.ai/riffsheet) and blog posts |
| `riffsheet-red-carpet-VERSION.webp`: the video's poster, the README's still as WebP (`cwebp -q 85`) | the same pages |
| `riffsheet-red-carpet-share-VERSION.png`: the social preview under this name | links to that page |

The times, words and summaries come from the committed `examples/*/riffsheet.json` (`format_version` 3), the line of facts beside the name and how each shot comes in from `riffsheet.md`, and the beats, their names and times, from the agent's account under Beats and why it holds (a numbered heading with its times after the name, or a list item with its times first), so the pictures say what the examples say. A spoken line's time and a caption's are drawn in teal where the tool gave them and in black where the agent did, as `riffsheet.json` records, and a spoken line's words in black where the agent fixed their spelling. A line's start or end the tool did not settle on the voice (`recognizer` in `riffsheet.json`: the speech recognizer's time, or a `parted` sound's) carries a `~`, as in `riffsheet.md`, and the key then says what it means. Only what those files do not hold comes from a new scan of the example's video: the loudness curve, its peaks and rises, and each shot's times. The script stops if that scan finds other shot changes or flashes than the example has: then rebuild the example first. Two things are written out in `draw.py`: the one line about each stretch of red-carpet (`RED_CARPET`), shortened from the agent's account; and for each of its beats, one of the tests its account lists under What your version has to keep (`RED_CARPET_KEEP`), word for word. The script stops if one of those tests is not in the account or the beats are not as many. Check both when the example's shots, times or account change.

The pictures of videos made with Riffkit are frames of its comparison videos on riffkit.ai, chosen by number in `make.py` (`SWAPS`), with the tags "original" and "new version". They show nothing riffsheet measured, so a release does not change them; they change only when those videos or the frames chosen do. The same goes for `code_town.jpg`, whose frames `TOWN_FRAMES` names.

## How to draw them

You need macOS (the text is in its Helvetica Neue), ffmpeg as the README says, `cwebp` (`brew install webp`) and Python 3.10 or newer with Pillow, which only these scripts use. From the repository root:

```
python3 -m venv /tmp/riffsheet-media
/tmp/riffsheet-media/bin/pip install pillow==12.3.0
/tmp/riffsheet-media/bin/python docs/media/make/make.py /tmp/riffsheet-media/work
```

To draw `code_town.jpg` too, run `sh examples/in-this-town/code/make.sh` first and give `make.py` the frames it leaves as a second argument, `examples/in-this-town/code/frames`; without it, that picture is left out.

It downloads the videos of red-carpet and outfit-rules and four comparison videos from riffkit.ai, scans the two with this checkout's tool (no transcript is needed), and takes about a minute. The results are in `/tmp/riffsheet-media/work/out`. Then:

1. Look at each picture, and at the video around each change: the caption's off time, the shot changes and the flashes.
2. Put the new files in place (`cp /tmp/riffsheet-media/work/out/media/* docs/media/`), commit and push.
3. Upload [social_preview.png](../social_preview.png) by hand in the repository's Settings, under Social preview: GitHub does not read it from the repository.
4. On riffkit.ai, add the files from `out/site` to its `/showcase` folder and point the pages to them. Browsers keep a `/showcase` file for 30 days without asking again, so a changed picture always needs a new name, which is why the version is in it. Leave the older files there: pages people already have open still load them.

## Checking them on another computer

The files for 0.4.0 were drawn on macOS 27.2.1 (Apple silicon) with Python 3.14, Pillow 12.3.0, ffmpeg 8.1 (x264 core 165) and cwebp 1.6.0. Two runs give the same files byte for byte (`cmp A B`); for 0.3.1, so did Homebrew's Python 3.11 with the other versions the same. With other versions the bytes can differ while the pictures are the same. To compare two PNG or GIF files picture by picture (two JPEG files from different versions are seldom exactly the same, but should come close):

```
ffmpeg -hide_banner -i A -i B -lavfi psnr -f null -
```

`average:inf` at the end means that every pixel is the same.
