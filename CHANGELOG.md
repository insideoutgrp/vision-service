# Changelog

Two Pi-software version lines are maintained in lockstep:

- **v5.x** — requires firmware Rev 14+; from v5.37 this line lives in the
  **visIOn** repository (previously branch `firmware-rev14` of Witty-Pi-4)
- **v4.x** — firmware-agnostic (Rev 7+); remains on branch `main` of the
  legacy Witty-Pi-4 repository

Where a fix applies to both, the pair is listed together. Firmware revisions
have their own section at the end. Dates are commit dates.

---

## v5.75 — 2026-12-17

Schedule changes made while a camera is awake (with v4.69 on the legacy
line):

- If the new schedule says the camera should be off right now, it sleeps
  10 minutes after the change (time to report the result to the server)
  and wakes at the next scheduled start. Previously it stayed up until the
  end of the NEXT on window: Chip Butty (Lawley 01), switched to Heartbeat
  7 days at 14:30 on 2026-12-17, was set to stay up until 12:30 the next
  day. The connector now runs `runScript.sh 0 revise apply` for schedule
  changes (and restores on the legacy line); boot-time runs are unchanged.

## v5.74 — 2026-12-17

Unscheduled wakes no longer keep the Pi on until the next scheduled start
(with v4.68 on the legacy line):

- A wake that lands inside a scheduled OFF window now returns to sleep and
  wakes at the true start of the next ON period, as the Guaranteed Wake
  already did (v5.29). Power-connected wakes (0x0a, e.g. a solar
  controller's load output reconnecting, or someone reconnecting power on
  site) stay up **30 minutes**, long enough to get comms and pick up a
  schedule change queued on the dashboard. Reboots (0x0b) and boot-watchdog
  restarts (0x0d) inside an OFF window stay up 5 minutes.
- Previously the "schedule interrupted" path kept the Pi on until 1 minute
  before the next ON start: up to ~19 h on daily schedules and ~47 h over a
  weekday schedule's weekend. Lobster Roll (Hams Lane) woke on power at
  11:19 Saturday 2026-12-12 on a weekday 10-3 schedule and stayed up ~52 h,
  flattening the battery.
- Wakes inside an ON window, alarm wakes and button wakes (legacy firmware;
  the Rev 15 button drives the camera relay instead) are unchanged.

## v5.73 — 2026-12-14

Heartbeat schedules for maximum charge (with v4.66 on the legacy line):

- `Heartbeat_5_Days.wpi`: on 12:00-12:30 Monday to Friday, off all weekend.
- `Heartbeat_7_Days.wpi`: on 12:00-12:30 every day.
- For solar sites that need to recharge: the Pi still wakes daily to
  check in, take a few frames and pick up commands and updates, and is
  off the other 23.5 hours. Devices fetch schedules from the server, so
  these work on every version once the API catalogue has them; the copies
  here keep the local catalogue in step.

## v5.72 — 2026-12-01

Camera auto power off (with v4.64 on the legacy line):

- The daily settings snapshot records the body's Auto Power Off as
  `autopoweroff='…'` in seconds (`0` = disabled), from
  `/main/settings/autopoweroff`; `camera.sh status` shows it too. Change
  detection includes it.
- Read-only by design: the 1300D/2000D refuse PTP writes to it (0xd114,
  "Device Busy") even to disable it, so the server flags cameras with it
  on and it's fixed in the camera menu (Setup > Auto power off > Disable).
  A setting of 30 s powers the body down between captures.

## v5.71 — 2026-11-29

Camera body serial number (with v4.63 on the legacy line):

- The daily settings snapshot (`camera.sh logsettings`) records the body's
  serial as `serial='…'`, read from Canon's `/main/status/eosserialnumber`
  (the number printed on the camera, e.g. 213073112211), falling back to the
  PTP device-info `/main/status/serialnumber` (32-char hex) on bodies
  without it. `camera.sh status` shows it too.
- Change detection includes the serial, so a body swap is logged as
  `CHANGED … serial:'old'->'new'` exactly, rather than inferred from a
  falling shutter count. A key the previous snapshot didn't have isn't
  reported as a change (no false "serial changed" on the first run).
- Telemetry carries it automatically as `camera.serial`; the server keeps a
  per-device change history from it.

## v5.70 — 2026-11-29

Lens heater control (connector 2.10; v5 line only):

- **Heater relay**: the connector drives the Automation HAT's relay 2
  (**BCM 19**, active high; relay 1, BCM 13, stays the camera). Override
  with `heater_pin` in `/etc/iovision/config.yaml`.
- **Server-decided**: every `GET /v1/commands` reply carries
  `heater: {on, hold_s, reason}`, worked out from the device's dashboard
  setting (off / every morning / below a UK-average temperature) or a
  one-shot "on for 30 mins" boost. Every device defaults to off.
- **Lease, fail-safe off**: "on" lasts at most `hold_s` (≤15 min) without a
  fresh answer; the agent checks every 30 s between cycles and switches
  the relay off when the lease runs out, so a lost link or a dead server
  can't leave a heater running. On agent start the heater is off until
  the first poll. State in `/var/lib/iovision/heater.json`.
- **Telemetry**: `heater_on` (0/1) and `heater_reason` in each report.

