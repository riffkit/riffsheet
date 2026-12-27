# Contributing

Bug reports and fixes are welcome. Please open an issue first for a larger change, so we can agree on it before you write it.

## Running the tests

You need Python 3.9 or newer and ffmpeg 7 or newer built with libx264, freetype (the `drawtext` filter) and the lavfi test sources (on macOS, Homebrew's `ffmpeg-full`, put first on your `PATH` as the README says; its `ffmpeg` has no freetype); the tests draw their own clips, so there are no video files in the repository. From the repository root:

```
RIFFSHEET_REQUIRE_FFMPEG=1 python3 -B -m unittest
```

`RIFFSHEET_REQUIRE_FFMPEG=1` turns a missing ffmpeg or filter, or a missing speech synthesizer (`say` on macOS, `espeak-ng` on Linux, for the tests that draw a spoken voice), into a failure; without it every test that needs one is skipped and the run still says OK. The suite takes about 9 to 11 minutes. Lint and formatting use ruff (`ruff check skills/riffsheet/scripts tests docs/media/make` and `ruff format --check skills/riffsheet/scripts tests docs/media/make`; settings in `pyproject.toml`).

## How the work is divided

An analysis is split between the tool and the agent that runs it, and every change keeps to that split:

- **The tool measures**: times, pixels and sound. When something changes, where it is, how it moves, how loud the sound is and how it holds. A measurement comes with its evidence (the picture it was read from, the numbers and the rule that produced them), or is marked not measured, with the reason. A value the evidence does not settle is left out, never guessed.
- **The agent recognizes and judges**: what is seen, who speaks, what the words say, what a sound is, why the video holds a viewer. It may use its own means besides the tool's views, and it points the tool at what to measure.
- **The tool checks the agent's numbers against measurements, never its wording.** The agent writes its account in its own words and gives the numbers the tables need in a readings file; a time it reads on frames is set against the tool's own edge for the same item and said to agree, to differ by so many frames, or not to be measured, and the agent's value stands. No rule reads the agent's English through a list of words.
- **Three states.** A check succeeded, failed or did not run, with why; a count never puts a check that did not run among the ones that succeeded.
- **Known answers first.** A new measurement is tested on clips the tests draw with known values (a known move, size, fade or time), and what it still misses is written under Limits in `skills/riffsheet/references/TOOL.md`.

## Two rules

- **Standard library only.** The tool must run with nothing installed but Python and ffmpeg. A test checks every import. Only the optional `transcribe` command imports a package (faster-whisper), and only inside that command.
- **A refactor changes no output byte.** A change meant to keep behavior must leave every file the tool writes, every printed line and every exit status exactly as they were. A change that does alter output says exactly what changes in its commit message.

## The golden comparison

`tests/golden.py` runs a fixed sequence of commands on the test clips and records a hash of every output file and the exit status, stdout and stderr of every command. Record before your change and compare after it, from the same absolute folder with the same Python and the same ffmpeg (paths, the interpreter and the JPEG encoder all reach the outputs):

```
python3 -B tests/golden.py /tmp/rs-golden --write /tmp/before.json
# make the change
python3 -B tests/golden.py /tmp/rs-golden --compare /tmp/before.json
```

It prints `identical`, or each difference.

## Where things live

Everything an install puts in an agent's skills folder is in `skills/riffsheet/`: `SKILL.md`, `scripts/`, `references/` and `schema/`, with the Claude Code plugin's manifest and icon in its `.claude-plugin/`. The Codex plugin is the whole repository (`.codex-plugin/plugin.json`, listed in `.agents/plugins/marketplace.json`), since Codex loads a plugin's skills only from a folder inside it such as `skills/`. The release version is `VERSION` in `riffsheet_lib/__init__.py`, and a test holds every manifest to it. The procedure an agent follows is `skills/riffsheet/references/METHOD.md`, and the command reference `skills/riffsheet/references/TOOL.md`; a change in what the tool measures or prints usually needs a change there too. The code is the package `skills/riffsheet/scripts/riffsheet_lib/` behind the entry script `skills/riffsheet/scripts/riffsheet.py`; tuned thresholds are named constants with a comment saying why each has its value. The pictures in the README that show riffsheet's results are drawn by the scripts in `docs/media/make/`; a change in what the examples say needs them drawn again (its README says how).
