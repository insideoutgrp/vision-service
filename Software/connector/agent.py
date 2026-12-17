"""visIOn connector — the online fleet module: telemetry up, commands down.

Runs alongside vision-service (never replaces it): telemetry is collected by
collect.sh through vision-service's own tools, and every command delegates to
vision-service scripts (camera.sh, runScript.sh). Designed for duty-cycled
devices with hard power cuts: telemetry spools to disk (atomic writes) and
drains on next connectivity; commands are idempotent and re-deliverable.
"""
import argparse
import json
import logging
import os
import random
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml

log = logging.getLogger("connector")

AGENT_VERSION = "2.10"  # connector era: updates ride vision-service autoUpdate
# Fallback ingress: the dashboard host relays /v1/* to the API over a
# different network path. Used only when the primary API is unreachable
# at the connection level — survives a broken carrier<->DO route (the
# 2026-08-17 Tele2/LINX peering outage blacked the fleet out for ~105
# min while this path stayed up). Overridable via config fallback_url.
FALLBACK_URL = "https://statics-dashboard.netlify.app/relay"
SPEEDTEST_KB = 128     # ~4 MB/month/device at one test per day — SIMs pay per MB
HERE = Path(__file__).resolve().parent
LOG_FILES = {"wittyPi.log", "schedule.log", "cameraSettings.log"}  # tail allowlist
SHIP_LOG = "wittyPi.log"
SHIP_MAX = 32 * 1024
# v2.5: additional cached log sources — shipped as report["logs"] deltas and
# stored per-source server-side (30-day cache) for the dashboard Logs viewer.
SHIP_EXTRA_FILES = {"schedule": "schedule.log"}
SHIP_JOURNALS = {"tssvc": "tssvc"}
EXTRA_SHIP_MAX = 16 * 1024   # per source per report — metered SIMs pay per MB
# v2.8: nearby Victron solar charger over Bluetooth (victron.py, ~20 s per
# cycle). Fleet-wide off switch from the server, cached across cycles.
VICTRON_TIMEOUT = 75
# v2.10: lens heater on the Automation HAT's relay 2 (BCM 19, active high;
# relay 1, BCM 13, is the camera). The server decides on/off and each answer
# is a lease ("hold_s"): with no fresh answer by then the heater goes off by
# itself, so a lost link or a dead server never leaves it running.
HEATER_PIN = 19
HEATER_CHECK_S = 30    # lease checks between cycles


