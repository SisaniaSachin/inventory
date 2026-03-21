import requests
import os
import subprocess
import time
import logging

# ================= CONFIG =================
TARGET_DIR         = "/opt/system-agent"
AGENT_SCRIPT       = os.path.join(TARGET_DIR, "agent.py")
PYTHON_BIN         = os.path.join(TARGET_DIR, "python3")
LOCAL_VERSION_FILE = os.path.join(TARGET_DIR, "version.txt")
VERSION_URL        = "http://192.168.4.56:3000/agent_linux/version"
DEFAULT_SLEEP_TIME = 60
# ==========================================

LOG_FILE = "/var/log/agent_updater.log"
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

current_sleep_time = DEFAULT_SLEEP_TIME


# ── Check if agent.py is currently running ──
def is_agent_running():
    """
    Checks if agent.py is running — but NOT agent_updater.py.
    Uses pgrep with exact full path match to avoid false positives.
    Equivalent of Windows: tasklist /FI 'IMAGENAME eq agent.exe'
    """
    try:
        result = subprocess.run(
            ["pgrep", "-f", AGENT_SCRIPT],   # matches full path: /opt/system-agent/agent.py
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        if result.returncode != 0:
            return False

        # Double-check: read /proc/<pid>/cmdline to confirm it's agent.py
        # and NOT agent_updater.py (both contain "agent")
        pids = result.stdout.decode().strip().splitlines()
        our_pid = str(os.getpid())

        for pid in pids:
            pid = pid.strip()
            if pid == our_pid:
                continue  # skip ourselves (the updater)
            try:
                cmdline_path = f"/proc/{pid}/cmdline"
                with open(cmdline_path, "rb") as f:
                    cmdline = f.read().decode(errors="replace").replace("\x00", " ").strip()
                # Exact match: cmdline must end with "agent.py"
                # Avoids matching "agent_updater.py" which contains "agent.py" as substring
                parts = cmdline.split()
                if parts and os.path.basename(parts[-1]) == "agent.py":
                    return True
            except Exception:
                continue

        return False

    except Exception as e:
        logging.warning(f"is_agent_running check failed: {e}")
        return False


# ── Kill the running agent.py process ──
def kill_agent():
    """
    Kills only the agent.py process — NOT agent_updater.py.
    Reads /proc/<pid>/cmdline to confirm before killing.
    Equivalent of Windows: taskkill /f /im agent.exe
    """
    try:
        result = subprocess.run(
            ["pgrep", "-f", AGENT_SCRIPT],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        if result.returncode != 0:
            logging.info("kill_agent: no agent.py process found.")
            return

        pids = result.stdout.decode().strip().splitlines()
        our_pid = str(os.getpid())
        killed = 0

        for pid in pids:
            pid = pid.strip()
            if pid == our_pid:
                continue  # never kill ourselves
            try:
                cmdline_path = f"/proc/{pid}/cmdline"
                with open(cmdline_path, "rb") as f:
                    cmdline = f.read().decode(errors="replace").replace("\x00", " ").strip()
                # Exact match: last argument must be agent.py
                # Avoids matching agent_updater.py which contains agent.py as substring
                parts = cmdline.split()
                if parts and os.path.basename(parts[-1]) == "agent.py":
                    os.kill(int(pid), 15)  # SIGTERM
                    killed += 1
                    logging.info(f"Sent SIGTERM to agent.py PID {pid}")
            except Exception as e:
                logging.warning(f"kill_agent: could not kill PID {pid}: {e}")

        time.sleep(2)  # Give it time to stop
        logging.info(f"kill_agent: killed {killed} agent.py process(es).")
        print(f"[updater] agent.py killed ({killed} process).")

    except Exception as e:
        logging.warning(f"kill_agent failed: {e}")


# ── Start agent.py as a background process ──
def start_agent():
    """
    Starts agent.py in background using our bundled Python.
    Equivalent of Windows: subprocess.Popen([AGENT_EXE], shell=True)
    """
    if not os.path.exists(AGENT_SCRIPT):
        logging.warning("agent.py missing — cannot start. Waiting for next download.")
        print("[updater] agent.py missing — waiting for next cycle.")
        return

    if not os.path.exists(PYTHON_BIN):
        logging.error(f"Python binary not found at {PYTHON_BIN}")
        print(f"[updater] ERROR: Python not found at {PYTHON_BIN}")
        return

    try:
        subprocess.Popen(
            [PYTHON_BIN, AGENT_SCRIPT],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True   # detach from updater process (like shell=True on Windows)
        )
        logging.info("agent.py started.")
        print("[updater] agent.py started.")
    except Exception as e:
        logging.error(f"Failed to start agent.py: {e}")
        print(f"[updater] Failed to start agent.py: {e}")


# ── Main update + watchdog cycle ──
def run_update_cycle():
    global current_sleep_time

    # Ensure install dir exists
    os.makedirs(TARGET_DIR, exist_ok=True)

    # 1. Read local version
    local_ver = "0.0.0"
    if os.path.exists(LOCAL_VERSION_FILE):
        try:
            with open(LOCAL_VERSION_FILE, "r") as f:
                local_ver = f.read().strip()
        except Exception:
            pass

    print(f"[updater] Local version: {local_ver}")
    logging.info(f"Local version: {local_ver}")

    # 2. Check server for latest version
    try:
        r = requests.get(VERSION_URL, timeout=5)
        r.raise_for_status()
        data = r.json()

        # Sync check interval from server
        if "check_interval" in data:
            current_sleep_time = int(data["check_interval"])
            print(f"[updater] Interval synced: {current_sleep_time}s")
            logging.info(f"Interval synced to {current_sleep_time}s")

        remote_ver   = data["version"]
        download_url = data["url"]

        # 3. If new version available → update
        if remote_ver != local_ver:
            print(f"[updater] Update found: {local_ver} → {remote_ver}")
            logging.info(f"Update found: {local_ver} → {remote_ver}")

            # Kill running agent to unlock the file
            if is_agent_running():
                kill_agent()

            # Download new agent.py
            print(f"[updater] Downloading from {download_url} ...")
            logging.info(f"Downloading agent from {download_url}")

            binary_resp = requests.get(download_url, timeout=30)
            binary_resp.raise_for_status()

            with open(AGENT_SCRIPT, "wb") as f:
                f.write(binary_resp.content)
            os.chmod(AGENT_SCRIPT, 0o755)

            # Save new version
            with open(LOCAL_VERSION_FILE, "w") as f:
                f.write(remote_ver)

            print(f"[updater] ✔ Update applied: {remote_ver}")
            logging.info(f"Update applied: {remote_ver}")

        else:
            print(f"[updater] Already up to date ({local_ver})")
            logging.info(f"Already up to date: {local_ver}")

    except Exception as e:
        print(f"[updater] Version check failed: {e}")
        logging.warning(f"Version check failed: {e}")

    # 4. Watchdog — ensure agent is always running
    if not is_agent_running():
        print("[updater] agent.py not running — starting it...")
        logging.info("agent.py not running — starting.")
        start_agent()
    else:
        print("[updater] agent.py is running ✔")


# ── Entry point ──
if __name__ == "__main__":
    print("🔄 system-agent updater started.")
    logging.info("agent_updater started.")

    while True:
        run_update_cycle()
        print(f"[updater] Next check in {current_sleep_time}s...")
        logging.info(f"Sleeping {current_sleep_time}s")
        time.sleep(current_sleep_time)
