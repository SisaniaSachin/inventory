#windows agent.py
import socket
import platform
import os
import requests
import hashlib
import psutil
import wmi
import time
import logging
import subprocess
import winreg
import win32com.client
import string

# ================= CONFIG =================
SERVER_URL      = "http://10.20.0.206:3000/agent/report"
VERSION_URL     = "http://10.20.0.206:3000/agent/version"
DEFAULT_SLEEP_TIME = 60
current_sleep_time = DEFAULT_SLEEP_TIME
running = True
# ==========================================

LOG_FILE = r"C:\do_not_touch_system\agent_logs.txt"
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# ================= MACHINE UUID (COM Description) =================
def get_com_description():

    # Method 1: LanmanServer Registry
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
            logging.info(f"[DESC] Method 1: {desc.strip()}")
            return desc.strip()
    except Exception as e:
        logging.warning(f"[DESC] Method 1 failed: {e}")

    # Method 2: WMI Win32_OperatingSystem
    try:
        c = wmi.WMI()
        desc = c.Win32_OperatingSystem()[0].Description
        if desc and desc.strip():
            logging.info(f"[DESC] Method 2: {desc.strip()}")
            return desc.strip()
    except Exception as e:
        logging.warning(f"[DESC] Method 2 failed: {e}")

    # Fallback: write hostname to registry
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
        logging.info(f"[DESC] Fallback: wrote hostname to registry: {hostname}")
    except Exception as e:
        logging.warning(f"[DESC] Registry write failed: {e}")

    return hostname


# ================= OS ARCH =================
def get_os_arch():
    arch  = os.environ.get("PROCESSOR_ARCHITECTURE", "").lower()
    wow64 = os.environ.get("PROCESSOR_ARCHITEW6432", "").lower()
    if wow64 == "amd64" or arch == "amd64":
        return "64-bit"
    elif arch == "x86":
        return "32-bit"
    return "Unknown"


# ================= RAM + PRIMARY DISK =================
def get_hw_info():
    try:
        ram_gb  = f"{round(psutil.virtual_memory().total / (1024**3))} GB"
        disk_gb = f"{round(psutil.disk_usage('C:\\').total / (1024**3))} GB"
        return ram_gb, disk_gb
    except Exception as e:
        logging.warning(f"[HW] get_hw_info failed: {e}")
        return "Unknown", "Unknown"


# ================= BIOS SERIAL =================
def get_bios_serial():
    try:
        c    = wmi.WMI()
        bios = c.Win32_BIOS()[0]
        return bios.SerialNumber.strip()
    except Exception as e:
        logging.warning(f"[HW] BIOS serial failed: {e}")
        return "Unknown"


# ================= C: D: DISK USAGE =================
def get_disk_info():
    disks = {"C": {}, "D": {}}
    for letter in ["C", "D"]:
        try:
            usage = psutil.disk_usage(f"{letter}:\\")
            disks[letter]["used_gb"]  = round(usage.used  / (1024**3))
            disks[letter]["total_gb"] = round(usage.total / (1024**3))
        except Exception:
            disks[letter]["used_gb"]  = 0
            disks[letter]["total_gb"] = 0
    return disks


# ================= CPU INFO =================
def get_cpu_info():
    cpus = []
    try:
        c = wmi.WMI()
        for cpu in c.Win32_Processor():
            cpus.append({
                "name":          (cpu.Name              or '').strip(),
                "cores":         cpu.NumberOfCores,
                "threads":       cpu.NumberOfLogicalProcessors,
                "max_speed_mhz": cpu.MaxClockSpeed,
                "socket":        (cpu.SocketDesignation or '').strip(),
                "manufacturer":  (cpu.Manufacturer      or '').strip()
            })
        logging.info(f"[CPU] Found {len(cpus)} CPU(s)")
    except Exception as e:
        logging.warning(f"[CPU] Failed: {e}")
    return cpus


# ================= NETWORK INFO =================
def get_network_info():
    interfaces = []
    try:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()

        for iface_name, addr_list in addrs.items():
            # Skip loopback
            if iface_name.lower() in ['loopback', 'lo']:
                continue

            mac  = None
            ipv4 = None
            ipv6 = None

            for addr in addr_list:
                if addr.family == psutil.AF_LINK:
                    mac = addr.address
                elif addr.family == socket.AF_INET:
                    ipv4 = addr.address
                elif addr.family == socket.AF_INET6:
                    ipv6 = addr.address

            # Skip if no valid MAC
            if not mac or mac == '00:00:00:00:00:00':
                continue

            is_up = stats[iface_name].isup if iface_name in stats else False

            interfaces.append({
                "name":  iface_name,
                "mac":   mac,
                "ipv4":  ipv4,
                "ipv6":  ipv6,
                "is_up": is_up
            })

        logging.info(f"[NET] Found {len(interfaces)} interface(s)")
    except Exception as e:
        logging.warning(f"[NET] Failed: {e}")
    return interfaces