class Agent:
    def __init__(self, cfg_path: Path):
        local = yaml.safe_load(cfg_path.read_text())
        self.server = local["server_url"].rstrip("/")
        self.device_id = local["device_id"]
        self.vision_home = Path(local.get("vision_home", "/home/pi/vision-service"))
        self.interval = int(local.get("interval_s", 300))
        self.data_dir = Path(local.get("data_dir", "/var/lib/iovision"))
        self.spool = self.data_dir / "spool"
        self._pending_offsets: dict = {}
        self.spool.mkdir(parents=True, exist_ok=True)
        self.fallback = str(local.get("fallback_url", FALLBACK_URL)).rstrip("/")
        self.heater_pin = int(local.get("heater_pin", HEATER_PIN))
        self.heater_state = self.data_dir / "heater.json"
        self.session = requests.Session()
        self.session.headers.update(
            {"X-Device-Id": self.device_id, "Authorization": f"Bearer {local['token']}"}
        )

    def request(self, method: str, path: str, **kw) -> requests.Response:
        """Primary API first; on a CONNECTION-level failure retry once via the
        relay. HTTP error statuses are returned as-is (the origin answered —
        the path works, the request is the problem)."""
        try:
            return self.session.request(method, f"{self.server}{path}", **kw)
        except requests.exceptions.RequestException as e:
            if not self.fallback:
                raise
            log.warning("primary API unreachable (%s) — retrying via relay",
                        e.__class__.__name__)
            return self.session.request(method, f"{self.fallback}{path}", **kw)

    # ---------------------------------------------------------- telemetry

    def collect(self) -> dict:
        report = {"reported_at": datetime.now(timezone.utc).isoformat(),
                  "agent_version": AGENT_VERSION}
        try:
            out = subprocess.run(
                ["bash", str(HERE / "collect.sh"), str(self.vision_home)],
                capture_output=True, text=True, timeout=90,
            ).stdout
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    report[k.strip()] = v.strip()
        except Exception as e:
            report["collect_error"] = str(e)[:200]
        report.update(self._victron())
        hs = self._heater_read()
        report["heater_on"] = 1 if hs.get("on") else 0
        if hs.get("reason"):
            report["heater_reason"] = hs["reason"][:80]
        snap = report.pop("camera_snapshot", "")
        if snap:
            cam = dict(re.findall(r"(\w+)='([^']*)'", snap))
            # the snapshot line is timestamped "[YYYY-MM-DD HH:MM:SS] ..." —
            # surface it so UIs can show how fresh the settings are
            m = re.match(r"^\[([^\]]+)\]", snap)
            if m:
                cam["snapshot_at"] = m.group(1)
            report["camera"] = cam
        report["log_delta"] = self._log_delta()
        logs = {}
        for src, fname in SHIP_EXTRA_FILES.items():
            d = self._file_delta(self.vision_home / fname,
                                 f"log_offset_{src}", EXTRA_SHIP_MAX)
            if d:
                logs[src] = d
        for src, unit in SHIP_JOURNALS.items():
            d = self._journal_delta(unit, f"log_since_{src}", EXTRA_SHIP_MAX)
            if d:
                logs[src] = d
        if logs:
            report["logs"] = logs
        # Network health piggybacked on our own traffic: timing of the previous
        # telemetry POST (continuous, costs nothing) and the latest micro
        # speed test (one-shot — reported once, not repeated every cycle).
        report.update(getattr(self, "_last_post", {}))
        if getattr(self, "_last_speedtest", None):
            report.update(self._last_speedtest)
            self._last_speedtest = None
        return report

    def _log_delta(self) -> str:
        """New wittyPi.log bytes since last successful ship (offset in state file)."""
        logf = self.vision_home / SHIP_LOG
        if not logf.exists():
            return ""
        state = self.data_dir / "log_offset"
        try:
            offset = int(state.read_text())
        except Exception:
            offset = 0
        size = logf.stat().st_size
        if size < offset:  # rotated/truncated
            offset = 0
        with open(logf, "rb") as f:
            f.seek(max(offset, size - SHIP_MAX) if size - offset > SHIP_MAX else offset)
            data = f.read(SHIP_MAX)
        self._pending_offset = size
        return data.decode("utf-8", "replace")

    def _file_delta(self, path: Path, state_name: str, cap: int) -> str:
        """New bytes of a file since the last successful ship (per-source
        offset state; committed only after the report lands)."""
        if not path.exists():
            return ""
        state = self.data_dir / state_name
        try:
            offset = int(state.read_text())
        except Exception:
            offset = 0
        size = path.stat().st_size
        if size < offset:  # rotated/truncated
            offset = 0
        if size == offset:
            return ""
        with open(path, "rb") as f:
            f.seek(max(offset, size - cap) if size - offset > cap else offset)
            data = f.read(cap)
        self._pending_offsets[state_name] = size
        return data.decode("utf-8", "replace")

    def _journal_delta(self, unit: str, state_name: str, cap: int) -> str:
        """New journal lines for a unit since the last successful ship
        (epoch state, 1s overlap; works back to old systemd — no
        --cursor-file dependency)."""
        state = self.data_dir / state_name
        try:
            since = int(float(state.read_text()))
        except Exception:
            since = int(time.time()) - 6 * 3600  # first ship: last 6h
        argv = ["journalctl", "-u", unit, "--since", f"@{since}",
                "-o", "short", "--no-pager"]
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=25)
            if r.returncode != 0:
                r = subprocess.run(["sudo", "-n"] + argv, capture_output=True,
                                   text=True, timeout=25)
        except Exception:
            return ""
        out = r.stdout or ""
        if r.returncode != 0 or out.lstrip().startswith("-- No entries"):
            out = ""
        self._pending_offsets[state_name] = int(time.time()) - 1
        return out[-cap:]

    def _commit_log_offset(self):
        off = getattr(self, "_pending_offset", None)
        if off is not None:
            tmp = self.data_dir / "log_offset.tmp"
            tmp.write_text(str(off))
            tmp.rename(self.data_dir / "log_offset")
        for name, val in getattr(self, "_pending_offsets", {}).items():
            tmp = self.data_dir / (name + ".tmp")
            tmp.write_text(str(val))
            tmp.rename(self.data_dir / name)
        self._pending_offsets = {}

    def _victron(self) -> dict:
        """vic_* fields from victron.py. Runs as root (BlueZ D-Bus); in the
        field it switches Bluetooth on for the pass and off again, so the
        power-save profile collect.sh applies stays in force."""
        script = HERE / "victron.py"
        try:
            enabled = (self.data_dir / "victron_enabled").read_text().strip() != "0"
        except OSError:
            enabled = True
        if not enabled or not script.exists():
            return {}
        argv = ["sudo", "-n", sys.executable, str(script),
                "--state", str(self.data_dir / "victron.json")]
        try:
            if (self.vision_home / ".bench_state").read_text().strip() == "field":
                argv.append("--field")
        except OSError:
            pass
        try:
            out = subprocess.run(argv, capture_output=True, text=True,
                                 timeout=VICTRON_TIMEOUT).stdout
        except subprocess.TimeoutExpired:
            return {"vic_fail": "timeout"}
        except Exception as e:
            return {"vic_fail": str(e)[:80]}
        found = {}
        for line in out.splitlines():
            if line.startswith("vic_") and "=" in line:
                k, v = line.split("=", 1)
                found[k.strip()] = v.strip()
        return found

    def spool_report(self, report: dict) -> None:
        tmp = self.spool / f".{uuid.uuid4().hex}.tmp"
        tmp.write_text(json.dumps(report))
        tmp.rename(self.spool / f"{report['reported_at']}.json")  # atomic — power cuts

    def drain(self) -> bool:
        files = sorted(self.spool.glob("*.json"))
        if not files:
            return True
        batch = files[-20:]  # newest matter most; older follow next round
        reports = []
        for f in batch:
            try:
                reports.append(json.loads(f.read_text()))
            except Exception:
                f.unlink()
        # Pre-encode so we know the exact byte count, and time the POST —
        # a free upload latency/throughput proxy on traffic we already pay for.
        payload = json.dumps({"reports": reports})
        t0 = time.monotonic()
        try:
            r = self.request("POST", "/v1/telemetry", data=payload,
                             headers={"Content-Type": "application/json"},
                             timeout=30)
            r.raise_for_status()
        except Exception as e:
            log.warning("telemetry send failed (%d spooled): %s", len(files), e)
            return False
        self._last_post = {"net_post_ms": round((time.monotonic() - t0) * 1000),
                           "net_post_bytes": len(payload)}
        for f in batch:
            f.unlink(missing_ok=True)
        self._commit_log_offset()
        log.info("sent %d report(s), %d still spooled", len(batch), len(files) - len(batch))
        return True

    def maybe_speedtest(self) -> None:
        """Micro download test: at most once per UTC day, fired at a random
        awake cycle (1-in-24 dice per 5-min cycle) so the timing is irregular
        and duty-cycled devices run it whenever they happen to be awake.
        128 KB/day ≈ 4 MB/month — the SIMs bill per MB, keep it small."""
        stamp = self.data_dir / "speedtest_date"
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            if stamp.read_text().strip() == today:
                return
        except Exception:
            pass
        if random.random() > 1 / 24:
            return
        try:
            t0 = time.monotonic()
            r = self.session.get(f"{self.server}/v1/speedtest?kb={SPEEDTEST_KB}",
                                 timeout=60)
            r.raise_for_status()
            elapsed = max(time.monotonic() - t0, 0.001)
            self._last_speedtest = {
                "net_dl_kbps": round(len(r.content) * 8 / 1000 / elapsed, 1)}
            stamp.write_text(today)
            log.info("speedtest: %d bytes in %.2fs (%.0f kbps)",
                     len(r.content), elapsed, self._last_speedtest["net_dl_kbps"])
        except Exception as e:
            log.warning("speedtest failed: %s", e)

    # ---------------------------------------------------------- lens heater

    def _gpio_write(self, pin: int, level: int) -> bool:
        """Drive a BCM pin as an output. wiringPi's gpio (what camera.sh
        uses) first; pinctrl / raspi-gpio for images without it."""
        attempts = (
            [["gpio", "-g", "mode", str(pin), "out"], ["gpio", "-g", "write", str(pin), str(level)]],
            [["pinctrl", "set", str(pin), "op", "dh" if level else "dl"]],
            [["raspi-gpio", "set", str(pin), "op", "dh" if level else "dl"]],
        )
        for steps in attempts:
            try:
                if all(subprocess.run(c, capture_output=True, timeout=10).returncode == 0
                       for c in steps):
                    return True
            except (OSError, subprocess.TimeoutExpired):
                continue
        log.warning("heater: could not drive BCM %d (no working gpio tool)", pin)
        return False

    def _heater_read(self) -> dict:
        try:
            return json.loads(self.heater_state.read_text())
        except Exception:
            return {}

    def _heater_write(self, state: dict) -> None:
        tmp = self.heater_state.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.rename(self.heater_state)  # atomic — power cuts

    def heater_apply(self, on: bool, hold_s: int, reason: str) -> None:
        """Follow the server: on for at most hold_s (the lease), else off.
        The relay is re-driven every time so a reboot, or someone toggling
        the pin by hand, is corrected at the next poll."""
        on = on and hold_s > 0
        prev = self._heater_read()
        if not self._gpio_write(self.heater_pin, 1 if on else 0):
            on = False
        state = {"on": on, "until": time.time() + hold_s if on else 0,
                 "reason": reason}
        self._heater_write(state)
        if bool(prev.get("on")) != on:
            log.info("heater %s (BCM %d): %s", "ON" if on else "OFF",
                     self.heater_pin, reason or "-")

    def heater_enforce(self) -> None:
        """Lease expiry: switch off once the last 'on' answer runs out."""
        st = self._heater_read()
        if st.get("on") and time.time() >= float(st.get("until") or 0):
            self._gpio_write(self.heater_pin, 0)
            self._heater_write({"on": False, "until": 0,
                                "reason": "lease expired (no fresh answer from the server)"})
            log.info("heater OFF (BCM %d): lease expired", self.heater_pin)

    # ---------------------------------------------------------- commands

    def run_commands(self) -> None:
        try:
            r = self.request("GET", "/v1/commands", timeout=30)
            r.raise_for_status()
            data = r.json()
            commands = data["commands"]
        except Exception as e:
            log.warning("command fetch failed: %s", e)
            return
        # Relay the dashboard's one-shot update approval to autoUpdate.sh via
        # a marker file. Server-authoritative: created when approved, removed
        # when not (the server clears the flag once the new version reports).
        marker = self.vision_home / ".update_approved"
        try:
            if data.get("update_approved"):
                marker.touch()
            else:
                marker.unlink(missing_ok=True)
        except OSError as e:
            log.warning("update-approval marker: %s", e)
        # Lens heater lease (server-decided; absent from older servers).
        if isinstance(data.get("heater"), dict):
            h = data["heater"]
            self.heater_apply(bool(h.get("on")), int(h.get("hold_s") or 0),
                              str(h.get("reason") or ""))
        # Victron off switch (server setting); absent from older servers.
        if "victron" in data:
            try:
                (self.data_dir / "victron_enabled").write_text(
                    "1" if data["victron"] else "0")
            except OSError as e:
                log.warning("victron switch: %s", e)
        for cmd in commands:
            log.info("command %s: %s %s", cmd["id"], cmd["type"], cmd.get("payload"))
            try:
                result = self.execute(cmd["type"], cmd.get("payload") or {})
                status = "done"
            except Exception as e:
                # A camera busy with (or just released by) a tssvc capture
                # reports an EMPTY choices list or refuses the USB claim, so
                # a perfectly valid value "fails" (seen on Cam 106
                # 2026-08-28: '8' rejected at 14:36, accepted on retry).
                # One retry after 30s absorbs the collision.
                if cmd["type"].startswith("camera_") and self._camera_transient(e):
                    log.info("camera busy — retrying %s once in 30s", cmd["type"])
                    time.sleep(30)
                    try:
                        result = self.execute(cmd["type"], cmd.get("payload") or {})
                        status = "done"
                    except Exception as e2:
                        result, status = {"error": str(e2)[:500],
                                          "retried": True}, "failed"
                else:
                    result, status = {"error": str(e)[:500]}, "failed"
            try:
                self.request("POST", f"/v1/commands/{cmd['id']}/result",
                             json={"status": status, "result": result}, timeout=30)
            except Exception as e:
                log.warning("result post failed for %s: %s", cmd["id"], e)
        if getattr(self, "_restart_pending", False):
            log.info("agent updated — exiting for systemd to restart with new code")
            sys.exit(0)

    @staticmethod
    def _camera_transient(e: Exception) -> bool:
        text = str(e)
        return ("not an available choice" in text
                or "Could not claim the USB device" in text
                or "Could not claim interface" in text)

    def _vs(self, *argv, timeout=180) -> str:
        r = subprocess.run(list(argv), capture_output=True, text=True,
                           timeout=timeout, cwd=self.vision_home)
        out = (r.stdout + r.stderr).strip()
        if r.returncode != 0:
            raise RuntimeError(f"rc={r.returncode}: {out[:500]}")
        return out[:4000]

    def execute(self, ctype: str, p: dict) -> dict:
        home = self.vision_home
        if ctype == "ping":
            return {"pong": True}
        if ctype == "set_schedule":
            name = Path(p["name"]).name  # no traversal
            r = self.request("GET", f"/v1/schedules/{name}", timeout=30)
            r.raise_for_status()
            tmp = home / "schedule.wpi.new"
            tmp.write_text(r.text)
            tmp.rename(home / "schedule.wpi")
            out = self._vs("bash", str(home / "runScript.sh"), "0", "revise", "apply")
            tail = self._vs("tail", "-5", str(home / "schedule.log"))
            return {"applied": name, "runScript": out[-1000:], "schedule_log": tail}
        if ctype == "camera_get":
            arg = ["get", p["param"]] if p.get("param") else ["status"]
            return {"output": self._vs("bash", str(home / "camera.sh"), *arg)}
        if ctype == "camera_set":
            return {"output": self._vs("bash", str(home / "camera.sh"),
                                       "set", p["param"], str(p["value"]))}
        if ctype == "camera_focus":
            argv = ["bash", str(home / "camera.sh"), "focus", p["point"]]
            if p.get("af"):
                argv.append("af")
            return {"output": self._vs(*argv)}
        if ctype == "camera_logsettings":
            return {"output": self._vs("bash", str(home / "camera.sh"), "logsettings")}
        if ctype == "tail_log":
            fname = Path(p.get("file", SHIP_LOG)).name
            if fname not in LOG_FILES:
                raise ValueError(f"file not allowed: {fname}")
            n = str(min(int(p.get("lines", 100)), 500))
            return {"output": self._vs("tail", f"-{n}", str(home / fname))}
        if ctype == "camera_refresh":
            # The daily snapshot is date-guarded (one wear datapoint per day);
            # clearing the stamp lets it run immediately. Works on any
            # vision-service version — the stamp is documented per-device state.
            (home / ".camera_log_date").unlink(missing_ok=True)
            # Repair split ownership: on most devices the root cron created
            # cameraSettings.log, so pi appends get Permission denied. We can't
            # chown it, but we CAN replace it (directory write) with an
            # identical copy that both writers can append to. vision-service
            # v5.42 keeps it 666 from then on.
            logf = home / "cameraSettings.log"
            if logf.exists() and not os.access(logf, os.W_OK):
                tmp = home / "cameraSettings.log.new"
                tmp.write_bytes(logf.read_bytes())
                os.chmod(tmp, 0o666)
                tmp.rename(logf)
                log.info("camera_refresh: repaired cameraSettings.log ownership (root->pi, 666)")
            out = self._vs("bash", str(home / "camera.sh"), "logsettings", timeout=300)
            snap = ""
            logf = home / "cameraSettings.log"
            if logf.exists():
                for line in logf.read_text(errors="replace").splitlines():
                    if " model='" in line:
                        snap = line
            return {"output": out[-500:], "snapshot": snap[-1500:]}
        if ctype == "reboot":
            # Detach + delay so the "done" result reaches the server before
            # the box goes down. sudo -n covers a non-root agent; plain
            # reboot covers root.
            subprocess.Popen("sleep 20; sudo -n reboot 2>/dev/null || reboot",
                             shell=True, start_new_session=True)
            return {"ok": True, "note": "rebooting in ~20s"}
        if ctype == "update_agent":
            raise ValueError(
                "update_agent is retired: the connector ships with vision-service "
                "and updates via autoUpdate.sh (SOFTWARE_VERSION bumps on main)")
        raise ValueError(f"unknown command type: {ctype}")

    # ---------------------------------------------------------- main loop

    # High-uptime software reboot: 24h-critical (always-on) cameras no
    # longer rely on the Witty Pi 24h_15m_Reboot schedule to keep uptime in
    # check — once uptime passes ~24.5h the agent reboots the OS itself,
    # inside the 01:00-04:59 local quiet window (duty-cycled devices are
    # asleep then; weekend-24/7 units lose ~2 min of night frames). The
    # UTC stamp is reported as sw_reboot_last so the dashboard shows the
    # boot as "high uptime reboot". uptime_stuck (48h) remains the alarm
    # for this mechanism failing.
    UPTIME_REBOOT_S = 24.5 * 3600
    REBOOT_HOURS = (1, 2, 3, 4)

    def maybe_uptime_reboot(self) -> None:
        try:
            up = float(open("/proc/uptime").read().split()[0])
        except Exception:
            return
        if up < self.UPTIME_REBOOT_S:
            return
        if time.localtime().tm_hour not in self.REBOOT_HOURS:
            return
        if time.time() - getattr(self, "_uptime_reboot_try", 0) < 1800:
            return  # don't spam attempts if reboot is failing
        self._uptime_reboot_try = time.time()
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        tmp = self.data_dir / "sw_reboot_last.tmp"
        tmp.write_text(stamp)
        tmp.rename(self.data_dir / "sw_reboot_last")
        log.info("high-uptime reboot: %.1fh up - rebooting", up / 3600)
        subprocess.Popen("sleep 5; sudo -n reboot 2>/dev/null || reboot",
                         shell=True, start_new_session=True)

    def cycle(self) -> None:
        self.heater_enforce()
        self.spool_report(self.collect())
        self.drain()
        self.maybe_speedtest()
        self.maybe_uptime_reboot()
        self.run_commands()

    def run(self) -> None:
        log.info("agent starting: device=%s server=%s interval=%ss",
                 self.device_id, self.server, self.interval)
        # Boot/restart: the heater starts off; the first poll (moments from
        # now) turns it back on if the server still wants it.
        if self._heater_read().get("on"):
            self._gpio_write(self.heater_pin, 0)
            self._heater_write({"on": False, "until": 0, "reason": "agent restart"})
        while True:
            started = time.monotonic()
            try:
                self.cycle()
            except Exception:
                log.exception("cycle failed")
            # Sleep to the next cycle, checking the heater lease on the way so
            # an expired lease switches off within HEATER_CHECK_S.
            deadline = max(started + self.interval, time.monotonic() + 5)
            while (left := deadline - time.monotonic()) > 0:
                time.sleep(min(HEATER_CHECK_S, left))
                try:
                    self.heater_enforce()
                except Exception:
                    log.exception("heater lease check failed")


def main() -> None:
    ap = argparse.ArgumentParser(description="iovision management agent")
    ap.add_argument("-c", "--config", default="/etc/iovision/config.yaml", type=Path)
    ap.add_argument("--once", action="store_true", help="one cycle then exit")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    agent = Agent(args.config)
    agent.cycle() if args.once else agent.run()


if __name__ == "__main__":
    sys.exit(main())