## v5.69 — 2026-11-29

Victron load output and daily history for power tracking (connector 2.9;
v5 line only):

- **Load current**: `victron.py` also reads the controller's load-output
  current (`vic_load_a`, vreg 0xEDAD) and load on/off state (`vic_load_on`,
  0xEDA8). Cameras are wired to the LOAD terminals, so this is the whole
  unit's draw (Pi, camera, router), unlike the Witty Pi output current,
  which only sees the Pi.
- **Daily history**: the controller's own day records for the current and
  previous solar day (vregs 0x1050 / 0x1051) are sent as raw hex
  (`vic_hist0` / `vic_hist1`). The server decodes them, so a layout fix
  doesn't need a fleet release. They include the day's load energy
  ("consumed") and yield, complete even when the camera slept through the
  evening.
- Still read-only: two more GET requests per pass, adding about a second
  or two. Models without a load output refuse 0xEDAD/0xEDA8 and simply
  don't report them.

## v5.68 — 2026-11-19

New schedule **`Railway_Days_Sat_Nights.wpi`**: on Mon–Fri 07:00–17:00,
plus Saturday 21:00 → Sunday 09:00 for weekend railway possessions. Off
the rest of the time. 168-hour weekly cycle anchored on a Monday, so DST
is handled like the other schedules. No code changes; deploy syncs it into
each device's `schedules/` folder and the dashboard picker lists it.

## v5.67 — 2026-11-17

Victron solar charger readings (connector 2.8; v5 line only for now):

