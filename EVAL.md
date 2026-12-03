# How accurate riffsheet is

This page says how the accuracy of a riffsheet was tested and what came out, including what the tests cannot tell you.

## When, and on what code

Tests 1 and 2 below were run on 2026-11-27, on development builds of the tool made before release 0.1.0. The code has changed since: it was reorganized, a jump cut inside one framing became a cut, and the tool now says where sound events fall on the cuts and caption appearances. Some of those changes came from these tests. The statement counts were not measured again on 0.1.0; the cut figures were (below, under [Measured on 0.1.0](#measured-on-010)).

Release 0.2.0 left the code that measures cuts, captions, stillness and loudness as it was in 0.1.0. It added the check of what the machine has, the record of each optional stage that ran, failed or did not run, and the hearing check. Nothing on this page was measured again on 0.2.0, and none of these tests covers what an agent says after passing the hearing check.

Release 0.3.0 changed what counts as a shot change. A flash or dip of the whole picture over one framing (a change of two or three frames, each frame inside it lighter, or each darker, than both sides, with the same framing before and after) no longer starts a shot; it is counted apart, as a flash or dip. Each shot change is named a cut, a fade or a dissolve. The release also withdraws a caption style measured from one state alone whose layer reaches an edge of the box, says why a caption style could not be measured and which seconds the search for captions that stay up did not cover, and flags words the speech recognizer itself rates as possibly not speech. The ten videos of test 1 were not available for 0.3.0, so its cut figures (24 of 25 hard cuts; 7 of 9 jump cuts) were not measured again on 0.3.0, and whether 0.3.0 counts any of their changes differently is not known. What was measured: on each of the 27 videos the test suite draws, the abrupt cuts and the jump cuts, each by its frame and whether it is a jump cut, are the same on 0.2.0 and 0.3.0. Where sound events fall in the two examples was measured again on 0.3.0 (below, under [Measured on 0.3.0](#measured-on-030)).

Release 0.3.1 changed how `text` tells when a caption leaves, and 0.3.2 when it marks a state as showing none. Caption times were measured again on 0.3.2, on a larger set than the two videos of test 1 (below, under [Measured on 0.3.2](#measured-on-032)); those two videos were not measured again, and nothing else on this page was.

Release 0.4.0 replaces what the agent writes and what the tool checks of it: the agent writes its own account and a short readings file, the tool puts its measured tables into the account and checks only the times the agent reads against its own edges (below, under [0.4: what the bench showed](#04-what-the-bench-showed), what led to it). Its process was scored fact by fact on ten videos, against the same agents with no tool and with 0.3.2 (below, under [Measured on 0.4.0](#measured-on-040)). Tests 1 and 2 below were run on the process of 0.1.0, which this release no longer has, and the cut and caption figures of the tool alone were not measured again on 0.4.0.

## What the tool does to stay accurate

- It measures what can be measured instead of estimating it by eye: cut times and how each shot comes in, the frame on which each caption appears and the frame on which it is gone, and the camera's moves, from the frames; loudness, where each spoken word starts and ends and the pace of each line, from the sound. Where the evidence does not settle a measurement, the value is left out and said to be not measured.
- Each value in the riffsheet's tables says whether the tool measured it or the agent read it on frames. A time the agent read is set against the tool's own edge for the same item and said to agree, to differ by so many frames, or not to be measured there; the agent's reading stands.
- The tool reads nothing the agent writes in words: what the pictures show and what a sound is are the agent's account, and the tests below are what measure it.

## Test 1: statements checked against the frames

### What was tested

Ten short videos, 8 to 45 seconds long, in English, Chinese and Korean. They cover the common short-video formats: talking to the camera, product videos, screen recordings, outfit videos and fast-cut edits.

Each video was analyzed blind: a coding agent followed `skills/riffsheet/references/METHOD.md` with the tool, starting from the video file alone, and produced a riffsheet.

Each riffsheet was then checked statement by statement against the video's frames by a separate agent that had not written it. Each statement was marked correct or wrong, and things the frames show that the riffsheet left out were counted as missed.

For two of the videos, cuts and captions were also checked against frame-by-frame ground truth.

### Results

| measure | result |
|---|---|
| statements judged across the ten videos | 649 correct, 23 wrong, 17 missed |
| hard cuts found (six videos checked for cuts) | 24 of 25, with no false cut |
| caption on and off times (two videos with frame-by-frame ground truth) | exact to the frame |
| agent time per video | about 4.5 to 8 minutes |

Of the statements made, about 97 in 100 were judged correct. The known measurement limits are listed at the end of `skills/riffsheet/references/TOOL.md`.

## Test 2: a fact list made first, then the output scored against it

Test 1 starts from what the riffsheet says, so it cannot see what the riffsheet never mentions. This test starts from the video instead. Anyone can repeat it on any tool that describes videos:

1. Before looking at any output, build an inventory of checkable facts about the video from every one of its frames and from its sound: cut times, caption words and times, what each person wears and does, objects, the place, the camera, the spoken lines and their times. Each fact gets its time and the evidence that settles it (a frame, a measurement), and is worded so that it can be checked as true or false.
2. Score the tool's output fact by fact, wherever and however the output expresses each fact (prose, a table, a data field): stated exactly; stated partly or less precisely; contradicted; not mentioned; marked by the tool itself as uncertain; or left open by the tool.
3. Check every statement in the output that matches no fact against the frames. True ones become new facts on the list; false ones are counted as false statements.
4. Report how much of the list the output states, and of what it states outright, how much is right.

### Result

One 10.6-second video that had played no part in developing the tool, one run. The inventory held 116 facts; 21 more were added from true statements found while scoring, 137 in all.

| facts (137) | count |
|---|---|
| stated exactly | 64 |
| stated partly or less precisely | 36 |
| contradicted | 0 |
| not mentioned | 31 |
| marked by the tool as uncertain | 4 |
| left open | 2 |

Beyond the list, 3 statements were false. Of what it stated outright (facts stated exactly, facts contradicted and false statements), about 96 in 100 were right.

The changes this test led to are in release 0.1.0 and later; the numbers above are from the run before them.

## Measured on 0.1.0

On the code of release 0.1.0:

| measure | result |
|---|---|
| hard cuts on the six videos of test 1 checked for cuts | 24 of 25 found, with no false cut (unchanged) |
| jump cuts inside one framing, on one 45-second talking video with 9 | 7 found as cuts, 2 not found |
| first runs by agents new to the project, on 5 videos (10, 19 and 45 seconds, and the two examples of 12 and 8 seconds) | each finished without help in about 4 to 8 minutes; not scored statement by statement |

## Measured on 0.3.0

Where sound events fall, as the tool measures it in the two examples (times only, not what the sound is), with each example's commands replayed on its video. Each cell is the tool's own line, less the words "land on a loudness peak or rise (within 0.052 s)" and the count of peaks and rises:

| example | shot changes | flashes and dips | caption appearances |
|---|---|---|---|
| `examples/red-carpet` (12 s, edited to music) | 2 of 2 shot changes (1 cut, 1 fade); about 0.5 would by chance | 2 of 2 flashes; about 0.5 would by chance | 0 of 1 caption appearances; about 0.1 would by chance |
| `examples/outfit-rules` (8 s, spoken) | 0 of 3 cuts; about 0.4 would by chance | no flashes or dips to compare | 4 of 5 caption appearances; about 0.7 would by chance |

On 0.1.0 and 0.2.0 the red-carpet row read 4 of 4 cuts, against about 0.9 by chance: the fade and the two flashes were counted as cuts. The outfit-rules row is unchanged.

The examples have since been made again, by runs of 0.4.0; each example's README says what its run shows.

## Measured on 0.3.2

Caption times, on videos of ours whose captions we burned in ourselves (mostly 720x1280, all at 24 frames a second, captions in much the same style). Each video exists with and without its captions, so the frames that show a caption are read from where the two differ, and a place where captions stand counts only when those are the frames its captions were burned in on. `text` measured each place with one box around all the captions shown there, in four sizes. A disappearance is found when a state ends within one frame of it (the off time `text` reports), and an appearance when a state begins within one frame of it. States marked NO LAYER find neither, since the agent is told to leave them out. Where one caption replaces another at once, that is one of each. Changes within 3 frames of either end of a video are left out. That leaves 115 appearances and 130 disappearances at 51 places in 42 videos, in each size of box:

| box | appearances found (0.3.1) | disappearances found (0.3.1) |
|---|---|---|
| close: 2% of the width and 1.2% of the height around the captions | 114 of 115 (112) | 129 of 130 (129) |
| 5% of the width and 3% of the height around them | 110 of 115 (108) | 129 of 130 (129) |
| the full width, 3% of the height around them | 108 of 115 (106) | 129 of 130 (129) |
| tall: 5% of the width and 8% of the height around them | 99 of 115 (98) | 126 of 130 (126) |

`text` gives the same states, with the same times, in 0.3.1 and 0.3.2. Of what is measured here, only NO LAYER marks differ, and 0.3.2 marks no state that 0.3.1 does not. So everything 0.3.1 finds here, 0.3.2 finds too. Over the 312 boxes of those 51 places and of 27 more, in 27 other videos, that have none of these changes:

| over 312 boxes | 0.3.1 | 0.3.2 |
|---|---|---|
| states marked NO LAYER with a caption on for more than half their frames | 18 | 11 |
| other states marked NO LAYER (with no caption in any frame) | 252 (247) | 251 (246) |

In both, 1,018 extra states begin while the same caption stays on, with the same words, and 1,691 more begin while no caption is on (leaving out states with a caption change between a frame before they start to arrive and a frame after they begin). With the close boxes these are 255 and 495, so the agent has to look at each state's picture to tell which ones show a caption, and which show the same one. On red-carpet's opening caption, in 150 boxes of different sizes that hold all of it, NO LAYER is marked while the caption shows in none instead of 8, and the frame it is gone on is found in all 150 instead of 142. In 90 of them, with both versions, one state covers the whole time it shows.

The same set of videos again (78 in all, one of which has no place to measure), with each caption fading in over 0.3 s and leaving at once, and a line of text that stays throughout, as a watermark does, mostly just above the captions. Counted are the places within 12% of the height of that line whose box around the captions (3% of the width and 1.5% of the height around them) leaves all of it out: 67 places. Here each change counts on its own, when the two versions of the video confirm it; they are in 45 videos. An appearance is found when a state begins from one frame before it to the frame its fade is complete on; the rest as above. The same changes, with the line outside the box and inside it:

| box | appearances found | disappearances found |
|---|---|---|
| the captions only | 70 of 111 | 129 of 135 |
| the captions and the line | 47 of 111 | 100 of 135 |
| the captions and the line, the full width | 59 of 111 | 98 of 135 |

0.3.1 gives the same figures. So the box around a place's captions should hold nothing else that is drawn. Even then, a caption that fades in can get its on time late, no state of its own, or one marked NO LAYER: where a caption leaves as the next one fades in, the state can be marked NO LAYER while the next one shows. In the boxes around the captions only, 100 states are marked NO LAYER, and in 21 of them a caption that has finished fading in is on for more than half their frames. Captions that fade in were not measured on videos without such a line. The videos are not public, and captions in other styles may do better or worse.

## 0.4: what the bench showed

During 0.4's development, a strong model and a weaker one each analyzed four videos (8 to 45 s) in several ways, and each analysis was scored fact by fact against answer keys written beforehand for each video, the same keys for every run. Counted here are the facts each stated correctly and wrongly:

| run | correct | wrong |
|---|---|---|
| strong model alone, no tool | 314 | 8 |
| strong model, the tool as it stood then, with that version's full process (source marks on every statement, a ledger of measured items to account for, an independent verifier, the hearing check), two runs | 247 and 243 | 11 and 14 |
| strong model, the same tool, writing its own account with none of that process | 298 | 16 |
| weaker model alone | 98 | 50 |
| weaker model, the same tool, full process | 139 | 22 |
| weaker model, the same tool, writing its own account | 158 | 33 |

The full process lost facts the same agent found with the same tool and a lighter process: caption times taken only from `text` states that did not split word-by-word captions, graphic times rounded to a tenth of a second, a rule that a reading never overrules a measurement (which forced several wrong tool edges over right readings), no place for a time or a number the agent read itself, and the hearing check's framing, under which what the sound is went unjudged. Its checks prevented few wrong statements: no wrong statement was caught by the source marks, and the verifier caught one or two. Of the strong model's 16 wrong statements with the lighter process, 13 came from a wrong tool reading (a missed jump cut, a word's end the recognizer left unworded, a sound at a cut, a camera point), which 0.4's measurement changes address. So 0.4 drops that process: the agent writes its own account, a short readings file holds the times and words the tables and `compare` need, and the tool's checks are the times read against its own edges. The weaker model did better with times rendered for it (with them its spoken lines were right more often and its captions wrong less often), so the tables stay.

0.4's process itself was scored later, on ten videos (below, under [Measured on 0.4.0](#measured-on-040)). Four videos and one run of most arms is a small sample. The strong model was Opus and the weaker one Sonnet. Their breakdowns with no tool are the same files as Opus alone and Sonnet alone under Measured on 0.4.0, scored again there, which is why their counts on these four videos differ (314 and 98 here, 309 and 82 there).

## Measured on 0.4.0

From 2026-11-30 to 2026-12-03, ten short videos were each broken down by five coding agents, all running Claude models, one scored run each, and every breakdown was scored fact by fact against an answer key for the video.

### Method

- **Videos.** Ten, of 8 to 45 seconds: eight in English, one in Chinese, one in Korean. Four of them were used while 0.4 was developed (c3, c5, c6, h3); the other six (c1, c2, c4, h1, h2, h4) played no part in it.
- **Agents.** Opus alone, with no tool; Opus with release 0.3.2 and its full process; Sonnet alone; Opus and Sonnet with 0.4.0. On the four development videos also Opus with the 0.4.0 tool and no readings file: it used the tool's measurements and views and wrote its breakdown itself, with no readings file and no `build` that puts the tables in. One run of each on each video was scored. 0.4.0's last two changes came in while these runs were made: first to speech times under a steady sound, then to how the tool says it cannot tell whether a sound stays up under the voice. Opus and Sonnet with 0.4.0 ran every video again after the first, and c1 and h2, the two videos whose measured values the second alters, again after the second; the latest run was scored. So on c1 and h2 the scored runs are the released 0.4.0's, and on the other eight they are of the build before its last change, whose measured values on those eight are the released build's (only a line of the scan's legend differs). The release's very last change came after these runs and alters only two labels in `riffsheet.json`, nothing `build` prints and nothing in `riffsheet.md`, the breakdown scored: a spoken line's times are labeled as the speech recognizer's where its start or end is, and its words as the agent's where it fixed their spelling. Rebuilt with the release from their own scans, readings and accounts, all twenty scored runs of Opus and Sonnet with 0.4.0 give their own `riffsheet.md` byte for byte. One exception: for Sonnet on h3 the run before both changes was scored (on h3 neither alters a measured value). The arm with no readings file ran the build before both. After these runs, fixes found when the tests first ran on GitHub's Linux and macOS machines came into the release (`CHANGELOG.md`, 0.4.0, After the scored runs): they leave the ten videos' scans as they were, and every scored run still rebuilds to its own `riffsheet.md` byte for byte, but run again on the same scans, 15 of the 134 `element` runs and 4 of the 50 `track` runs the agents made give other values: each checked on frames, a correction or an edge now marked unresolved. The runs were not scored again.
- **Scoring.** Each video's breakdowns were given letters, in a different order for each video, and scored blind by three scorers: one for cuts, on-screen text and graphics, one for speech and sound, one for what is seen and the camera. Every breakdown of a video was scored against the same answer key, built from frame-by-frame and sample measurement: frame differences and full-resolution crops for cuts, captions and graphics, phase correlation on the background for the camera, 10 ms level envelopes and speech recognition on cut-out stretches for speech and sound. Each key fact got one verdict for each breakdown: correct (stated, within the key's tolerance), close (stated partly or less precisely), wrong (contradicted), vague (stated without what settles it) or missed (not stated). A statement that matched no fact was checked against the video: a true one became a new fact of the key, for every breakdown, and a false one counted as wrong in its category. The tolerances are set per key: for example a cut within one frame is correct and within 0.1 s close, a spoken line's start or end within 0.2 s correct and within 0.5 s close, a camera move within 0.3 s correct and within 0.6 s close.
- **Measures.** Correct statements by category and in all, and the share of wrong statements among those made: wrong / (correct + close + wrong + vague).
- **Minutes.** As each run reported them: most Opus runs timed themselves with the shell clock, most Sonnet runs estimated.

### What the tables show

- With 0.4.0, Opus stated 856 of the 1,055 facts correctly, against 791 alone and 686 with 0.3.2, with a wrong share of 1.7%, against 2.8% alone and 2.2% with 0.3.2. On the six videos held out of development: 524 correct, against 482 alone and 464 with 0.3.2.
- On the ten videos it stated at least as many facts correctly as Opus alone in every category, and on the four used in development too. In cuts and in speech the two are equal on the ten (64 and 67). On the six held out it stated one sound fact fewer (79 against 80). All three are narrow: the tie in speech and the held-out sound count rest on statements that varied between runs, and the tie in cuts follows a correction made to h4's key while these runs were scored (all under Limits).
- Speech is equal because of the change to speech times under a steady sound. Runs of the build before it, on 2026-12-02, stated 63 speech facts correctly against Opus alone's 67: on h4, where music stays up under the voice, the tool kept the speech recognizer's time for every word and marked it `~`, and the agent kept those times, so four of the six lines started or ended 0.2 to 0.4 s off, where Opus alone measured them itself. The change measures a word's edges under such a sound where the voice stands out of it on both sides of the edge (`references/TOOL.md`, section 1). Run again with it, Opus with 0.4.0 states five of h4's six lines correctly, their starts and ends within 0.2 s; the other, the fourth line, ends 0.26 s late, unmarked, where music right after the last word, across a picture cut, was taken as the voice's end. The change's numbers were chosen while scoring the speech edges of all ten videos, the held-out ones among them, so for it none is held out. Of the four speech facts gained, three are h4's; the fourth is on c1, where the earlier run merged two spoken lines into one and the later ones did not, so it is run-to-run variation, and without it speech would stand at 66 against 67. On h2 the agent still keeps a phrase of one line the recognizer misheard.
- The last change, to when the tool cannot tell whether a sound stays up under the voice, cost no speech fact. Scanned with the earlier runs' transcripts, 7 of c1's 20 line edges that were measured become the recognizer's (marked `~`), all within 0.13 s of the key, and Opus with 0.4.0's run of the released build states all of c1's speech facts correctly. Its held-out sound count went from 83 to 79 with the runs of c1 and h2, on the same sound measures as before: on c1 it gave the tool's level over all the quiet stretches together as the floor between phrases, where one of those stretches is the voice, and on h2 it wrote out the words under each shot and put four of them on the wrong side of a cut.
- It stated more facts correctly than Opus alone on eight of the ten videos, as many on h4 (69), and fewer on h1 (72 against 79, most of the difference in what is seen).
- With 0.4.0, Sonnet stated 553 facts correctly against 247 alone, with 51 wrong against 123 (a wrong share of 6.2% against 18.5%): more correct facts and fewer wrong ones on every video. Opus with 0.4.0 stated more facts correctly than Sonnet with 0.4.0 on every video.
- On the four development videos, Opus with the 0.4.0 tool and no readings file did as well as with it (334 correct and 4 wrong, against 332 and 4): this test does not show the readings file and the tables `build` puts in changing what Opus gets right.
- Median minutes per video: Opus alone 8, with 0.3.2 13.25, with 0.4.0 8.75; Sonnet alone 6, with 0.4.0 8.5.

### Tables

#### All ten (c3, c5, c6, h3, c1, c2, c4, h1, h2, h4)

Correct statements, by category:

| arm | cuts | text | graphics | speech | sound | visual | camera | all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| facts in the keys | 70 | 131 | 31 | 70 | 173 | 470 | 110 | 1055 |
| Opus alone | 64 | 128 | 29 | 67 | 125 | 308 | 70 | 791 |
| Opus with 0.3.2 | 60 | 87 | 22 | 24 | 41 | 372 | 80 | 686 |
| Opus with 0.4.0 | 64 | 130 | 31 | 67 | 131 | 345 | 88 | 856 |
| Sonnet alone | 31 | 7 | 6 | 36 | 43 | 99 | 25 | 247 |
| Sonnet with 0.4.0 | 63 | 93 | 21 | 63 | 115 | 143 | 55 | 553 |

Wrong statements, by category (a wrong statement that matches no fact in the key is counted under its category too):

| arm | cuts | text | graphics | speech | sound | visual | camera | all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus alone | 5 | 4 | 2 | 0 | 3 | 6 | 5 | 25 |
| Opus with 0.3.2 | 4 | 3 | 0 | 0 | 7 | 1 | 5 | 20 |
| Opus with 0.4.0 | 3 | 0 | 0 | 0 | 7 | 2 | 4 | 16 |
| Sonnet alone | 15 | 39 | 8 | 1 | 22 | 13 | 25 | 123 |
| Sonnet with 0.4.0 | 5 | 14 | 2 | 2 | 8 | 7 | 13 | 51 |

All verdicts, and the share of wrong statements among those stated (correct, close, wrong and vague):

| arm | correct | close | wrong | vague | missed | wrong share |
|---|---:|---:|---:|---:|---:|---:|
| Opus alone | 791 | 76 | 25 | 17 | 156 | 25 of 909, 2.8% |
| Opus with 0.3.2 | 686 | 123 | 20 | 63 | 164 | 20 of 892, 2.2% |
| Opus with 0.4.0 | 856 | 91 | 16 | 5 | 89 | 16 of 968, 1.7% |
| Sonnet alone | 247 | 179 | 123 | 117 | 394 | 123 of 666, 18.5% |
| Sonnet with 0.4.0 | 553 | 192 | 51 | 33 | 235 | 51 of 829, 6.2% |

#### Four used in development (c3, c5, c6, h3)

Correct statements, by category:

| arm | cuts | text | graphics | speech | sound | visual | camera | all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| facts in the keys | 19 | 44 | 15 | 32 | 64 | 207 | 31 | 412 |
| Opus alone | 18 | 43 | 14 | 31 | 45 | 132 | 26 | 309 |
| Opus with 0.3.2 | 15 | 5 | 9 | 4 | 13 | 155 | 21 | 222 |
| Opus with 0.4.0 | 18 | 44 | 15 | 31 | 52 | 146 | 26 | 332 |
| Sonnet alone | 2 | 1 | 0 | 12 | 14 | 46 | 7 | 82 |
| Sonnet with 0.4.0 | 18 | 20 | 8 | 29 | 41 | 62 | 17 | 195 |
| Opus with the 0.4.0 tool, no readings file | 18 | 41 | 15 | 31 | 52 | 151 | 26 | 334 |

Wrong statements, by category (a wrong statement that matches no fact in the key is counted under its category too):

| arm | cuts | text | graphics | speech | sound | visual | camera | all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus alone | 1 | 0 | 1 | 0 | 2 | 3 | 3 | 10 |
| Opus with 0.3.2 | 0 | 1 | 0 | 0 | 5 | 0 | 3 | 9 |
| Opus with 0.4.0 | 0 | 0 | 0 | 0 | 1 | 1 | 2 | 4 |
| Sonnet alone | 5 | 15 | 7 | 0 | 9 | 5 | 15 | 56 |
| Sonnet with 0.4.0 | 0 | 8 | 2 | 2 | 4 | 4 | 3 | 23 |
| Opus with the 0.4.0 tool, no readings file | 0 | 0 | 0 | 0 | 2 | 1 | 1 | 4 |

All verdicts, and the share of wrong statements among those stated (correct, close, wrong and vague):

| arm | correct | close | wrong | vague | missed | wrong share |
|---|---:|---:|---:|---:|---:|---:|
| Opus alone | 309 | 24 | 10 | 2 | 72 | 10 of 345, 2.9% |
| Opus with 0.3.2 | 222 | 48 | 9 | 54 | 80 | 9 of 333, 2.7% |
| Opus with 0.4.0 | 332 | 29 | 4 | 3 | 45 | 4 of 368, 1.1% |
| Sonnet alone | 82 | 59 | 56 | 40 | 179 | 56 of 237, 23.6% |
| Sonnet with 0.4.0 | 195 | 69 | 23 | 12 | 114 | 23 of 299, 7.7% |
| Opus with the 0.4.0 tool, no readings file | 334 | 27 | 4 | 5 | 43 | 4 of 370, 1.1% |

#### Six held out (c1, c2, c4, h1, h2, h4)

Correct statements, by category:

| arm | cuts | text | graphics | speech | sound | visual | camera | all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| facts in the keys | 51 | 87 | 16 | 38 | 109 | 263 | 79 | 643 |
| Opus alone | 46 | 85 | 15 | 36 | 80 | 176 | 44 | 482 |
| Opus with 0.3.2 | 45 | 82 | 13 | 20 | 28 | 217 | 59 | 464 |
| Opus with 0.4.0 | 46 | 86 | 16 | 36 | 79 | 199 | 62 | 524 |
| Sonnet alone | 29 | 6 | 6 | 24 | 29 | 53 | 18 | 165 |
| Sonnet with 0.4.0 | 45 | 73 | 13 | 34 | 74 | 81 | 38 | 358 |

Wrong statements, by category (a wrong statement that matches no fact in the key is counted under its category too):

| arm | cuts | text | graphics | speech | sound | visual | camera | all |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Opus alone | 4 | 4 | 1 | 0 | 1 | 3 | 2 | 15 |
| Opus with 0.3.2 | 4 | 2 | 0 | 0 | 2 | 1 | 2 | 11 |
| Opus with 0.4.0 | 3 | 0 | 0 | 0 | 6 | 1 | 2 | 12 |
| Sonnet alone | 10 | 24 | 1 | 1 | 13 | 8 | 10 | 67 |
| Sonnet with 0.4.0 | 5 | 6 | 0 | 0 | 4 | 3 | 10 | 28 |

All verdicts, and the share of wrong statements among those stated (correct, close, wrong and vague):

| arm | correct | close | wrong | vague | missed | wrong share |
|---|---:|---:|---:|---:|---:|---:|
| Opus alone | 482 | 52 | 15 | 15 | 84 | 15 of 564, 2.7% |
| Opus with 0.3.2 | 464 | 75 | 11 | 9 | 84 | 11 of 559, 2.0% |
| Opus with 0.4.0 | 524 | 62 | 12 | 2 | 44 | 12 of 600, 2.0% |
| Sonnet alone | 165 | 120 | 67 | 77 | 215 | 67 of 429, 15.6% |
| Sonnet with 0.4.0 | 358 | 123 | 28 | 21 | 121 | 28 of 530, 5.3% |

#### Each video: correct and wrong statements

| video | facts | Opus alone | Opus with 0.3.2 | Opus with 0.4.0 | Sonnet alone | Sonnet with 0.4.0 | Opus with the 0.4.0 tool, no readings file |
|---|---:|---:|---:|---:|---:|---:|---:|
| c3 (development) | 118 | 96 / 3 | 49 / 4 | 97 / 2 | 13 / 28 | 44 / 17 | 94 / 2 |
| c5 (development) | 74 | 60 / 0 | 52 / 2 | 66 / 0 | 24 / 7 | 45 / 0 | 69 / 0 |
| c6 (development) | 91 | 65 / 3 | 49 / 0 | 71 / 1 | 33 / 6 | 43 / 3 | 74 / 1 |
| h3 (development) | 129 | 88 / 4 | 72 / 3 | 98 / 1 | 12 / 15 | 63 / 3 | 97 / 1 |
| c1 (held out) | 120 | 90 / 4 | 104 / 1 | 110 / 1 | 28 / 7 | 83 / 6 | not run |
| c2 (held out) | 114 | 86 / 2 | 88 / 0 | 99 / 1 | 28 / 19 | 70 / 4 | not run |
| c4 (held out) | 115 | 83 / 4 | 82 / 7 | 91 / 5 | 37 / 13 | 56 / 10 | not run |
| h1 (held out) | 105 | 79 / 1 | 66 / 2 | 72 / 3 | 16 / 15 | 43 / 2 | not run |
| h2 (held out) | 106 | 75 / 1 | 70 / 1 | 83 / 0 | 24 / 5 | 56 / 0 | not run |
| h4 (held out) | 83 | 69 / 3 | 54 / 0 | 69 / 2 | 32 / 8 | 50 / 6 | not run |

#### Minutes per run

| video | Opus alone | Opus with 0.3.2 | Opus with 0.4.0 | Sonnet alone | Sonnet with 0.4.0 | Opus with the 0.4.0 tool, no readings file |
|---|---:|---:|---:|---:|---:|---:|
| c3 | 11 | 14 | 13.4 | 6 | 3 | 15 |
| c5 | 8 | 12.5 | 7 | 6 | 12 | 7 |
| c6 | 5 | 9 | 7.5 | 4 | 8 | 10 |
| h3 | 9 | 15 | 8 | 5 | 3 | 10 |
| c1 | 8 | 14 | 11 | 6 | 9 | not run |
| c2 | 10 | 11 | 10 | 6 | 12 | not run |
| c4 | 8.5 | 14.5 | 9.5 | 8 | 12 | not run |
| h1 | 7 | 11 | 8 | 6 | 6 | not run |
| h2 | 8 | 11.5 | 7.5 | 6 | 8 | not run |
| h4 | 7 | 14 | 10.5 | 6 | 12 | not run |
| median (range) | 8 (5-11) | 13.25 (9-15) | 8.75 (7-13.4) | 6 (4-8) | 8.5 (3-12) | 10 (7-15) |

### Limits of this test

- One scored run of each agent on each video. Results vary from run to run: during 0.4's development, two runs of one agent on four videos differed by 4 correct statements (247 and 243, in the section above). On c1, whose measurements the change to speech times under a steady sound left as they were, Sonnet with 0.4.0 run before and after it differed by 19, but 15 of them are in what is seen and the camera, which were scored over from the start in between (next point); on c2, where the key and the unchanged breakdowns' counts stayed as they were, its two runs differed by 9. On h2, whose word times and sound measures the last change left as they were, the runs before and after it differed by 4 (Opus) and 7 (Sonnet). The tie in speech between Opus with 0.4.0 and Opus alone, and the one sound fact it falls short on the six held out (its three scored runs there stated 80, 83 and 79, against Opus alone's 80), rest on statements that varied between runs.
- Scoring again moves some counts. The reruns were scored together with every other breakdown of their videos. Some keys changed on the way: facts corrected on frames, facts added from statements found true, one dropped that no breakdown states any more, and some reworded; and c1's what is seen and camera were scored over from the start, under a stated rule for camera statements. Of the 245 category counts of correct statements of the 35 breakdowns that had not changed by the second scoring, 12 moved, seven of them by one, and no unchanged breakdown's count on a video moved by more than 4; c1 and h2, scored a third time with the runs of the released build, moved in 3 of the 42 such counts of their six unchanged breakdowns. The largest moves were on c1, where Opus alone's visual count went from 16 to 8 and then to 12 (85, 86 and 90 correct on c1 in all), and its camera count from 1 to 10. One corrected fact, where the map fades in on h4 (the earlier key had it settled by 3.567 s; on frames it grows into focus until 3.833 s), took a correct cut from Opus alone, which had 65 cuts correct against the earlier key: the tie in cuts follows that correction.
- The scorers, and the makers of the keys, are Claude models: the same family as the agents scored, so they can share their blind spots, and an error that both the key and the scorer miss is not counted.
- The keys are built from frame and sample measurement. Where a measurement does not settle a point, the key leaves it out. Scorers changed some key facts after checking contested points on frames, and scored every breakdown of the video against the changed key.
- Facts are not weighted: a cut time, a caption word, a color and a camera move count one each. What is seen has 470 of the 1,055 facts.
- Ten videos is a small sample, and four of them were used in development. Formats not among them may do better or worse.
- Time is each run's own report. Token use was not measured.

## What these tests do not show

- The checking agents are the same kind of model as the agent that wrote the riffsheets. They can share its blind spots, and an error both miss is not counted.
- Anything that needs hearing was not scored in test 1: tone of voice, what kind of music plays, sound effects by name. The agents in these tests could not hear, so their riffsheets marked these as not judged. In 0.4 the agent infers what the sound is from the measurements and says so; the 0.4.0 test scored what each breakdown says of the sound (music or not, the beat, the drop, effects, levels, the sound at each cut) against keys measured on the samples, in one category with the rest of the sound, not apart.
- Results vary from run to run, by a few statements per video.
- Ten videos is a small sample. Formats not in it may do better or worse.
- Test 2 is one video and one run, and its scorers are the same kind of model as the agent being scored. Facts are not weighted: a color and a cut time count the same.
