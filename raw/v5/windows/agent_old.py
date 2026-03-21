import socket
import platform
import os
import requests
import hashlib
import psutil
import wmi
import time
from windows_tools.installed_software import get_installed_software
import logging

# ================= CONFIG =================
SERVER_URL = "http://192.168.4.56:3000/agent/report"
VERSION_URL = "http://192.168.4.56:3000/agent/version"
DEFAULT_SLEEP_TIME = 60  # fallback (seconds)
current_sleep_time = DEFAULT_SLEEP_TIME
running = True
# =========================================

LOG_FILE = r"C:\do_not_touch_system\agent_logs.txt"

# Ensure directory exists
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
# ---------------- uuid ----------------

import winreg
import wmi
import socket
import logging

def get_com_description():
    
    # ── Method 1: LanmanServer Registry ──────────────────────────────────
    try:
        reg = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters",
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        )
        desc, _ = winreg.QueryValueEx(reg, "srvcomment")
        winreg.CloseKey(reg)

        if desc and desc.strip():
            logging.info(f"[DESC] ✅ Method 1: {desc.strip()}")
            return desc.strip()

    except Exception as e:
        logging.warning(f"[DESC] ❌ Method 1 failed: {e}")

    # ── Method 2: WMI Win32_OperatingSystem ──────────────────────────────
    try:
        c = wmi.WMI()
        desc = c.Win32_OperatingSystem()[0].Description
        if desc and desc.strip():
            logging.info(f"[DESC] ✅ Method 2: {desc.strip()}")
            return desc.strip()

    except Exception as e:
        logging.warning(f"[DESC] ❌ Method 2 failed: {e}")

    # ── Fallback: write hostname into registry as description ─────────────
    hostname = socket.gethostname()
    try:
        reg = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters",
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
        )
        winreg.SetValueEx(reg, "srvcomment", 0, winreg.REG_SZ, hostname)
        winreg.CloseKey(reg)
        logging.info(f"[DESC] ✅ Fallback: wrote hostname to registry: {hostname}")

    except Exception as e:
        logging.warning(f"[DESC] ❌ Registry write failed: {e}")

    return hostname  # always returns something


# ---------------- OS ARCH ----------------
def get_os_arch():
    arch = os.environ.get("PROCESSOR_ARCHITECTURE", "").lower()
    wow64 = os.environ.get("PROCESSOR_ARCHITEW6432", "").lower()
    if wow64 == "amd64" or arch == "amd64":
        return "64-bit"
    elif arch == "x86":
        return "32-bit"
    return "Unknown"


# ---------------- HW INFO ----------------
def get_hw_info():
    """Fetches RAM and Primary Disk information"""
    try:
        # Get Total RAM and convert to GB string
        ram_gb = f"{round(psutil.virtual_memory().total / (1024**3))} GB"
        
        # Get Total Disk Capacity of C: drive and convert to GB string
        # Using 'C:\\' specifically for Windows environments
        disk_usage = psutil.disk_usage('C:\\')
        disk_gb = f"{round(disk_usage.total / (1024**3))} GB"
        
        return ram_gb, disk_gb
    except Exception as e:
        print(f"HW Info Error: {e}")
        return "Unknown", "Unknown"


def get_bios_serial():
    try:
        c = wmi.WMI()
        bios = c.Win32_BIOS()[0]
        return bios.SerialNumber.strip()
    except Exception as e:
        print("BIOS Serial Error:", e)
        return "Unknown"


def get_disk_info():
    disks = {"C": {}, "D": {}}
    for letter in ["C", "D"]:
        try:
            usage = psutil.disk_usage(f"{letter}:\\")
            disks[letter]["used_gb"] = round(usage.used / (1024**3))
            disks[letter]["total_gb"] = round(usage.total / (1024**3))
        except Exception:
            disks[letter]["used_gb"] = 0
            disks[letter]["total_gb"] = 0
    return disks

import subprocess
# ---------------- SOFTWARE DATE ----------------
def get_install_date_powershell(name):

    ps_command = f"""
$paths = @(
'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',
'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*'
)

$apps = Get-ItemProperty $paths | Where-Object {{ $_.DisplayName -like '*{name}*' }}

if ($apps.InstallDate) {{
    $apps.InstallDate
}}
"""

    try:
        result = subprocess.check_output(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command],
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW   # ✅ hides PowerShell window
        ).decode().strip()

        if result:
            return result

    except:
        pass

    return None