- **New `connector/victron.py`**: each telemetry cycle scans ~8 s for
  Victron Bluetooth adverts, connects to the nearest controller (sticky to
  the one read last time while it's still heard), pairs with Victron's
  default PIN 000000 on first contact, reads battery voltage/current, PV
  voltage/current/power, yield today, charger state and error code over the
  VE.Smart GATT protocol, and disconnects. ~20 s per cycle, no encryption
  keys. Reported as `vic_*` telemetry fields; `vic_heard=0` means no Victron
  controller is in range (evidence the camera isn't solar).
- **Read-only**: only GET requests and the protocol's session keep-alive
  are sent — charger settings are never written by the fleet.
- **Power-save kept**: in the field, Bluetooth is switched on only for the
  pass and off again afterwards.
- Pairing that goes stale (three empty reads in a row on a connected,
  paired unit) is dropped so the next pass re-pairs.
- Deploy installs `python3-dbus` and `python3-gi` where missing.
- Server setting `victron_enabled` switches the reader off fleet-wide
  without a release.
- Replaces the standalone VictronService `victrond` scanner on fleet
  devices; that repo stays as the bench toolkit (pairing, settings writes).

Proven on Barrow Luco (Pi 3B+, onboard mini-UART Bluetooth, bullseye):
self-pairing, reads surviving a Pi reboot and a controller power cut, and
field-mode Bluetooth on/off.

## v5.66 / v4.62 — 2026-09-01

- **cameraSettings.log corruption tolerance** (Jam Sandwich/ACS Stafford):
  a power-cut mid-write can leave NUL bytes in the log; grep then treats it
  as binary and every reader silently gets nothing — camera settings show
  empty forever while camera and snapshots work fine. Readers now use
  `grep -a | tr -d NUL`, and camera.sh rotates a corrupted log aside
  before the daily snapshot so the pipeline heals itself.

## v5.65 / v4.61 — 2026-08-29

Always-on support (connector 2.7):

- **High-uptime software reboot**: past 24.5 h of uptime the agent reboots
  the OS itself, inside the 01:00–04:59 local quiet window — 24 h-critical
  cameras no longer depend on Witty Pi alarms to keep uptime in check. The
  stamp is reported as `sw_reboot_last`; the dashboard labels the matching
  0x0b boot "high uptime reboot". uptime_stuck (48 h) remains the alarm for
  the mechanism failing.
- **No_Schedule_Always_On.wpi**: new catalogue entry with a NOSCHEDULE
  directive — runScript clears both alarm registers and leaves them clear
  (the zero-startup fallback stands down when the shutdown alarm is also
  zero, recognising deliberate always-on).

## v5.64 / v4.60 — 2026-08-29

Wake-path hardening after the Saltley 02 incident (bounce boot at the
scheduled shutdown → revise wrote yesterday's alarms → device slept with
no valid wake until the +1h fallback):

- **runScript revise guard**: the interrupted-revise arithmetic assumes the
  wake happened inside an ON segment; from inside an OFF window it jumped
  back a whole cycle and produced past-dated alarms. Revise results are now
  used only when genuinely in the future — otherwise the normal upcoming
  boundary is written (for Saltley 02 that is exactly the correct wake).
- **Wake-path telemetry markers**: collect.sh reports the last occurrence
  of the bounce (TXD held HIGH), +1h fallback, and 24h guaranteed-wake
  signatures from wittyPi.log; the server raises 48h warnings for each, so
  the safety nets firing are dashboard issues instead of silent log lines.

## v5.63 / v4.59 — 2026-08-28

Connector 2.6 (both lines):

- **Camera-command retry**: a camera busy with (or just released by) a
  tssvc capture can report an empty choices list or refuse the USB claim,
  failing a perfectly valid `camera_set`. Camera commands now retry once
  after 30 s when the failure matches those transient signatures.

## v5.62 / v4.58 — 2026-08-26

Connector 2.5 (both lines):

- **Remote reboot**: new `reboot` command — queue an OS restart from the
  dashboard's ✎ panel; the device confirms the command, then reboots ~20 s
  later so the acknowledgement reaches the server first.
- **Log cache**: alongside the existing wittyPi.log delta, each report now
  ships new lines of `schedule.log` and the `tssvc` journal (16 KB/source
  cap per report; journal tracked by epoch with 1 s overlap, no systemd
  --cursor-file dependency so old OS images work). The server stores them
  per-source for 30 days — browsable/searchable under Logs on the device
  analytics page.

## Pi software

### deploy.sh connector healing — 2026-08-10
(No SOFTWARE_VERSION bump: deploy-script-only change, fetched fresh each run.)
Enrolled device with connector code present but service not running (e.g. a
migration stopped the legacy agent without the new unit starting, or an
interrupted deploy) is now healed in the idempotent pre-version-gate block —
previously a deploy re-run exited "already at vX.Y" before the connector
block and could not repair this state.

### v5.61 / v4.57 — 2026-08-18
**Connector: capture-request state.** tssvc only takes pictures while the
feed's capture request is active; "request not active" in the journal
(newer than the last upload) now reports `cap_request=inactive` — the
dashboard shows "capture idle — not requested" instead of implying frames
are overdue, and the capture faults stand down. Also fixes the misleading
"captured 01:00 / uploaded 13:51" display: many stations upload frames
without writing "Got frm" lines, so the upload time is now the headline
last-image signal and the journal capture timestamp only shows when the
two agree.

### v5.60 / v4.56 — 2026-08-17
**Connector: OS-update backlog tracking.** Weekly `apt-get update`
(backgrounded; the package-list refresh is the only data cost on metered
SIMs) plus a daily local count of upgradable packages, reported as
`apt_updates`. The server warns at 20+ pending so maintenance can be
planned before the backlog grows. Server-side in the same release: the
long-uptime warning now applies to EVERY device at 48h continuous uptime
(previously 72h for solar/battery groups and 14 days otherwise) — all
devices should power-cycle on their Witty Pi schedule.

### v5.59 / v4.55 — 2026-08-17
**Connector 2.4: relay fallback ingress.** When the primary API is
unreachable at the connection level, telemetry/commands/schedule fetches
retry once via the dashboard's relay (`/relay/v1/*` on Netlify — a
different network path into the droplet). Built during the Tele2<->DO
LINX peering outages that blacked the fleet out twice on 2026-08-17;
with 2.4 a repeat costs one cycle, not hours. Speedtest stays
primary-only (it measures the direct path). `fallback_url` overridable
in /etc/iovision/config.yaml.

### v5.58 / v4.54 — 2026-08-17
**Connector: feed id from `Fid:` status lines + publish state.** `cap_feed`
is now taken from tssvc's periodic status line ("Offline, Feed unchanged,
…, Fid: feXXXXXXXXXX, Ch: default") — the station's actual configured feed —
with the old any-token grep kept as fallback. New `cap_feed_state` reports
the leading state word: re-staged bench units still configured with their
old SITE feed report "Offline", and the dashboard now hides that feed's
live image instead of showing another camera's pictures as this device's
(found on the 2026-08-17 re-staged batch: Pitta et al showed Gartree
Cabins/Vulcan/Saltley site frames).

### v4.53 — 2026-08-17 (legacy line, Witty-Pi-4 `main`)
**IOVision Phase A: fleet management for legacy-firmware devices.** The
connector, camera.sh and autoUpdate.sh are ported from this (v5) line into
the firmware-agnostic v4 branch, installing under `/home/pi/wittypi`
(`vision_home` points there; identical layout shape). Self-updates use the
API's `/v1/sw/legacy/*` mirror channel. Dashboard schedule CONTROL is
blocked server-side for 4.x devices (schedule telemetry stays read-only);
camera control is fully live. deploy.sh gains the never-/root guard and
validated mirror-first tarball fetch.

### v5.57 — 2026-08-17
**Software distribution via API mirror.** The whole bench fleet NATs behind
one office IP, and 18 devices probing raw.githubusercontent.com every 15 min
(plus release-day tarball pulls) got that IP 429-banned by GitHub — found
when an enrolment piped GitHub's rate-limit page into bash. autoUpdate.sh
and deploy.sh now fetch the version probe, deploy.sh and the repo tarball
from `https://api.insideoutgroup.co.uk/v1/sw/*` (droplet-cached, 5-min TTL,
serves stale if GitHub is down) with GitHub direct as fallback. All fetches
are validated before use (version format, `#!` + `bash -n`, gzip magic) so
an error page can never again execute or half-install.

### v5.56 — 2026-08-17
**Connector: Teleport feed id.** collect.sh also reports `cap_feed` — the
feed id (e.g. `feq3stropy57`) grepped from the current boot's tssvc journal
and cached in `$VISION_HOME/.teleport_feed` for long uptimes where the
journal rotates. The dashboard uses it to show each device's latest captured
image via Teleport frame-get (API key held server-side, never on devices or
in browsers).

### v5.55 — 2026-08-17
**Connector: Teleport capture pipeline status.** collect.sh parses the tssvc
journal (`journalctl -u tssvc`, short-unix format) for the latest frame
events: "Next frm" → `cap_due_at`/`cap_interval_s`, "Got frm" →
`cap_last_at`/`cap_size_kb`/`cap_shoot_ms`, "Up frm" →
`cap_up_at`/`cap_up_ms`, plus `cap_svc` (systemd state) and `cap_method`
(learned captureMethod). Timestamps are epoch seconds UTC; Go durations
("10m0s", "4.106s", "982ms") are parsed to ms. Read-only; skipped where the
tssvc unit isn't installed; falls back to `sudo -n journalctl` if the pi
user can't read the journal (`cap_log_error=journal_unreadable` if neither
works). Server derives capture faults (service down / frame due but never
captured / uploads stuck); dashboard shows last capture, last upload and
next-due on the device card and page.

