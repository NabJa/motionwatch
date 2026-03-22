# MotionWatch

A privacy-first desktop tool that measures how much you move at your desk — helping you notice long periods of stillness before they become a health habit.

No AI. No cloud. No stored images. Just numbers.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                         MOTIONWATCH                         │
│                                                             │
│   ┌─────────────────────┐        ┌───────────────────────┐  │
│   │  Recorder (process) │        │  Dashboard (Streamlit)│  │
│   │                     │        │                       │  │
│   │  webcam             │        │  reads SQLite         │  │
│   │    │ frame          │        │    │ scores           │  │
│   │    ▼                │        │    ▼                  │  │
│   │  resize → grayscale │        │  plotly line chart    │  │
│   │    │                │        │    │                  │  │
│   │  EMA update         │        │  auto-refreshes       │  │
│   │    │                │        │  every 5 seconds      │  │
│   │  mean abs diff      │        │                       │  │
│   │    │ score (float)  │        └───────────────────────┘  │
│   │    ▼                │                   ▲               │
│   │  INSERT → SQLite ───┼───────────────────┘               │
│   └─────────────────────┘                                   │
│                                                             │
│              data/movement.db  (scores only)                │
└─────────────────────────────────────────────────────────────┘
```

The two processes communicate **only** through the SQLite database. The recorder never speaks to the dashboard directly.

---

## Installation

**Requirements:** [uv](https://docs.astral.sh/uv/), Python 3.13+, a webcam.

```bash
git clone https://github.com/yourname/motionwatch.git
cd motionwatch
uv sync
```

`uv sync` creates the virtual environment and installs all dependencies automatically.

---

## Running the recorder

```bash
uv run recorder
```

The recorder auto-detects your webcam, then samples movement at ~1 Hz and writes scores to the database. Press **Ctrl+C** to stop. A status line is printed every 10 samples.

If you have multiple cameras or need to specify one explicitly:

```bash
uv run recorder --camera 1
```

**WSL2 only:** WSL2 runs inside a VM with no direct USB access, so the camera is invisible by default. Fix this once per session using [usbipd-win](https://github.com/dorssel/usbipd-win):

1. In an **Administrator** cmd/PowerShell on Windows, bind and attach the camera (one-time bind, then attach each session):
   ```cmd
   usbipd bind --busid 1-11
   usbipd attach --wsl --busid 1-11
   ```
   Replace `1-11` with your camera's busid from `usbipd list` (look for "Integrated Camera" or similar). If Windows is holding the camera open, add `--force` to the attach command.

2. Back in WSL, confirm the device appeared:
   ```bash
   ls /dev/video*
   ```
   Then run the recorder normally.

---

## Running the dashboard

In a separate terminal:

```bash
uv run dashboard
```

Open the URL shown (default: `http://localhost:8501`). The dashboard auto-refreshes every 5 seconds and displays the last 2 hours of movement data.

---

## Privacy statement

MotionWatch is designed to be **completely private by construction**:

- **No frames are ever stored.** Each frame is processed in memory and immediately discarded.
- **No video or images are written to disk** at any point.
- **No data leaves your machine.** No network calls, no cloud services, no external dependencies beyond the local SQLite file.
- **The only persisted data is a floating-point score** paired with a UTC timestamp.
- The Streamlit dashboard runs entirely locally and makes no outbound connections.

You can verify all of this by reading the short source files in `recorder/` and `dashboard/`.

---

## Project structure

```
motionwatch/
├── recorder/
│   ├── __init__.py
│   ├── movement.py     # frame processing & EMA scoring
│   ├── database.py     # SQLite read/write helpers
│   └── recorder.py     # entry point: uv run recorder
│
├── dashboard/
│   ├── __init__.py
│   ├── app.py          # Streamlit visualization
│   └── main.py         # entry point: uv run dashboard
│
├── data/
│   └── movement.db     # created automatically on first run
│
├── pyproject.toml
├── requirements.txt
└── README.md
```
