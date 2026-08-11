# ax206-panel

Open-source AIDA64 SensorPanel replacement for AX206-based USB LCDs
("AIDA64 USB display" type, hacked digital-photo-frame chipset) on
Windows.

Features:

- Hardware sensors via LibreHardwareMonitor (CPU/GPU temperature, load,
  power) and psutil (RAM, disk, network)
- YAML themes with text, bar, gauge, sparkline and image widgets,
  hot-reloaded when you save the file
- **Photo-frame mode**: a full-screen photo slideshow with a clock and an
  optional upcoming-events agenda from Google Calendar
- System tray app with Pause/Resume, theme reload and quit
- Survives unplugging the panel — reconnects automatically
- Day/night backlight brightness schedule
- Start-at-logon via Task Scheduler

## Protocol

The USB protocol is ported from `drv_dpf.c` (lcd4linux, dpf-ax project);
the reference source is checked in at [reference/drv_dpf.c](reference/drv_dpf.c)
and [src/ax206panel/device.py](src/ax206panel/device.py) maps every command
byte back to it. The device speaks USB Mass Storage Bulk-Only Transport
framing around 16-byte vendor CDBs (opcode `0xcd`) on bulk endpoints
`0x01`/`0x81`; VID:PID `1908:0102`.

## Installation

### 1. Install the app

```powershell
git clone https://github.com/mechcow/win-ax206-display.git
cd win-ax206-display
py -3.11 -m venv .venv
.venv\Scripts\pip install -e .
```

### 2. Bind the display to libusb-win32 (Zadig)

The display must be bound to the **libusb-win32** driver — the same setup
AIDA64's USB LCD support uses, so AIDA64 keeps working as a fallback. If
the panel shows as "USB-Display" with a driver error in Device Manager,
or `--list-devices` finds nothing:

1. Download Zadig from <https://zadig.akeo.ie> and run it.
2. Options → **List All Devices**.
3. Select **USB-Display** (USB ID `1908 0102`) in the dropdown.
4. Choose **libusb-win32** as the target driver (use the up/down arrows —
   do **not** pick WinUSB, that breaks AIDA64 compatibility).
5. Click **Install Driver** / **Replace Driver**.

Afterwards the panel appears under "libusb-win32 devices" in Device
Manager. The matching `libusb0.dll` is normally installed to System32 by
Zadig; this app also finds it in vcpkg/scoop/chocolatey trees (e.g. after
`vcpkg install libusb-win32`).

### 3. Sensor libraries

Download LibreHardwareMonitorLib + dependencies (MPL-2.0) from NuGet
into `lib/`:

```powershell
.venv\Scripts\python tools\fetch_lhm.py
```

CPU temperatures/clocks/package power additionally need the **PawnIO**
driver (LibreHardwareMonitor 0.9.5+ uses it for MSR access instead of
the blocklisted WinRing0; HWiNFO uses it too). One-time install from
<https://pawnio.eu>.

### 4. Check it works

```powershell
.venv\Scripts\ax206-panel --list-devices    # the AX206 should be listed
.venv\Scripts\ax206-panel --info            # opens it, prints resolution
.venv\Scripts\ax206-panel --test-pattern    # colour bars on the panel
```

From an **elevated** (Run as Administrator) terminal — most CPU/GPU
temperature sensors are unavailable otherwise:

```powershell
.venv\Scripts\ax206-panel --sensors         # live values once per second
.venv\Scripts\ax206-panel --list-sensors    # everything LHM exposes
```

## Running the panel

From an elevated terminal (for full sensor data):

```powershell
# Tray mode (default): icon offers Pause/Resume, Theme picker,
# Reload theme, Quit
.venv\Scripts\ax206-panel

# Start with a specific theme
.venv\Scripts\ax206-panel --theme themes\graphs.yaml

# Console mode, Ctrl+C to stop
.venv\Scripts\ax206-panel --no-tray

# Options: --theme PATH --fps 3 --brightness 7
```

### Switching themes

The tray icon has a **Theme** submenu listing every `*.yaml` in the
theme's folder (the shipped `themes/` directory) as a radio list — pick
one and the panel switches immediately. The choice is **persisted** to
`%APPDATA%\ax206-panel\config.json`, so it survives restarts and is
picked up by the logon task (see below).

Theme precedence at launch: an explicit `--theme` wins, otherwise the
last theme picked from the tray, otherwise `themes/default.yaml`. You can
also still switch by editing the active theme file in place — it's
hot-reloaded on save.

