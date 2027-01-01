#!/usr/bin/env python3
"""Tests for the staged agent-budget. Uses an isolated state folder, a fake nvidia-smi and a fake
memory-pressure file, so it never touches the real claims or the GPU. It briefly holds about 1.5 GB
of memory. Run: tests/run.py budget (or run this file directly)"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

TOOL = str(support.home() / ".local" / "bin" / "agent-budget")
WORK = Path(tempfile.mkdtemp(prefix="agent-budget-test-"))
CLAIMS = WORK / "agent-claims"
PSI = WORK / "psi"
APPS = WORK / "fake-apps"
COUNT = WORK / "fake-count"
FAKE = WORK / "fake-nvidia-smi"
FAKE.write_text("""#!/bin/sh
echo x >> "$FAKE_COUNT"
case "$1" in
  --query-compute-apps*) cat "$FAKE_APPS" ;;
  --query-gpu*) echo "0, 24576, 600, 23976" ;;
esac
""")
FAKE.chmod(0o755)
# The booking sums below need room on the host too: what is really free is a fixture (decision: jobs-in-a-measured-pool).
MEMINFO = WORK / "meminfo"
MEMINFO.write_text("MemTotal: 67108864 kB\nMemAvailable: 62914560 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
# No pool here: a systemd-run that refuses, so every job runs the old way after one line (the pool has its own suite).
BLOCKED = WORK / "systemd-run"
BLOCKED.write_text("#!/bin/sh\necho x >> \"$FAKE_COUNT.sdrun\"\nexit 1\n")
BLOCKED.chmod(0o755)
SLICE = WORK / "agentjobs.slice"
SLICE.write_text("[Slice]\n")
(WORK / "cgroup").mkdir()
# This script checks v4.1.5's behaviour, which is measure mode, set explicitly (decision: a-wall-per-job).
(WORK / "config").mkdir()
(WORK / "config" / "mode").write_text("measure\n")
GOOD_PSI = "some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
PSI.write_text(GOOD_PSI)
APPS.write_text("")
# No notice of a test reaches a screen, and no lookup reaches the pane the suite was started from (S6).
ENV = dict(os.environ, AGENT_BUDGET_NOTIFY="true", TMUX="", TMUX_PANE="", AGENT_BUDGET_HOME=str(WORK), AGENT_BUDGET_NVSMI=str(FAKE), AGENT_BUDGET_PSI=str(PSI),
           AGENT_BUDGET_IGNORE=str(WORK / "no-ignore"), FAKE_APPS=str(APPS), FAKE_COUNT=str(COUNT),
           AGENT_BUDGET_MEMINFO=str(MEMINFO), AGENT_BUDGET_SYSTEMD_RUN=str(BLOCKED), AGENT_BUDGET_SLICE_FILE=str(SLICE),
           AGENT_BUDGET_CGROUP_ROOT=str(WORK / "cgroup"), AGENT_BUDGET_SYSTEMCTL="false",
           AGENT_BUDGET_CONFIG=str(WORK / "config"))
results, procs = [], []


def tool(*args):
    return subprocess.run([TOOL, *args], env=ENV, capture_output=True, text=True, timeout=120)


def start(*args):
    p = subprocess.Popen([TOOL, *args], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    procs.append(p)
    return p


def claim_files():
    return sorted(CLAIMS.glob("*.claim")) if CLAIMS.is_dir() else []


def wait_for(cond, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return False


def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"   <- {detail}"))


def child_of(pid):
    r = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True)
    return int(r.stdout.split()[0]) if r.stdout.split() else None


def drop_gpu_cache():
    try:
        os.remove(CLAIMS / ".gpu-cache.json")
    except OSError:
        pass


def stop_all():
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()


try:
    r = tool()
    if "Jobs counted: none" not in r.stdout:
        print("SKIP: other jobs are running right now, so exact numbers cannot be asserted:\n" + r.stdout)
        sys.exit(0)
    check("1 idle status is OK, exit 0", r.returncode == 0 and "verdict: OK" in r.stdout, r.stdout)

    r = tool("run", "--agent", "t", "--ram", "1", "--threads", "3", "--what", "envtest", "--",
             "sh", "-c", "echo $OMP_NUM_THREADS $AGENT_BUDGET_VRAM_FRACTION $AGENT_BUDGET_RAM_GB; exit 7")
    check("2 run passes the job's exit code through", r.returncode == 7, f"rc={r.returncode} {r.stderr}")
    check("2 run sets thread and budget variables", r.stdout.strip() == "3 0.0000 1", r.stdout)
    check("2 run removes its claim when the job ends", claim_files() == [], str(claim_files()))

    r = tool("run", "--agent", "t", "--ram", "1", "--threads", "1", "--", "no-such-program-xyz")
    check("2b unknown command: exit 127, claim removed", r.returncode == 127 and claim_files() == [], f"{r.returncode} {claim_files()}")

    # one running job with a big claim: visible to others, and later jobs must fit what is left
    big = start("run", "--agent", "alpha", "--ram", "15", "--threads", "4", "--what", "bigjob", "--", "sleep", "40")
    check("3 claim file appears", wait_for(lambda: len(claim_files()) == 1), str(claim_files()))
    r = tool()
    check("3 status lists the claim with its planned size", "[claim]" in r.stdout and "asked RAM 15, booked 15" in r.stdout and "alpha" in r.stdout, r.stdout)
    check("3 left RAM is about 5 GB", "  5.0 GB" in r.stdout or "  4.9 GB" in r.stdout, r.stdout)
    r = tool("check", "--ram", "6", "--threads", "2")
    check("3 check refuses a job that does not fit (exit 3)", r.returncode == 3 and "only" in r.stdout, f"{r.returncode} {r.stdout}")
    r = tool("check", "--ram", "4", "--threads", "2")
    check("3 check accepts a job that fits (exit 0)", r.returncode == 0, f"{r.returncode} {r.stdout}")
    r = tool("run", "--agent", "beta", "--ram", "12", "--threads", "2", "--", "sleep", "1")
    check("3 run refuses to start a job that does not fit", r.returncode == 3 and "NOT started" in r.stderr and len(claim_files()) == 1, f"{r.returncode} {r.stderr}")
    big.terminate()
    big.wait(timeout=10)
    check("3 claim removed after the job is stopped by SIGTERM", claim_files() == [], str(claim_files()))

    # 2026-12-09: a claim names the tmux pane (and server) the job was started from, so an agent pair counts only
    # its own panes' jobs and two pairs in one folder are never asked about each other's jobs
    paned = subprocess.Popen([TOOL, "run", "--agent", "gamma", "--ram", "1", "--threads", "1", "--", "sleep", "20"],
                             env=dict(ENV, TMUX="/tmp/tmux-test/workspace,123,0", TMUX_PANE="%42"),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    procs.append(paned)
    check("3c claim appears", wait_for(lambda: len(claim_files()) == 1), str(claim_files()))
    data = json.loads(claim_files()[0].read_text()) if claim_files() else {}
    check("3c claim records the pane and the tmux server", (data.get("pane"), data.get("tmux")) == ("%42", "/tmp/tmux-test/workspace"), str(data))
    paned.terminate()
    paned.wait(timeout=10)

    # two starts at the same moment: only one may win
    a = start("run", "--agent", "a", "--ram", "12", "--threads", "2", "--", "sleep", "6")
    b = start("run", "--agent", "b", "--ram", "12", "--threads", "2", "--", "sleep", "6")
    ra, rb = a.wait(timeout=30), b.wait(timeout=30)
    check("4 two simultaneous starts of 12 GB: exactly one is refused", sorted([ra, rb]) == [0, 3], f"{ra} {rb}")

    # wrapper killed with SIGKILL: the claim is stale, ignored, and prune removes it
    k = start("run", "--agent", "k", "--ram", "2", "--threads", "1", "--", "sleep", "30")
    wait_for(lambda: len(claim_files()) == 1 and child_of(k.pid))
    kid = child_of(k.pid)
    os.kill(k.pid, signal.SIGKILL)
    k.wait(timeout=10)
    r = tool("status", "--quick")
    check("5 a claim of a dead job is reported stale and not counted", "Stale claims" in r.stdout and "[claim]" not in r.stdout, r.stdout)
    r = tool("prune")
    check("5 prune removes stale claims", "removed 1" in r.stdout and claim_files() == [], r.stdout)
    if kid:
        os.kill(kid, signal.SIGTERM)

    # memory pressure
    PSI.write_text("some avg10=9.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")
    r = tool("status", "--quick")
    check("6 high memory pressure: STOP, exit 2", r.returncode == 2 and "STOP: memory pressure" in r.stdout, f"{r.returncode} {r.stdout}")
    r = tool("run", "--agent", "t", "--ram", "1", "--threads", "1", "--", "true")
    check("6 run refuses to start while pressure is high", r.returncode == 3 and "memory pressure" in r.stderr, f"{r.returncode} {r.stderr}")
    PSI.write_text("some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=2.50 avg60=0.00 avg300=0.00 total=0\n")
    r = tool("status", "--quick")
    check("6 full-stall pressure also STOPs", r.returncode == 2, f"{r.returncode}")
    PSI.write_text(GOOD_PSI)

    # a job that uses more than it claimed
    over = start("run", "--agent", "o", "--ram", "0.2", "--threads", "1", "--what", "greedy", "--",
                 "python3", "-c", "import time; b = bytearray(b'\\x01') * (1500 * 1024 * 1024); time.sleep(12)")
    time.sleep(3)
    r = tool("status")
    check("7 a job above its claim: CAUTION, exit 1, named", r.returncode == 1 and "past its claim of 0.2 GB and its buffer" in r.stdout, f"{r.returncode} {r.stdout}")
    check("7 its real use is counted (about 1.4+ GB, not the 0.2 claimed)", any(f"RAM {x}" in r.stdout for x in ("1.4", "1.5", "1.6")), r.stdout)
    over.terminate()
    over.wait(timeout=10)

    # a heavy program started WITHOUT agent-budget is still seen
    raw = subprocess.Popen(["python3", "-c", "import time; b = bytearray(b'\\x01') * (1000 * 1024 * 1024); time.sleep(10)"])
    procs.append(raw)
    time.sleep(2.5)
    r = tool("status")
    check("8 an unclaimed heavy program is counted as a live job", "[live ]" in r.stdout and "no claim" in r.stdout, r.stdout)
    raw.terminate()
    raw.wait(timeout=10)

    # GPU accounting from a fake nvidia-smi
    g = start("run", "--agent", "g", "--ram", "1", "--vram", "2", "--threads", "1", "--what", "gpujob", "--", "sleep", "40")
    wait_for(lambda: len(claim_files()) == 1 and child_of(g.pid))
    kid = child_of(g.pid)
    APPS.write_text(f"{kid}, 8192\n99999, 14000\n")
    drop_gpu_cache()
    r = tool("status", "--quick")
    check("9 GPU memory of the claimed job's own process is attributed to it", "VRAM 8.0" in r.stdout, r.stdout)
    check("9 a GPU program that is not mine is counted too", "GPU program, not mine" in r.stdout, r.stdout)
    check("9 jobs over the VRAM budget: STOP", r.returncode == 2 and "VRAM" in r.stdout and "over the 20 GB budget" in r.stdout, f"{r.returncode} {r.stdout}")
    APPS.write_text("99999, 12000\n")
    drop_gpu_cache()
    r = tool("check", "--ram", "1", "--vram", "6", "--threads", "1")
    check("9 check --vram 6 fits when ~6.3 GB are left", r.returncode == 0, f"{r.returncode} {r.stdout}")
    r = tool("check", "--ram", "1", "--vram", "7", "--threads", "1")
    check("9 check --vram 7 is refused", r.returncode == 3, f"{r.returncode} {r.stdout}")
    g.terminate()
    g.wait(timeout=10)
    APPS.write_text("")

    # nvidia-smi is not polled: a second status within 15 s reuses the cache
    drop_gpu_cache()
    COUNT.write_text("")
    tool("status", "--quick")
    tool("status", "--quick")
    tool("check", "--ram", "1", "--threads", "1")
    calls = len(COUNT.read_text().split())
    check("10 nvidia-smi is called only twice (one status), later calls use the cache", calls == 2, f"calls={calls}")

    # claim / release for a program that already runs
    sl = subprocess.Popen(["sleep", "30"])
    procs.append(sl)
    r = tool("claim", "--pid", str(sl.pid), "--agent", "ollama", "--ram", "3", "--threads", "1", "--what", "preloaded")
    r2 = tool("status", "--quick")
    check("11 claim for a running pid is counted", r.returncode == 0 and "claimed RAM 3.0" in r2.stdout, f"{r.stdout} {r2.stdout}")
    r = tool("release", str(sl.pid))
    check("11 release removes it", "removed 1" in r.stdout and claim_files() == [], r.stdout)
    sl.terminate()
    sl.wait(timeout=10)
    r = tool("claim", "--pid", "999999", "--ram", "1", "--threads", "1")
    check("11 claim for a dead pid is refused", r.returncode == 1, str(r.returncode))
finally:
    stop_all()
    shutil.rmtree(WORK, ignore_errors=True)

print(f"\n{sum(results)} of {len(results)} checks passed")
sys.exit(0 if all(results) else 1)