# ================= graphic card =================
def get_gpu_info():
    gpus = []
    try:
        c = wmi.WMI()
        for gpu in c.Win32_VideoController():
            gpus.append({
                "name":         (gpu.Name or '').strip(),
                "driver_version": (gpu.DriverVersion or '').strip(),
                "ram_mb":       round(int(gpu.AdapterRAM or 0) / (1024**2)),
                "resolution":   f"{gpu.CurrentHorizontalResolution or 0}x{gpu.CurrentVerticalResolution or 0}",
                "status":       (gpu.Status or '').strip()
            })
    except Exception as e:
        logging.warning(f"[GPU] Failed: {e}")
    return gpus
# ================= ALL DISKS WITH PARTITIONS =================
def get_all_disks():
    disks = []
    try:
        c = wmi.WMI()

        physical_disks = {}
        for disk in c.Win32_DiskDrive():
            physical_disks[disk.Index] = {
                "model":      (disk.Model        or '').strip(),
                "serial":     (disk.SerialNumber or '').strip(),
                "size_gb":    round(int(disk.Size or 0) / (1024**3)) if disk.Size else 0,
                "partitions": []
            }

        for partition in c.Win32_DiskPartition():
            disk_index = partition.DiskIndex
            if disk_index not in physical_disks:
                continue

            for logical in partition.associators("Win32_LogicalDiskToPartition"):
                try:
                    usage = psutil.disk_usage(logical.DeviceID + "\\")
                    physical_disks[disk_index]["partitions"].append({
                        "letter":   logical.DeviceID,
                        "label":    logical.VolumeName  or '',
                        "fs":       logical.FileSystem   or '',
                        "total_gb": round(usage.total   / (1024**3)),
                        "used_gb":  round(usage.used    / (1024**3)),
                        "free_gb":  round(usage.free    / (1024**3)),
                        "percent":  usage.percent
                    })
                except Exception:
                    pass

        disks = list(physical_disks.values())
        logging.info(f"[DISK] Found {len(disks)} physical disk(s)")

    except Exception as e:
        logging.warning(f"[DISK] Failed: {e}")
    return disks


# ================= BITLOCKER STATUS =================
def get_available_drives():
    """Returns a list of available drive letters."""
    drives = []
    for letter in string.ascii_uppercase:
        drive = f"{letter}:\\"
        if os.path.exists(drive):
            drives.append(f"{letter}:")
    return drives


def get_bitlocker_status(drive_letter):
    """
    Returns the BitLocker protection state of a drive without admin rights.
    Expected Outputs:
      0 = Unprotected
      1 = Protected (Fully Encrypted)
      2 = Suspended (Protection Off)
      3, 4, 5 = Encryption/Decryption in progress or locked
    """
    # Standardize drive path format for the shell namespace
    drive_path = f"{drive_letter.upper().strip(':')}:\\"

    try:
        # Initialize Windows Shell Application COM object
        shell  = win32com.client.Dispatch("Shell.Application")
        folder = shell.NameSpace(drive_path)

        if folder is None:
            return f"Error: Drive {drive_letter} not found or inaccessible."

        # Get the volume property code for BitLocker Protection
        # Maps to the System.Volume.BitLockerProtection canonical property
        status_code = folder.Self.ExtendedProperty("System.Volume.BitLockerProtection")

        # Interpret the integer status code returned by Windows
        status_map = {
            0: "Unprotected (Off)",
            1: "Protected (On / Encrypted)",
            2: "Suspended",
            3: "On (Locked)",
            4: "Encryption In Progress",
            5: "Decryption In Progress"
        }

        return status_map.get(status_code, f"Unknown Code ({status_code})")

    except Exception as e:
        logging.warning(f"[BITLOCKER] {drive_letter} failed: {e}")
        return f"Failed to retrieve status: {str(e)}"


def get_bitlocker_info():
    """Collects BitLocker status for all available drives as a dict."""
    bitlocker_info = {}
    try:
        for drive in get_available_drives():
            bitlocker_info[drive] = get_bitlocker_status(drive)
        logging.info(f"[BITLOCKER] Found {len(bitlocker_info)} drive(s)")
    except Exception as e:
        logging.warning(f"[BITLOCKER] Failed: {e}")
    return bitlocker_info