Unplugging the panel is fine — the app retries every few seconds and
resumes when it's back. Quitting blanks the screen.

Start automatically at logon (elevated, via Task Scheduler — a Startup
shortcut can't elevate):

```powershell
.venv\Scripts\ax206-panel --install-startup    # from an elevated terminal
.venv\Scripts\ax206-panel --uninstall-startup
```

Installed without `--theme`, the logon task uses whatever theme you last
picked from the tray (default until you change it). Pass `--theme PATH`
to `--install-startup` to pin a specific one instead.

## Themes

Themes are YAML files mapping widgets (text / bar / gauge / sparkline /
image) to sensor keys — see the comment header in
[src/ax206panel/render/theme.py](src/ax206panel/render/theme.py) for the
format. Six themes ship in [themes/](themes):

- [default.yaml](themes/default.yaml) — CPU/GPU temperature gauges, RAM
  bar, network sparklines, clock.
- [network.yaml](themes/network.yaml) — network-focused: your LAN IP in
  large type, full-width download/upload history graphs, transfer totals
  since boot, uptime, and a slim CPU/RAM footer.
- [graphs.yaml](themes/graphs.yaml) — stats-heavy: a 2×4 grid of history
  graphs (CPU load/temp, GPU load/temp, RAM, disk write, net down/up),
  each with its live value. At 1 Hz each graph holds ~6 minutes.
- [showcase.yaml](themes/showcase.yaml) — stylistic: full-screen
  background picture, big clock, slim stat line. Replace
  `themes/images/background.png` / `logo.png` with your own images (the
  `size:` key rescales anything to fit; PNG transparency and an
  `opacity:` key are honoured).
- [photoframe.yaml](themes/photoframe.yaml) — photo-frame mode: a
  full-screen `slideshow` of your pictures with a big clock and an
  `agenda` of upcoming Google Calendar events. See **Photo frame mode**
  below.
- [nvidia.yaml](themes/nvidia.yaml) — a replica of the AIDA64 "Nvidia"
  panel: green-on-black tiles for CPU, GPU, network and display, with a
  live frame-rate readout. See **Frame rate (RTSS)** below.

Use `--list-sensors` to discover what your machine exposes. Besides the
LHM keys (`cpu.temp`, `cpu.clock_mhz`, `cpu.voltage`, `gpu.temp`,
`gpu.temp_hotspot`, `gpu.clock_mhz`, `gpu.mem_clock_mhz`,
`gpu.mem_used_mb`, `gpu.voltage`, `*.load`, `*.power_w`, `fan.cpu`,
`fan.gpu`, `fan.N`, `board.v12`), the psutil source provides: `ram.*`,
`swap.percent/used_gb`, `net.down_mbps/up_mbps`, `net.down_kbps/up_kbps`,
`net.recv_gb/sent_gb` (since boot), `net.ip` (local IP, text),
`disk.used_percent/read_mbps/write_mbps`, `cpu.load/freq_ghz`,
`cpu.coreN.load` per core, `proc.count`, and `uptime.hours`. A Windows
desktop source adds `display.width/height/hz`, `display.mode` (text, e.g.
`3440 x 1440`), `audio.volume`, `audio.muted` and `ram.clock_mhz`, and
the RTSS source adds `fps.value` and `fps.app`.

Sensors your machine can't report are simply absent, and widgets bound to
them render `--` rather than failing. Use `--render-only` to preview a
theme to a PNG without touching the device:

```powershell
.venv\Scripts\ax206-panel --render-only --theme themes\default.yaml --out preview.png
```

While the app is running, the theme file is watched and hot-reloaded when
you save it (a broken edit is rejected with a log message and the old
theme stays up). Identical frames are never re-sent over USB. Two
optional theme keys:

```yaml
brightness_schedule:    # dim the backlight at night (levels 0-7)
  day: 7
  night: 1
  day_start: "07:00"
  night_start: "22:00"

experimental_partial_blit: true   # transfer only the changed rect.
  # Faster, but some AX206 firmware crashes on partial rects - if your
  # panel freezes or corrupts, remove this (full-frame is the default).
```

## Frame rate (RTSS)

`fps.value` comes from **RivaTuner Statistics Server**, the frame-rate
component bundled with MSI Afterburner. RTSS publishes per-application
statistics in a shared-memory block that any process can read, so nothing
needs configuring here: install/run RTSS (or Afterburner, which starts it)
and `fps.value` appears while a 3D application is rendering.

- The panel reads the block directly — no hooking, no elevation, and it
  covers every API RTSS supports (D3D9/11/12, OpenGL, Vulkan).
- When RTSS isn't running, or nothing is rendering, `fps.value` and
  `fps.app` are absent and the theme shows `--`. Starting RTSS or a game
  later needs no restart.
- `fps.app` is the executable name of the application being measured,
  useful for a `text` widget next to the number.

## The nvidia theme

[nvidia.yaml](themes/nvidia.yaml) reproduces the AIDA64 "Nvidia" sensor
panel. Its grid, icons, arrows and bar rulers are a single baked image,
[themes/images/nvidia_bg.png](themes/images), drawn by a committed
generator. The theme's widget coordinates line up with that image's cells,
so if you change one, regenerate the other:

```powershell
.venv\Scripts\python tools\gen_nvidia_theme_assets.py
```

It uses Bahnschrift (ships with Windows 10/11) to match the original's
condensed digits, falling back to a warning and the default font if it's
missing. Several readings need extra privileges or specific hardware —
CPU temperature, clock, voltage and fan speed need an elevated run plus
the PawnIO driver, and `gpu.voltage` / `board.v12` are absent on many
cards and boards. Anything unavailable shows `--`.

## Photo frame mode

Turn the panel into a digital photo frame: a full-screen slideshow with a
clock and (optionally) your upcoming calendar events. Pick the
[photoframe.yaml](themes/photoframe.yaml) theme from the tray, or:

```powershell
.venv\Scripts\ax206-panel --theme themes\photoframe.yaml
```

### Photos

The `slideshow` widget cycles the images in a folder. By default that's the
shipped `themes/photos/` folder (with one sample image); replace its contents,
or edit `themes/photoframe.yaml` and point `folder:` at your own directory:

```yaml
  - type: slideshow
    pos: [0, 0]
    folder: "~/Pictures/Frame"   # any folder of JPG/PNG/WEBP/BMP/GIF
    interval: 12                 # seconds per photo
    fit: cover                   # 'cover' crops to fill; 'contain' letterboxes
    order: random                # or 'sequential'
```

New photos dropped in the folder are picked up automatically (rescanned
every ~30s) — no restart needed.

**Google Photos:** Google's API no longer allows automated access to your
whole library, so the reliable way to show Google Photos is to let Google
sync them to a local folder and aim `folder:` at it — e.g. enable **Google
Drive for desktop** with Google Photos backup, or download an album, then
point the slideshow at that directory.

### Google Calendar agenda

The `agenda` widget shows your next few events. It reads them from Google
Calendar over a read-only OAuth connection:

1. Install the optional libraries:

   ```powershell
   .venv\Scripts\pip install -e .[google]
   ```

2. In the [Google Cloud console](https://console.cloud.google.com/), create
   a project, enable the **Google Calendar API**, and create an OAuth client
   of type **Desktop app**. Download its JSON and save it as
   `%APPDATA%\ax206-panel\client_secret.json`.

3. Authorise once (opens a browser; the token is cached for unattended use):

   ```powershell
   .venv\Scripts\ax206-panel --google-login
   ```

4. Enable the agenda for a calendar (persisted to `config.json`, so the
   logon task picks it up too):

   ```powershell
   .venv\Scripts\ax206-panel --calendar-id primary   # or --no-calendar to turn off
   ```

Then run the panel. Until it's set up, the agenda simply shows "No upcoming
events". Events are fetched on a background thread (default every 5 minutes),
so the display never stalls on the network.

## Troubleshooting

- **"device busy" / could not claim interface 0** — AIDA64 or another
  instance of this app (check the tray and Task Scheduler) holds the
  panel. Only one program can use it at a time.
- **`--list-devices` shows 0 devices** — the panel isn't bound to
  libusb-win32 (see Zadig steps above), or it's unplugged. Run
  `python tools\dump_descriptors.py` for a deeper look.
- **`cpu.temp` shows `--`** — install PawnIO and run from an elevated
  terminal. `--lhm-report` and `--list-sensors` show what LHM can see.

## Development

```powershell
.venv\Scripts\pip install -e .[dev]     # add ,google for the calendar source
.venv\Scripts\python -m pytest          # unit tests, no hardware needed
```

## License

GPL-2.0-or-later — the USB protocol code is ported from lcd4linux's
GPL-licensed `drv_dpf.c`. See [LICENSE](LICENSE).
