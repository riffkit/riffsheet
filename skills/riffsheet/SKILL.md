---
name: riffsheet
description: "Analyze a short video shot by shot on this machine and write a riffsheet: every cut, the camera, the people, objects and place, the on-screen text, the spoken lines with their timing, and why the video holds a viewer, beat by beat, with what to keep when making your own version. Use when the user gives a short video file (a TikTok, Reel, Short, ad or clip up to about a minute) and asks to break it down, analyze it, explain why it works or went viral, describe it shot by shot, write a video breakdown, list its cuts or captions, plan a remake of it, or check a remake against it. Typical requests: 'break down this video', 'analyze this TikTok', 'why does this ad work', 'go through it shot by shot', 'what makes this go viral', 'I want to make my own version of this'."
---

# riffsheet

You cannot watch a video; you can read stills, text and numbers. This skill gives you a local tool that measures a video (cuts, stillness, captions and graphics and how they move, the camera's framing at each cut and its moves, loudness and the sound under the voice, word timing) and lays out the pictures you ask for. You recognize and judge, by the tool's views or your own means, and mark what each checkable statement rests on. The tool checks every mark it can against its measurements (a measured number against the values of its own kind), lists the measured items you have not accounted for, and gathers the evidence an independent verifier checks the words of each statement against, a measured one's against what was measured. Then it writes the riffsheet.

Output, in the folder `build --out` names (without `--out`, in `out/` inside the scan folder):
- `riffsheet.md`: the account a person reads, beat by beat, with what was verified on its first line.
- `riffsheet.json`: the complete data (format in `schema/riffsheet.schema.json`).

## When to use it

- The user has the video as a file on this machine. For a link, ask them for the file; this tool does not download videos.
- The video is short: made for clips up to about a minute (it runs on longer ones with the overview spaced further apart, and past three minutes warns what will be slow).
- Needs ffmpeg 7 or newer and Python 3.9 or newer. Spoken words need a word-timed transcript: the tool's own path is the optional `faster-whisper` package and its speech model, and `check` says whether they are here and what getting them costs.

## Commands

Change into this skill's folder (the folder that holds this SKILL.md) and run from there, or give the full path to `scripts/riffsheet.py`. In this file and the references, `rs` is short for `python3 -I scripts/riffsheet.py`: write it out in full in each command you run (`rs check VIDEO` is `python3 -I scripts/riffsheet.py check VIDEO`), since each command may run in a new shell, where a function or alias set in an earlier one is gone and the working folder may be back where it started: start each command with `cd` to this folder, or give the full path to `scripts/riffsheet.py`. Write boxes and arguments out too: a command, box or argument list kept in a shell variable reaches the program as one word in zsh and fails. Every command runs on any Python 3.9 or newer; only `transcribe` needs the `faster-whisper` package, so if that is installed in a virtual environment, start every command with that environment's Python in place of `python3` (`check` prints the start to use, after "run every riffsheet command with"). The summary's NEXT lines and the other commands the tool prints name the Python it ran under and the tool's full path, so they run from any folder: write each out as printed, filling in what it leaves to you (a box, a time, a word range; `references/METHOD.md`, section 4, says when to change the box of a `text` command); a command the tool names in a sentence (`mouth --words 0-2`) is written out in full like any other.

```
# rs = python3 -I scripts/riffsheet.py (or /path/to/venv/bin/python -I scripts/riffsheet.py), written out in each command
rs check VIDEO                              # facts: what this machine has for an analysis (no network)
rs transcribe VIDEO --out T.json            # word-timed transcript (optional; needs faster-whisper)
rs scan VIDEO --out DIR --transcript T.json # measure everything; its summary prints it all
rs build DIR                                # the sheet: words, pace, stillness, and the ledger to account for
rs text DIR --box x0,y0,x1,y1 --name NAME   # each state of a caption or text region, with times
rs element DIR --box ROUGH --at T --name N  # measured box and times of a card, logo, sticker or pane
rs track DIR --from S --to E --box B --name N   # how a caption or graphic comes in, moves and leaves
rs camera DIR --leave-out B[@S-E] ... --name N  # every shot's camera and cut's framing on the background
rs zoom DIR --at T [--box B]                # large sharp view, for clothing, products, small print
rs frames DIR --from S --to E [--box B]     # every frame of a window, for motion and order
rs mouth DIR --box B --words A-B            # is this person saying this line (its word range)
rs color DIR --at T --box B [--ref R]       # measured colors with plain names
rs hear-check DIR                           # whether you can hear: a test the tool sets and marks
rs listen DIR                               # once hear-check succeeds: the sound, cut into files to open
rs build DIR --judgment J.json --out OUT    # write the riffsheet, checking every source mark and the ledger
rs verify DIR --judgment J.json --out V     # each statement with its evidence, for an independent verifier
rs build DIR --judgment J.json --verified V --out OUT   # the same, with the verifier's answers
rs compare OUT REMAKE_DIR [--read R.json]   # a remake's scan against the riffsheet: structure and times
```

One folder per video keeps things apart. For `~/Downloads/ad.mp4`, a folder such as `~/riffsheet/ad/` holds `T.json` (the transcript), `scan/` (DIR: the tool's pictures and measurements; follow-up pictures land in `scan/look/`), `J.json` (your judgment), `verify/` (V: what the verifier is given and answers) and `result/` (from `build ~/riffsheet/ad/scan --judgment ~/riffsheet/ad/J.json --out ~/riffsheet/ad/result`). Keep your own files, the images and sound you make yourself among them, out of the scan folder. A new `scan` into a scan folder (to add a transcript later, say) starts its analysis over: it removes what the follow-up commands wrote there and the hearing check, so run them again after it.

Boxes are fractions of the frame, `x0,y0,x1,y1`, `0,0` at the top left. Every time shown is the true time of that frame.

Talk to the person in their language: every question, every report on progress, and the result.

## What this analysis needs, and asking for it

The tool reports facts and measures. You judge what this analysis needs and choose how to get it. The person agrees to anything that costs them something.

- **Judge the need yourself**, from the person's request and from what you see in the pictures. A request for the cut list and the on-screen text alone does not need speech recognition, though the video has an audio track; a person talking to the camera, with a request to make their own version, does. Mouths that stay closed do not settle it: a voice-over cannot be seen, so when the request rests on what is said, the speech is needed.
- **Judge it when it appears**, not only at the start. Whenever you find you need something you do not have, run `rs check VIDEO`, then ask.
- **`check` states facts** and uses no network and changes nothing: ffmpeg, the tool's own speech recognition path, and whether the hearing check's sound can be made here (it needs a speech synthesizer), with what each adds, whether it is here, what preparing it costs (download size, space on disk, time, the network) and the commands that prepare and remove it. Its knowledge is a closed list, and its last line says so: it knows nothing about other tools on this machine. If ffmpeg is missing, tell the person; nothing can be analyzed until they install it.
- **Ask once**, in the person's language, before preparing or using anything that costs them something. Say what it adds to this analysis and every cost: each download's size, the space on disk, the time, that it uses the network, any system package it needs (installing one changes the machine and usually needs administrator rights: on Debian and Ubuntu, the tool's virtual environment needs `python3-venv` and the hearing check needs `espeak-ng`; `check` says when one is missing), and whether it would send their audio or video to an outside service (the tool's own path sends nothing; a service you propose may, and so may your own model provider, which receives what you open). Take the tool's numbers from `check`, never from memory; for anything else, say what you know of its cost and what you do not. Nothing is forbidden: the person decides. Then wait for the answer.
- **Never prepare anything without a yes, and never carry on without saying what the result will lack.**
  - **Yes** to the tool's own path: run the commands `check` printed under "prepare it", in order (the model comes only with `transcribe --download`); from then on start every command with what it printed after "then run every riffsheet command with", run `check VIDEO` that way again to see it ready, and go on.
  - **No**: go on without it, and tell the person once what the result will lack. Run `scan` without `--transcript`: the riffsheet then says the speech was not transcribed and why, and never that nobody speaks.
- **Which speech recognizer is your choice.** `scan` needs a word-timed transcript in the format `transcribe` writes (`references/TOOL.md`). The tool offers one tested path, `transcribe` (faster-whisper with the `small` model), and `references/TOOL.md` gives what its measurements found for it. You may use another recognizer, another model size or a transcript the person supplies; give `scan` `--transcript-by "what made it"` (a transcript `transcribe` made needs nothing). The riffsheet records what made the transcript, and says plainly when it was not the tool's tested path.
- **Your own means.** Besides the tool's views you may use your own (frames you extract yourself, your own analysis of the sound, a source you looked up; anything that costs the person something, they agree to first). Mark each statement that rests on them where you write it, `{words|own:what you used}`, or cite an image you made by its path, `{words|seen:PATH@T}`; a fact with no place in the prose goes under `own_means` in the judgment file, with what you used. When you need something and find no way to get it, record the gap under `tool_gaps`. `riffsheet.md` shows both lists.

## Sound: inferred from the measurements, or heard after the hearing check

The tool cannot hear. It measures the sound on 10 ms levels, in bands: loudness, where each sound starts and stops (rises and drops, timed to 10 ms), where the voice pauses and what the sound holds there and in the gaps between words (QUIET STRETCHES, UNDER THE VOICE), whether onsets repeat at a beat (PULSE), how the track ends (END), and numbers over each stretch (SOUND WINDOWS: level, the quietest 20 ms, each band, how steady its pitch holds and at what period, how still its spectrum holds, sharp hits). What a sound is reaches the riffsheet in one of two ways:

- **Inferred** from those numbers and the other measurements, citing what it rests on: `{only the voice, with near silence under it|inferred:sound:1-9}` (`references/METHOD.md`, section 6). This needs no hearing check, and it is never written as heard. When you cannot hear, infer what lies under the voice (nothing, the recording's own noise, a music bed) and whether a sound is an added effect from the measurements, and say it with this mark; do not leave it unjudged where the numbers settle it. SOMETHING CONTINUES says only that the level stays up between words: pitch stability, harmonic ratio and PULSE tell noise from music.
- **Heard**, only by an agent that took the hearing check and got it right. Some agents run on a model that takes sound as input; most do not, and what you believe about your own abilities is not evidence. So whether you can hear is settled for this analysis by a test the tool sets and marks:
  1. After `scan`, when the video has an audio track: `rs hear-check DIR`. It writes a short sound file in which a voice says six digits.
  2. Open `DIR/hearing/check_1.wav` (the file it names) the way you open the pictures: with the tool that reads a file into your input, the one that shows you an image. If your model takes sound as input, the file reaches you as sound: listen to it, then answer with the six digits you heard, in order, and nothing else: `rs hear-check DIR --answer DIGITS`. Answer `rs hear-check DIR --cannot-hear` only after trying, when opening the file gives you nothing to listen to (an error that the file type is not supported, raw bytes, or a description of the file in place of its sound). Not knowing whether you can hear is no reason to answer it: open the file first. For most agents `--cannot-hear` is the honest answer, and it costs the analysis little: what the sound is can still be inferred.
  3. Never work the digits out by measuring the file (decoding it, a speech recognizer, a script, its waveform or spectrum): a check passed that way would make everything you later say you heard an invention.
  4. Once the check succeeds, `rs listen DIR` cuts the video's sound into files: open them as sound, and write what you hear, not what the pictures make you expect, under `heard` in the judgment file or in a `heard:CLIP` mark (`references/METHOD.md`, section 6). Each such statement goes out marked heard by the agent, and the sound then reaches your model provider as the pictures do. Without a passed check, `build` refuses every statement given as heard and writes nothing (exit status 3).

## How to do it

Follow `references/METHOD.md` from start to finish; `references/TOOL.md` says what each command prints and its limits. In short, a loop:

1. **Measure.** With the tool's speech recognition: `rs transcribe VIDEO --out T.json; rs scan VIDEO --out DIR --transcript T.json && rs build DIR` (a `;` after `transcribe`: if it fails, it leaves in T.json why, and `scan` records it, so the riffsheet says the speech recognition failed and why; tell the person). Without speech recognition: `rs scan VIDEO --out DIR && rs build DIR`. With a transcript made another way: `rs scan VIDEO --out DIR --transcript T.json --transcript-by "what made it"`.
2. **Read the ledger, and look.** The summary prints every measurement, and the build sheet ends with the ledger: each measured item your analysis has to account for, by id (`cut:2`, `line:L3`, `loud:4`, `camera:S2`, `sound:5`). In one step, open the overview sheets (and `jumps.jpg` when listed) and, with an audio track, take the hearing check.
3. **Analyze freely.** In one step, point the tool at what matters: `text` on each caption region, `element` on each card, logo, sticker or pane, `track` on what comes in or moves with an animation, `camera` once over the video with what is not background left out (captions, marks, a person, a pane, each found on the frames) when the camera or a cut's framing matters and the picture does not move as one, and only the views your questions need (`zoom`, `frames`, `mouth`, `color`); use your own means where they serve better. Open an image only when it answers a question you have.
4. **Write, mark and build.** Write the judgment file (`references/METHOD.md`, section 9), marking the source of every checkable statement: `measured:ID`, `seen:VIEW`, `inferred:ID,…`, `heard:CLIP`, `own:WHAT`, or `?` when you are not sure. Run `rs build DIR --judgment J.json --out OUT` and fix what it lists (failed marks under SOURCES; ledger items under LEDGER: cite each, use it, or list it under `skip` with why) until it prints `CHECKS: all passed` (it says so only when every check ran and none failed; a check that did not run is listed with why).
5. **Verify.** `rs verify DIR --judgment J.json --out V`. Where your host can start a subagent with a fresh context, start one and tell it only to read `V/README.md` and do what it says; give it nothing else. Where it cannot, do the verifying as a step of its own that looks only at `V/README.md`, `V/claims.json` and the files in `V/packs/`. Either way it writes `V/answers.json`. Then `rs build DIR --judgment J.json --verified V --out OUT`. Rewrite or remove each statement listed as REFUTED, run `verify` into the same V and build again, until nothing is refuted.

Batch independent commands and images into one step: each step costs a full re-read of the conversation.

Then report to the person (below), and say what the analysis lacks: anything that did not run or ran by other means, whether the sound was heard, how many statements the verifier confirmed (the paragraphs at the top of `riffsheet.md`), and what it could not judge.

## Telling the person

`riffsheet.json` and `riffsheet.md` stay in English: they are what the tool's checks read. Do not write a translation of them unless asked. Report in your reply, in the person's language, the way a person wants to read it:

1. One plain line per shot, with its time, saying what is seen: who and what, doing what. Not how it is framed.
2. Why the video holds a viewer, and what their version has to keep.
3. What the analysis lacks, and where the files are.

Spoken lines and on-screen words stay in the video's own language, exactly as `riffsheet.md` gives them, in quotation marks; you may follow a quote with its meaning in their language in parentheses. Times and numbers are those of `riffsheet.md`.

Only when the person asks for the whole riffsheet in their language, write `riffsheet.<code>.md` beside the English files, where `<code>` is the two-letter code of their language (`riffsheet.zh.md`, `riffsheet.es.md`, `riffsheet.ja.md`). Rewrite it whenever `riffsheet.md` is rebuilt. It is your own writing: the tool neither writes nor checks it.

- The first line, in their language, says that it renders the checked English `riffsheet.md` beside it, which wins wherever the two differ (in Chinese, for example: 本文是同一文件夹里经过检查的英文版 riffsheet.md 的中文译本；两者不一致时，以 riffsheet.md 为准。).
- Everything in `riffsheet.md` is there, in the same order, in their language: the title, every line and paragraph under it, every heading, every beat and every list item. Nothing is summarized, added or left out.
- Unchanged, character for character: every time and time range (`00:02.4–00:04.1`, `2.375 s`), every number with its unit (`-10 dB`, `0 of 3 cuts`, `8.042 s`, `0.052 s`), and every spoken line and on-screen word in quotation marks, which stay in the video's own language exactly as `riffsheet.md` gives them (spelling, case, punctuation). You may follow a quote with its meaning in their language in parentheses.
- Names of files, commands and fields (`riffsheet.json`, `zoom`) stay as they are; ordinary English words, the pace and measure words among them (`measured`, `brisk`, `locked`), are translated.

## Making their own version

Section 11 of `references/METHOD.md` says what can be rebuilt with code or an editor, where footage of people, places and products comes from (a camera or a video model), and how `compare` checks a remake against the riffsheet. Riffkit (https://riffkit.ai/?utm_source=riffsheet&utm_medium=skill&utm_campaign=riffsheet&utm_content=skill_md) makes that footage from the original video.
