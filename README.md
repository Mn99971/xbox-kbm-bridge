# Xbox KBM Bridge — Standalone Desktop App

A standalone Windows desktop app that turns any **keyboard + mouse** into a real virtual **Xbox 360 controller** for **Xbox Remote Play** (Xbox app), so anyone can play games without native KBM support (like **GTA 6 / GTA V**) — no physical controller and no Python required for the end user.

---

## Key Features

- **Full Dark-Mode Desktop App** with 4 clean tabs:
  - **Play** — One-click **Start / Pause**, ViGEmBus driver detector + **Install ViGEmBus** button, profile switcher, live **Xbox 360 controller visualizer**, **Open Xbox App** & **Test Controller (`joy.cpl`)** shortcuts.
  - **Remap Keys** — Click **Rebind** next to any Xbox control, press any key or mouse button (including side buttons `X1`/`X2`), filter controls, **Clear**, **Reset Default**, toggle **Smooth A/D steering**, and **Save**.
  - **Mouse & Feel** — Quick presets (*Precision Aim*, *Balanced GTA*, *Snappy / Fast*), live sliders for Sensitivity, Smoothing, Response Curve, Anti-Deadzone, Snap-Back Decay, Driving Steering Ramp/Return, **Invert Y**, and a **live Mouse Test Pad**.
  - **Settings** — Rebindable global hotkeys (`F8`, `F10`, profile hotkeys), **sound cues** (gentle beep on toggle/switch), **always-on-top**, and **Import / Export `.json`** configs to share with friends.
- **Mini Overlay HUD** — Click **Mini HUD** in the header to shrink the app into a tiny corner overlay while playing.
- **Safe defaults** — Always starts **PAUSED** so it never locks your mouse on launch.

---

## Getting the Standalone `.exe`

### Option A: Automated GitHub Actions Build (Recommended)
Push this folder to a GitHub repository. The included workflow [`.github/workflows/build-windows.yml`](.github/workflows/build-windows.yml) automatically:
1. Runs all unit tests on `windows-latest`
2. Builds a single windowed **`XboxKBMBridge.exe`** with PyInstaller (no console window, no Python needed!)
3. Uploads **`XboxKBMBridge-Windows`** under **Actions → Artifacts**

### Option B: Build Locally on Windows
Double-click **`build_exe.bat`**. Your standalone single-file app will be created at:
```text
dist\XboxKBMBridge.exe
```

You can send **just that `.exe`** to anyone on Windows. The only prerequisite on their PC is the free **ViGEmBus** driver — the app checks for it on launch and gives a one-click **Install ViGEmBus** button if it's missing.

---

## Default Controls

| Key | Action |
|---|---|
| `F8` | Toggle **ACTIVE / PAUSED** (locks/unlocks mouse cursor) |
| `F1` | **GTA On-Foot** (`WASD` move, mouse aim, `LMB` shoot, `RMB` aim, `Space` jump, `Shift` sprint, `F` enter/exit car) |
| `F2` | **GTA Driving** (`W` gas, `S` brake/reverse, `A`/`D` smooth steering, `Space` handbrake, `F` exit, `E`/`H` horn) |
| `F10` | Quit cleanly |

All bindings and hotkeys can be remapped directly inside the app UI.
