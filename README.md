# Piano Tutor

Offline Linux desktop piano tutor with 88-key falling notes aligned to a physical keyboard, Bluetooth LE and USB MIDI input, bundled Debussy *Clair de lune* (MusicXML, MIDI, and reference PDF), and optional FluidSynth audio.

## Quick start

```bash
./piano
```

Useful launch flags:
- `./piano --ble` — connect to `GZUT-MIDI` over BLE on launch.
- `./piano --diagnostic` — log timestamped Qt/transport lifecycle events and physical BLE note traffic.
- `./piano --smoke` — verify startup and score loading without keeping the window open.

On normal launch, the tutor restores all saved settings (window size/fullscreen, calibration, speed, mode, difficulty, last opened score/PDF/soundfont, and sound preference) and automatically attempts to reconnect your last-used non-Debug input.

## Practice features

- **Auto-start on note input:** Play any key while paused to start immediately.
- **Modes & difficulties:**
  - **Wait** (pauses at unanswered onsets) or **Continuous** tempo, with adjustable practice speed (`10%–200%`), seeking, and **A–B** passage loops.
  - **Easy / Medium:** Automatically trims pedal-sustained holds whenever an incoming chord would force an impossible stretch (`> 1` octave in one hand, `> 5` fingers per hand, or over your **Max active fingers** `6–10` setting), keeping every note attack intact.
  - **Hard:** Full original written durations with **CC64 sustain pedal** hold support and local retries on hold failure.
- **Hands & accompaniment:**
  - **Hands (`Both` / `Right` / `Left`):** Practice one hand or both; right-hand bars render slightly brighter and left-hand bars slightly darker, with a subtle `L`/`R` indicator at the bottom center of each bar.
  - **Melody** (optional simplified mode, up to 3 comfortable notes per onset) with **Hide / Dim / Show** accompaniment display.
- **Listen (auto-play demo):** Click **Listen** next to Play to hear the currently enabled notes played through FluidSynth at your chosen speed; click **Stop** or play any key to take back control.
- **Auto learning loops & speed ladder:** Enable **Repeat mistakes** to automatically loop the preceding `1–8` measures when mistakes exceed your **Mistake tolerance** (`0–10`, default `2`), with a `+10%` **Speed ladder** on clean passes up to `100%`.
- **Streaks & personal bests:** Rock Band-style streak counter and `1×–4×` score multiplier (at 0/10/20/30 notes), dual strike-line + header HUD, hit/miss strike-line pulses, exponential per-note flame scaling, live accuracy %, and per-song persisted personal bests with **New High Score!** / **New Best Streak!** callouts.
- **Reference sheet music & calibration:** Optional inverted PDF strip with saved page/zoom, full 88-key width/offset calibration, and configurable colours/labels.

## Controls & shortcuts

- **Space:** Play / Pause
- **A–G** (Debug mode): Play pending target note of that letter (`Shift` = sharp, `Alt` = flat)
- **F11:** Toggle fullscreen (`Esc` exits fullscreen / closes settings)
- **Ctrl+O:** Open a `.mid`, `.midi`, `.mxl`, `.xml`, or `.musicxml` score
- **Ctrl+P:** Silence / panic (clears stuck voices and held inputs)

## Verification

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q src tools tests
.venv/bin/pyside6-qmllint --unqualified disable src/piano/qml/Main.qml
```

See `ARCHITECTURE.md` for module boundaries, in-memory/settings schemas, BLE transport details, and the full action record.
