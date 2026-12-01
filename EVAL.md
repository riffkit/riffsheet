# How accurate riffsheet is

This page says how the accuracy of a riffsheet was tested and what came out, including what the tests cannot tell you.

## When, and on what code

Tests 1 and 2 below were run on 2026-11-27, on development builds of the tool made before release 0.1.0. The code has changed since: it was reorganized, a jump cut inside one framing became a cut, and the tool now says where sound events fall on the cuts and caption appearances. Some of those changes came from these tests. The statement counts were not measured again on 0.1.0; the cut figures were (below, under [Measured on 0.1.0](#measured-on-010)).

Release 0.2.0 left the code that measures cuts, captions, stillness and loudness as it was in 0.1.0. It added the check of what the machine has, the record of each optional stage that ran, failed or did not run, and the hearing check. Nothing on this page was measured again on 0.2.0, and none of these tests covers what an agent says after passing the hearing check.

Release 0.3.0 changed what counts as a shot change. A flash or dip of the whole picture over one framing (a change of two or three frames, each frame inside it lighter, or each darker, than both sides, with the same framing before and after) no longer starts a shot; it is counted apart, as a flash or dip. Each shot change is named a cut, a fade or a dissolve. The release also withdraws a caption style measured from one state alone whose layer reaches an edge of the box, says why a caption style could not be measured and which seconds the search for captions that stay up did not cover, and flags words the speech recognizer itself rates as possibly not speech. The ten videos of test 1 were not available for 0.3.0, so its cut figures (24 of 25 hard cuts; 7 of 9 jump cuts) were not measured again on 0.3.0, and whether 0.3.0 counts any of their changes differently is not known. What was measured: on each of the 27 videos the test suite draws, the abrupt cuts and the jump cuts, each by its frame and whether it is a jump cut, are the same on 0.2.0 and 0.3.0. Where sound events fall in the two examples was measured again on 0.3.0 (below, under [Measured on 0.3.0](#measured-on-030)).

Release 0.3.1 changed how `text` tells when a caption leaves, and 0.3.2 when it marks a state as showing none. Caption times were measured again on 0.3.2, on a larger set than the two videos of test 1 (below, under [Measured on 0.3.2](#measured-on-032)); those two videos were not measured again, and nothing else on this page was.

Release 0.4 replaces what the agent writes and what the tool checks of it: the agent writes its own account and a short readings file, the tool puts its measured tables into the account and checks only the times the agent reads against its own edges (below, under [0.4: what the bench showed](#04-what-the-bench-showed), what led to it). Its process has not been scored yet; tests 1 and 2 below were run on the process of 0.1.0, which this release no longer has.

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

What the agents in those two runs were unsure of, and where the tool misled them, is in each example's README.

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

0.4's process itself has not been scored. Four videos and one run of most arms is a small sample.

## What these tests do not show

- The checking agents are the same kind of model as the agent that wrote the riffsheets. They can share its blind spots, and an error both miss is not counted.
- Anything that needs hearing was not scored in test 1: tone of voice, what kind of music plays, sound effects by name. The agents in these tests could not hear, so their riffsheets marked these as not judged. In 0.4 the agent infers what the sound is from the measurements and says so; how accurate that is has not been scored on its own.
- Results vary from run to run, by a few statements per video.
- Ten videos is a small sample. Formats not in it may do better or worse.
- Test 2 is one video and one run, and its scorers are the same kind of model as the agent being scored. Facts are not weighted: a color and a cut time count the same.