### v5.54 — 2026-08-17
**Connector: data-usage counters.** collect.sh reports the kernel interface
byte counters (eth0+wlan0 rx/tx, all traffic including Teleport uploads).
The server derives per-day usage and flags devices over the configurable
MB/day budget. First release under opt-in updates: bench devices take it
automatically; field devices need the dashboard approval tick.

### v5.53 — 2026-08-14
**Opt-in updates (connector 2.3).** Fleet-wide silent auto-updates retired:
autoUpdate now HOLDS a newer published version ("waiting for approval")
unless the device's one-shot approval is set from the dashboard. The
connector relays the approval as `.update_approved`; approved devices
update at the next cron tick (≤15 min) instead of waiting for the daily
stamp; the server clears the approval automatically once the new version
reports. `autoUpdate.sh force` on the box keeps working regardless.
NOTE: this release itself is the last to roll out unconditionally.

### v5.52 — 2026-08-14
**Field power savings, bench-aware.** Devices classified as field (office
SSID not visible) turn off HDMI, wifi and bluetooth (~50-80 mA), with wifi
waking once a day just long enough to re-scan for the bench before blocking
again. Bench devices keep everything on for troubleshooting and scan every
cycle, so arriving at/leaving the office flips the profile automatically.
Profiles re-apply each 5-min cycle (reboot self-heals); a device whose scan
errors never blocks its own wifi. Telemetry gains `powersave=0/1`.

### v5.51 — 2026-08-14
**Bench scan hardening + diagnostics.** rfkill-unblock and raise wlan0
before scanning (old fleet builds soft-block wifi), retry once after a
settle delay, and report `office_scan_error` (first error line, or
iw_not_installed) when a scan cannot run — a device that can't scan now
says so instead of silently never flagging (found on Lobster Roll).

### v5.50 — 2026-08-14
**Connector: test-bench detection.** collect.sh scans for the office wifi
SSID (InsideOut) each cycle — visibility means the unit is physically at
the office, so the dashboard can itemise bench units separately from field
deployments. Scan only, never connects; needs the fleet-default passwordless
sudo (silently absent otherwise → treated as field).

### v5.49 — 2026-08-14
**Retire legacy pi-user cron jobs (RemoteIoT era).** deploy.sh now removes
`check3g.sh` (network-loss rebooter with no loop protection — fought the
current watchdog and caused unattributed 0x0b reboots) and the legacy
`synctime.sh` entry from the pi crontab. Everything else there is kept,
including the @reboot GPIO setup that wires the camera shutter trigger.
Version bumped so the cleanup rides the nightly auto-update fleet-wide.