# ---------------- SOFTWARE ----------------
def sanitize_software(sw):
    if not sw.get("name") or sw.get("name").strip() == "":
        return None

    version = sw.get("version") or None
    publisher = sw.get("publisher") or None
    install_date = get_install_date_powershell(sw["name"])  # ✅ Add this

    software_hash = hashlib.md5((sw["name"] + (version or "")).encode()).hexdigest()

    return {
        "name": sw["name"],
        "version": version,
        "publisher": publisher,
        "install_date": install_date,  # ✅ Add this
        "hash": software_hash
    }
# ---------------- logged in user ------------------
def classify_user(username, domain, hostname):
    if domain == "AZUREAD":
        return "entra_id"
    if "@" in username:
        return "entra_id"
    if domain == hostname:
        return "local"
    if domain and domain != hostname:
        return "domain"
    return "unknown"


def get_logged_in_users():
    users = []
    hostname = socket.gethostname().upper()

    # ── Method 1: whoami ───────────────────────────────────────
    try:
        out = subprocess.check_output(
            ["whoami"],
            creationflags=subprocess.CREATE_NO_WINDOW
        ).decode(errors="ignore").strip()

        if "\\" in out:
            domain, name = out.split("\\", 1)
        else:
            domain, name = hostname, out

        users.append({
            "username": name,
            "domain": domain.upper(),
            "type": classify_user(name, domain.upper(), hostname)
        })
        logging.info(f"[USERS] whoami: {domain}\\{name}")

    except Exception as e:
        logging.warning(f"[USERS] whoami failed: {e}")

    # ── Method 2: query user (RDP sessions) ────────────────────
    try:
        out = subprocess.check_output(
            ["query", "user"],
            creationflags=subprocess.CREATE_NO_WINDOW
        ).decode(errors="ignore").strip()

        for line in out.splitlines()[1:]:
            parts = line.split()
            if not parts:
                continue
            uname = parts[0].lstrip(">").strip().lower()
            if not any(u["username"].lower() == uname for u in users):
                users.append({
                    "username": uname,
                    "domain": "Unknown",
                    "type": "unknown"
                })
                logging.info(f"[USERS] query user extra: {uname}")

    except Exception as e:
        logging.warning(f"[USERS] query user failed: {e}")

    logging.info(f"[USERS] Final: {users}")
    return users
# ---------------- MAIN REPORT FUNCTION ----------------
def send_report():
    hostname = socket.gethostname()
    ip = socket.gethostbyname(hostname)
    full_os_info = f"{platform.system()} {platform.release()} ({get_os_arch()}) build {platform.version()}"

    ram, disk = get_hw_info()
    disk_info = get_disk_info()
    bios_serial = get_bios_serial()
    logged_users = get_logged_in_users()
    
    software_list = get_installed_software()
    software_list = [
        s for s in (sanitize_software(s) for s in software_list) if s
    ]

    # Deduplicate software
    unique_software = {}
    for sw in software_list:
        key = (sw["name"].strip().lower())
        if key not in unique_software:
            unique_software[key] = sw

    software_list = list(unique_software.values())

    payload = {
        "machine_uuid":get_com_description(),
        "hostname": hostname,
        "ip": ip,
        "os": full_os_info,
        "ram": ram,
        "disk": disk,
        "disk_serial": bios_serial,
        "c_used_gb": disk_info["C"]["used_gb"],
        "c_total_gb": disk_info["C"]["total_gb"],
        "d_used_gb": disk_info["D"]["used_gb"],
        "d_total_gb": disk_info["D"]["total_gb"],
        "software": software_list,
        "logged_in_users": logged_users 
    }

    try:
        r = requests.post(SERVER_URL, json=payload, timeout=30)
        logging.info(f"[REPORT] Sent OK, next in {current_sleep_time}s")
        print(f"✔ Report sent. Next run in {current_sleep_time} seconds")
    except Exception as e:
        print("❌ Report error:", e)


# ---------------- LOOP ----------------
#def agent_loop():
#    global current_sleep_time
#    r = requests.get(VERSION_URL, timeout=5)
#    data = r.json()

#    if "check_interval" in data:
#        current_sleep_time = int(data["check_interval"])
#    while running:
#        send_report()
#        time.sleep(current_sleep_time)

def agent_loop():
    global current_sleep_time

    # Safe version check
    try:
        r = requests.get(VERSION_URL, timeout=5)
        r.raise_for_status()
        data = r.json()

        if "check_interval" in data:
            current_sleep_time = int(data["check_interval"])

        logging.info(f"Version check OK, interval={current_sleep_time}")
    except Exception as e:
        current_sleep_time = DEFAULT_SLEEP_TIME
        logging.warning("Version check failed, using default interval", exc_info=True)

    while running:
        send_report()
        time.sleep(current_sleep_time)



# ---------------- START ----------------
if __name__ == "__main__":
    agent_loop()