# ================= LOGGED IN USERS =================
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
    users   = []
    hostname = socket.gethostname().upper()

    # Method 1: whoami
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
            "domain":   domain.upper(),
            "type":     classify_user(name, domain.upper(), hostname)
        })
        logging.info(f"[USERS] whoami: {domain}\\{name}")

    except Exception as e:
        logging.warning(f"[USERS] whoami failed: {e}")

    # Method 2: query user (catches RDP sessions)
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
            if uname and not any(u["username"].lower() == uname for u in users):
                users.append({
                    "username": uname,
                    "domain":   "Unknown",
                    "type":     "unknown"
                })
                logging.info(f"[USERS] query user extra: {uname}")

    except Exception as e:
        logging.warning(f"[USERS] query user failed: {e}")

    logging.info(f"[USERS] Final: {users}")
    return users


# ================= SOFTWARE INSTALL DATE =================
def get_install_date_powershell(name):
    ps_command = f"""
$paths = @(
  'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',
  'HKLM:\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*'
)
$apps = Get-ItemProperty $paths | Where-Object {{ $_.DisplayName -like '*{name}*' }}
if ($apps.InstallDate) {{ $apps.InstallDate }}
"""
    try:
        result = subprocess.check_output(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_command],
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW
        ).decode().strip()

        if result:
            # Handle multiple dates (e.g. "\r\n" joined) — take first only
            result = result.replace('\r\n', '\n').replace('\r', '\n')
            parts  = [p.strip() for p in result.split('\n') if p.strip()]
            return parts[0][:50] if parts else None

    except Exception:
        pass
    return None


# ================= SOFTWARE SANITIZE =================
def sanitize_software(sw):
    if not sw.get("name") or sw.get("name").strip() == "":
        return None

    version      = sw.get("version")   or None
    publisher    = sw.get("publisher") or None
    install_date = get_install_date_powershell(sw["name"])

    software_hash = hashlib.md5((sw["name"] + (version or "")).encode()).hexdigest()

    return {
        "name":         sw["name"],
        "version":      version,
        "publisher":    publisher,
        "install_date": install_date,
        "hash":         software_hash
    }


# ================= MAIN REPORT =================
def send_report():
    from windows_tools.installed_software import get_installed_software

    hostname     = socket.gethostname()
    ip           = socket.gethostbyname(hostname)
    full_os_info = f"{platform.system()} {platform.release()} ({get_os_arch()}) build {platform.version()}"

    ram, disk    = get_hw_info()
    disk_info    = get_disk_info()
    bios_serial  = get_bios_serial()
    logged_users = get_logged_in_users()
    network_info = get_network_info()
    all_disks    = get_all_disks()
    cpu_info     = get_cpu_info()
    gpu_info     = get_gpu_info()
    bitlocker_info = get_bitlocker_info()

    software_list = get_installed_software()
    software_list = [
        s for s in (sanitize_software(s) for s in software_list) if s
    ]

    # Deduplicate
    unique_software = {}
    for sw in software_list:
        key = sw["name"].strip().lower()
        if key not in unique_software:
            unique_software[key] = sw
    software_list = list(unique_software.values())

    payload = {
        "machine_uuid":    get_com_description(),
        "hostname":        hostname,
        "ip":              ip,
        "os":              full_os_info,
        "ram":             ram,
        "disk":            disk,
        "disk_serial":     bios_serial,
        "c_used_gb":       disk_info["C"]["used_gb"],
        "c_total_gb":      disk_info["C"]["total_gb"],
        "d_used_gb":       disk_info["D"]["used_gb"],
        "d_total_gb":      disk_info["D"]["total_gb"],
        "software":        software_list,
        "logged_in_users": logged_users,
        "network_info":    network_info,
        "all_disks":       all_disks,
        "cpu_info":        cpu_info,
        "gpu_info":        gpu_info,
        "bitlocker_info":  bitlocker_info
    }

    try:
        r = requests.post(SERVER_URL, json=payload, timeout=30)
        logging.info(f"[REPORT] Sent OK — next in {current_sleep_time}s")
        print(f"✔ Report sent. Next run in {current_sleep_time} seconds")
    except Exception as e:
        logging.error(f"[REPORT] Failed: {e}")
        print("❌ Report error:", e)


# ================= AGENT LOOP =================
def agent_loop():
    global current_sleep_time

    try:
        r = requests.get(VERSION_URL, timeout=5)
        r.raise_for_status()
        data = r.json()

        if "check_interval" in data:
            current_sleep_time = int(data["check_interval"])

        logging.info(f"[INIT] Version check OK, interval={current_sleep_time}s")

    except Exception as e:
        current_sleep_time = DEFAULT_SLEEP_TIME
        logging.warning(f"[INIT] Version check failed, using default interval: {e}")

    while running:
        send_report()
        time.sleep(current_sleep_time)


# ================= START =================
if __name__ == "__main__":
    agent_loop()