### v5.48 — 2026-08-12
**Connector: watchdog-reboot attribution.** collect.sh reports
`net_reboot_last` (the newest stamp in checkInternet.sh's `.net_reboot_log`),
so the server can attribute an 0x0b reboot recovery to the connectivity
watchdog (failed network pings) rather than a manual reboot — shown on the
dashboard's availability outage tooltips.

### deploy.sh: never install to /root — 2026-08-11
(No SOFTWARE_VERSION bump: deploy-script-only change, fetched fresh each run.)
Nightly auto-update runs (root cron, no SUDO_USER) resolved TARGET_HOME to
/root and deployed a full shadow runtime at /root/vision-service — the
deploy reported success while the real install at /home/pi/vision-service
stayed on the old version (observed on both pre-v5.43-migrated bench
devices, whose 00:12 checks "updated" v5.44→v5.46 invisibly). TARGET_HOME
now never resolves to /root, and any existing shadow tree is killed by path
and removed on the next deploy.

### v5.47 — 2026-08-11
**Connector: OS release in telemetry.** collect.sh now reports `os_release`
(PRETTY_NAME from /etc/os-release) alongside the existing `pi_model` and
`kernel`, so the fleet UI can show hardware + distro per device.

### v5.46 — 2026-08-10
**Connector 2.2: network health telemetry.** Two signal-quality measures for
tracking degradation over time on metered SIMs:
- `net_post_ms` / `net_post_bytes` — timing of the previous telemetry POST,
  reported every cycle. Zero extra data: it measures traffic we already send.
- `net_dl_kbps` — micro download test (128 KB from `/v1/speedtest`), at most
  once per UTC day at a randomized awake cycle (1-in-24 dice per 5-min cycle),
  so timing is irregular and duty-cycled devices test whenever awake.
  ~4 MB/month per device.

### v5.45 — 2026-08-10
**Connector: internal IP in telemetry.** collect.sh now reports
`internal_ip` (source address of the default route, `hostname -I` fallback),
letting the server classify which router/network each device sits behind
(office wifi vs Unifi vs 4G routers) from its subnet. No agent code change —
the connector forwards all collector key=value pairs.

### v5.44 — 2026-08-10
**Connector 2.1: snapshot timestamp in telemetry.** The camera settings dict
now includes `snapshot_at` (the `[...]` timestamp of the cameraSettings.log
line it came from), so UIs can show how fresh the displayed settings are —
"unknown values from a fresh read" and "stale snapshot" are no longer
indistinguishable.

### v5.43 — 2026-08-10
**The connector — iovision fleet module ships with the runtime**
(`Software/connector/` → `/home/pi/vision-service/connector/`). The iovision
management agent (telemetry, command queue: schedules/camera/logs) moves into
this repository and rides the standard update channel — deploy.sh/autoUpdate.sh
update it with the same atomic `.new` + syntax-gate rules (python files gated
with `py_compile`). This retires the agent's separate `update_agent` mechanism
(one field-hardened update path instead of two; the connector rejects the old
command with a pointer here).
- **Code on every device, running only where enrolled**: the connector starts
  solely where `/etc/iovision/config.yaml` exists. Enrolment (from the iovision
  dashboard) writes credentials and enables `vision-connector.service` — code
  is already present via auto-update, so enrolling is a config-drop.
- Deploy migrates pre-v5.43 enrolled devices automatically: legacy
  `iovision-agent.service` + `iovision/` dir retired, connector service
  installed and (re)started.
- New deps: `python3-requests`, `python3-yaml` (apt; installed by both
  install.sh and deploy.sh).

### v5.42 — 2026-08-09
**Camera snapshot state files writable by both writers.** `cameraSettings.log`
and `.camera_log_date` are written by the root cron AND by operator/agent runs
as `pi`; whichever created the file first locked the other out ("Permission
denied" on every append — field report: agent-triggered `logsettings` printed
its success message while the snapshot line silently failed to land, and the
snapshot only refreshed when the root cron happened to run). `settings_log_line`
and the new `stamp_today` helper now `chmod 666` the files after writing (owner-
only op, failure ignored) — same philosophy as the world-writable I2C lock.

### install.sh source validation — 2026-08-06
(No SOFTWARE_VERSION bump: changes the installer only; fresh installs fetch
it from main directly, deployed devices are unaffected.)
- `install.sh` now verifies its source tree is a genuine visIOn v5 tree
  (`utilities.sh` + `camera.sh` + `autoUpdate.sh`) before copying. Previously,
  piping the script from curl on a device with a legacy `~/wittypi` install
  resolved `SRC_DIR` to the caller's cwd and **silently installed the old v4
  tree as the runtime** (field report: chmod failures on the v5-only files,
  no schedules synced).
- With no valid local source (the curl-pipe fresh-install case), it downloads
  main from GitHub to a temp dir and re-execs from there — making
  `curl -sSL .../Software/install.sh | sudo bash` a genuine one-liner.
  Download failure aborts loudly; nothing is installed.

### v5.41 — 2026-08-02
**Shutter count + fleet auto-update.**
- `camera.sh shuttercount` reads the body's shutter actuation count
  (`/main/status/shuttercounter`); also shown in `camera.sh status` and
  the interactive-menu header, and recorded in every daily
  `cameraSettings.log` snapshot (excluded from CHANGED detection, like
  battery — wear is tracked by the daily line itself, giving frames/day
  straight from the log).
- **`autoUpdate.sh`**: devices now update themselves when a new version is
  published (= a bumped `SOFTWARE_VERSION` pushed to `main`). Cron
  attempts at :12/:27/:42/:57, date-stamped to one completed check per
  day (an offline check does not stamp — it retries next tick, so short
  wake windows still get their daily check). The remote version is probed
  by fetching raw `utilities.sh` (~30 KB); the full deploy only runs when
  versions differ, downloaded to a temp file and syntax-checked first —
  never piped from the network. deploy.sh's own version gate, atomicity
  and interrupt-safety make a mid-update power cut recoverable.
  Per-device opt-out: `AUTO_UPDATE=0` in `autoUpdate.conf`. Manual:
  `autoUpdate.sh force`.
- Note: devices at ≤ v5.40 need **one final manual deploy** to receive
  the auto-updater; from then on updates are automatic.

### v5.40 — 2026-07-31
**Daily camera-settings snapshot** (`camera.sh logsettings` + cron): one
compact `key='value'` line per day in a separate **`cameraSettings.log`**
so drift in camera/lens settings is visible over time (lens swap, knocked
mode dial, changed ISO…).
- Snapshot covers model, **lens name**, all 12 parameters, and battery
  level; when any value (battery excluded — it always drifts) differs from
  the previous snapshot, a `CHANGED` line names the keys and old→new
  values, mirrored into wittyPi.log.
- Cron attempts at :05/:20/:35/:50 with a date stamp
  (`.camera_log_date`, Europe/London): devices wake on schedule, so a
  fixed daily time would miss short wake windows; after the day's
  snapshot every further tick is a no-op statefile read. 60 s uptime gate
  keeps it out of the boot window.
- Power-state restore: if the camera was off, it is powered off again
  after the read — the logger never leaves the camera drawing power.
- Failure handling: camera absent / gphoto2 missing writes one WARN line
  and still stamps the day (no hourly relay cycling on a dead camera).
- `cameraSettings.log` + `.camera_log_date` are per-device state (deploys
  never touch them).

### v5.39 — 2026-07-31
**Focus square selection** (`camera.sh focus <point> [af]`, plus an
interactive-menu entry): moves the liveview focus square via
`eoszoomposition=x,y`.
- The coordinate space is the full sensor frame, so the grid is **computed
  from the attached body's frame size**, never hard-coded: explicit
  `CAMERA_FRAME_W/H` override (buttonRelay.conf) > model lookup
  (1300D/T6 = 5184×3456, 2000D/T7 = 6000×4000) > logged 1300D fallback.
- Nine named points on a 3×3 grid at 1/6, 1/2, 5/6 of the frame:
  top/middle/bottom × left/centre/right (e.g. centre on a 1300D =
  2592,1728; on a 2000D = 3000,2000).
- Liveview (`viewfinder=1`) is raised around the operation — the EOS only
  accepts a position while liveview is up — and dropped afterwards
  (mirror down). Optional `af` argument drives autofocus at the new point
  (`autofocusdrive=1`), with MF/no-lock failure reported.
- `camera.sh focus` with no arguments prints the detected frame size and
  the computed coordinates of all nine points.

### v5.38 — 2026-07-31
**Camera control module** (`camera.sh`): view and change capture parameters
on the attached Canon DSLR (EOS 1300D / 2000D) over USB via gphoto2 —
interactive menu plus a scriptable CLI (`status` / `list` / `get` / `set` /
`on` / `off`).
- Parameters: iso, aperture, shutter, expcomp, wb, format, metering,
  style, drive, focusmode, target, aemode. Choices are read **live from
  the camera** (aperture depends on the fitted lens), never hard-coded;
  read-only parameters (e.g. the exposure mode dial) are reported, not
  half-applied; every set is verified by read-back and logged.
- Camera power: the camera is fed through the button→relay watcher's relay
  (BCM 13 = wPi 23, from `buttonRelay.conf`; `CAMERA_RELAY_PIN` overrides).
  Before any gphoto2 command the relay is energised and the script waits
  (≤25 s) for the camera to enumerate on USB (`lsusb`, Canon vendor
  `04a9`), then confirms `gphoto2 --auto-detect` sees it. Power is left ON
  after CLI get/set so scripted sequences don't power-cycle the camera per
  command; `camera.sh off` releases the relay.
- All gphoto2 invocations run under `timeout` (wedged PTP session guard);
  gvfs gphoto2 volume monitors are released before claiming the camera.
- `gphoto2` added to install.sh deps; deploy.sh also installs it on update
  for devices provisioned before v5.38.

### v5.37 — 2026-07-31 (first visIOn release)
Imported into the **visIOn** IoT endpoint management service as its
power-management module. Packaging/layout only — **no runtime behaviour
changes**; all scripts are self-locating and unchanged apart from the
version string.
- Install target moved from `/home/pi/wittypi` to `/home/pi/vision-service`
  (`VISION_HOME` service root = run directory, runtime installed directly in
  it; future modules sit in subfolders alongside)
- `deploy.sh` retargeted at the visIOn repository (`main` branch) and now
  **migrates previous-layout installs automatically** (`/home/pi/wittypi`
  and the interim `/home/pi/vision/wittypi`): legacy
  daemon and children stopped (by pidfile and by path), full-tree copy
  preserves all per-device state (`schedule.wpi`, `buttonRelay.conf`, logs,
  `.net_*` watchdog state, hooks, backups), and the legacy install is
  **removed** after the copy is diff-verified (kept as
  `wittypi.pre-vision` only if verification fails); leftover remnants are
  reported for manual attention
- `/etc/init.d/wittypi` **and the cron entries** (time sync + connectivity
  watchdog) are regenerated idempotently on every deploy, before the
  version gate — a migrated or interrupted device is healed even when the
  software version is already current (previously stale legacy-path cron
  entries would have silently disabled time sync and the watchdog)
- `install.sh` anchors at `$VISION_HOME` regardless of invocation directory
- Upstream UUGear Web Interface (UWI) install step removed from `install.sh`
  — headless field devices; third-party curl-to-bash at provisioning was
  unwanted
- Lock (`/var/lock/wittypi.i2c.lock`), pidfiles, cron entries, log formats
  and the `/etc/init.d/wittypi` service name are unchanged

### v5.36 / v4.52 — 2026-07-31
Button-relay watcher hardening after field test: spawned via `setsid` with
stdin detached (immune to service-manager session teardown after the daemon
exits); unconditional startup breadcrumb and a log line on **every** exit
path, so a missing watcher is diagnosable from wittyPi.log alone; pid-reuse
guard — the single-instance kill now verifies `/proc/<pid>/cmdline` before
killing (a stale pidfile after reboot usually points at an innocent process).

### v5.35 / v4.51 — 2026-07-31
Fix "toggles logged but pin unchanged": watcher instances accumulated across
daemon restarts/deploys and each toggled the relay per press — two instances
cancel out. Pidfile-based single instance (newest replaces oldest);
deploy.sh kills the old watcher on update; toggle/pulse log lines now name
the pin and level.

### v5.34 / v4.50 — 2026-07-31
Relay default corrected to **BCM 13** (physical pin 33) — the requested
"gpio 23" was wiringPi numbering (wPi 23 = BCM 13). Untouched auto-created
configs from v5.32/v5.33 migrate to the new defaults; edited configs are
never touched.

### v5.33 / v4.49 — 2026-07-30
Button-relay watcher **enabled by default on firmware Rev 14+**
(`ENABLE_BUTTON_RELAY=auto`): auto-on when the firmware reports Rev 14+,
stays off (with explanatory log) on ≤ Rev 13 where the MCU pulses the button
line during alarm shutdowns. Explicit 1/0 force per device.

### v5.32 / v4.48 — 2026-07-30
**New feature: button→relay watcher** (`buttonRelay.sh`). The push button is
hardwired to BCM GPIO-4 and unused while the Pi runs on Rev 14+ firmware —
presses now drive a configurable relay GPIO (toggle or timed pulse,
active-high/low). Per-device `buttonRelay.conf` is auto-created and never
overwritten by deploys. No firmware change needed.

### v5.31 / v4.47 — 2026-07-07
Time sync over **HTTPS** (`https://www.google.com`). Field log showed the
clock stepping backwards ~15 min right after a "successful" sync: carrier
proxies on 3G can serve cleartext HTTP responses from cache with a stale
`Date:` header. TLS responses cannot be cached by middleboxes.

### v5.30 / v4.46 — 2026-07-06
I2C lock file permissions: root-created 644 lock made non-root `wittyPi.sh`
menu runs fail with "Permission denied / Bad file descriptor" and skip
locking. Lock is now created world-writable by root; a read-only fd fallback
covers pre-existing root-owned files (flock takes LOCK_EX on read fds).

### v5.29 / v4.45 — 2026-07-05 (with firmware Rev 15 on `firmware-rev14`)
**Downtime-hardening release** — fixes every confirmed finding of the
2026-07 multi-agent IoT downtime review:
- Alarm registers written **day-first**: torn rewrites are future-dated for
  daily schedules on Rev 14 (which clears its suppression flag on the first
  byte of a rewrite — the root cause of mid-boot power-cut "boot flapping")
- `verify_alarm_in_future` rewritten with firmware-matched day-of-month
  semantics; shutdown alarms log-only (never cleared); never acts on
  unreadable registers; `_parse_alarm_to_epoch` resolves nearest occurrence
  with real month lengths (verified incl. leap February)
- I2C read failures no longer silently become 0 via command substitution;
  RTC/alarm getters validate every register; `rtc_to_system` refuses an
  unreadable RTC
- daemon/runScript take the shared I2C flock; daemon spawns runScript with
  the lock fd closed
- `system_to_rtc` only runs after network time actually applied (stale
  fake-hwclock time can no longer clobber a correct RTC)
- Guaranteed-Wake wakes landing mid-OFF-window return to sleep after 5 min
  instead of staying up through the next cycle (~48 h on weekend-off
  schedules)
- Schedule engine: zero-cycle-duration guard (malformed schedules no longer
  kill the engine via division by zero with no alarms written)
- checkInternet: `grep -c` daily-cap quirk fixed
- deploy/install: `utilities.sh` (version carrier) copied **last** so an
  interrupted deploy can't lock in a mixed install; syncTime call no longer
  aborts deploy under `set -e` before cron install

### v5.28 / v4.44 — 2026-06-10
Fix time sync never correcting >1 h drift: `rtc_to_system` disabled NTP
persistently (`timedatectl set-ntp 0` with no re-enable) after any offline
boot; both manual clock-set paths now bracket with disable/enable. curl
connect timeouts 3 s → 15 s (+ `--max-time 25`) for 3G links.

### v5.27 / v4.43 — 2026-06-07
Fix BST scheduler picking an already-passed boundary on daily schedules:
boundary selection now compares DST-corrected times (with 60 s slack). Was
costing one hour of downtime at every cycle boundary during BST (invisible
in GMT).

### v5.26 / v4.42 — 2026-05-28
Cron PATH fix: cron runs with `PATH=/usr/bin:/bin`, missing `i2cdetect`
(`/usr/sbin`) — syncTime/checkInternet silently no-opped on every tick.
`firmware-rev14` additionally shipped firmware patch 5.28e (sticky
`turnOffFromTXD` — see firmware section).

### v5.25 / v4.41 — 2026-05-28
Cron boot-window safeguards: 60 s uptime gate + shared flock for cron I2C
jobs; 60 s floor on computed shutdown alarms. (`firmware-rev14` also shipped
firmware patch 5.28d — TXD boot-glitch guard + stale-alarm2 suppression.)

### v5.24 / v4.40 — 2026-05-28
Stop firmware auto-waking after scheduled shutdown: cleared
`IGNORE_LV_SHUTDOWN`, set `RECOVERY_VOLTAGE=255` (non-L3V7). A scheduled
sleep previously looked like a power cycle (immediate LV-recovery wake).

### v5.23 — 2026-05-28 (`firmware-rev14` only)
Reverted the ALARM2_TRIGGERED sleep-preservation experiment (blocked the
next scheduled shutdown whenever the daemon didn't rewrite alarm2).

### v5.22 / v4.39 — 2026-05-28
Only clear **stale** shutdown alarms at boot; valid future alarms preserved
(unconditional clearing made scheduled shutdowns fail on WAIT/ended/parse
paths).

### v5.21 / v4.38 — 2026-05-28
First round of field bug fixes post-Rev 14: gpio-shutdown overlay stripped
from boot config, reboot-loop prevention.

### v5.20 / v4.37 — 2026-05-28
Schedule sync on deploy: device `schedules/` folder made to exactly match
the repo set (obsolete files deleted, new added, changed updated; the active
`schedule.wpi` selection always preserved).

### v5.0 — 2026-05-26 (`firmware-rev14` branch created)
Firmware Rev 13 + matching Pi software. Branch split: `main` stays
firmware-agnostic.

### v4.36 — 2026-05-26
Phase-1 reliability backstops (firmware-agnostic): Guaranteed Wake written
every boot, DEFAULT_ON, alarm validation and fallbacks, tzdata check.

### v4.35 … v4.23 — 2026-04/05 (pre-split lineage)
- v4.35/v4.34: schedule catalogue curation (two new schedules; duplicate
  removed)
- v4.33: ping timeout raised for 3G devices
- v4.32: internet connectivity watchdog with auto-reboot (rate-limited)
- v4.31–v4.29: DST correction limited to daily/weekly schedules; DST drift
  fixes; network-first time sync at boot
- v4.28/v4.27: periodic network time sync via cron (15 min)
- v4.26: custom schedules added to deployment
- v4.25: GPIO-4 soft shutdown removed — hardware cuts power directly
- v4.24: **DST handling for Europe/London** (RTC stores UTC; display/
  schedule in local time) — the fork's founding change
- v4.23: network timestamp extraction hardening
- plus: one-liner remote deploy script; fresh-install fix (#2)

---

## Firmware (ATtiny841, branch `firmware-rev14`)

| Rev | I2C id | Date | Summary |
|---|---|---|---|
| **15** | `0x0F` | 2026-07-05 | Downtime-hardening: `alarmWriteHold` (pauses alarm evaluation during register rewrites — kills the torn-rewrite mid-boot power cut); SYS_UP boot watchdog (30 min, reason `0x0d` — a hung boot is power-cycled instead of holding power forever); atomic `sleep()` entry (lost-wake race); Guaranteed Wake floor (reg 49 forced to 24 h if 0); `I2C_TIMEOUT=20 ms` on the internal soft-I2C (wedged RTC bus can no longer hard-brick the MCU); TXD reboot detection re-samples ×4 (~28 s); `delay()` int16 overflow fix; EEPROM wear fix (telemetry regs no longer persisted); `alarm1Delayed` reset paths. Build now **requires** `wiremode=slave` + `millis=disabled` + **Counterclockwise pin mapping**; 8188/8192 bytes. Known residual: day-of-month alarm matching can't catch up an alarm missed on the last day of a month (bounded to ≤1 day by the GW floor). |
| **14** | `0x0E` | 2026-05-28 | Physical button shutdown removed entirely (button wakes from sleep only; firmware never touches the shared button/GPIO-4 line). Patches b–e (2026-05/06): b — revert ALARM2 sleep-preservation; c — RECOVERY_VOLTAGE default back to 255 (was auto-waking after every scheduled shutdown); d — TXD boot-glitch guard (`systemIsUp` required before TXD-low means shutdown) + stale-alarm2 suppression at wake; e — sticky `turnOffFromTXD` cleared in the Timer1 reboot branch (a detected reboot previously disabled all subsequent alarm2/LV power cuts). |
| **13** | `0x0D` | 2026-05-26 | Field-reliability release: `sleep()` moved out of Timer1 ISR (`pendingSleep`); `internalBusBusy` mutex; alarm catch-up window 4 s → 86400 s; DEFAULT_ON enforced every boot ("any power input wakes"); dormant temperature-action + sleep-LED code removed for flash headroom. |
| **12** | `0x0C` | 2026-04-14 | Deterministic power-cut delay (Timer1 reset on all shutdown paths); WDT turningOff timeout removed; dummy-load pulsing removed. |
| **11** | `0x0B` | 2026-04-11 | Button disabled from initiating shutdown while running; LV grace period 180 s → 250 s; several alarm/BCD/SYS_UP fixes (window 2 s → 4 s, `copyAlarm` 5th register, LED/SYS_UP shared-pin retry). |
| **10** | `0x0A` | 2026-04-11 | WDT-based turningOff safety timeout (36 s) against power-never-cut deadlock. |
| **7** | `0x07` | 2024-06 | Upstream baseline imported into this repo. |

Sketch folders: current = `Firmware/WittyPi4_v15/` (canonical source
`Firmware/WittyPi4/WittyPi4.ino`); previous revisions retrievable from git
history (`Firmware/WittyPi4_v14/` was removed at Rev 15).
