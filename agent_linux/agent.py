#linux_agent.py
import socket
import platform
import os
import re
import requests
import hashlib
import psutil
import subprocess
import time
import logging
import json
import gzip

# ================= CONFIG =================
SERVER_URL      = "http://10.20.0.206:3000/agent/report"
VERSION_URL     = "http://10.20.0.206:3000/agent/version"
DEFAULT_SLEEP_TIME = 60  # fallback (seconds)
current_sleep_time = DEFAULT_SLEEP_TIME
running = True
# =========================================

LOG_FILE = "/var/log/agent_logs.txt"

# Ensure directory exists
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


# ---------------- OS DETECTION ----------------
def get_distro_family():
    """
    Detects whether we're on a Debian/Ubuntu or RHEL/CentOS/Rocky/Fedora system.
    Returns 'rpm' or 'deb'.
    """
    try:
        with open("/etc/os-release") as f:
            content = f.read().lower()
        if any(x in content for x in ("rhel", "centos", "rocky", "fedora", "almalinux", "oracle")):
            return "rpm"
        if any(x in content for x in ("ubuntu", "debian")):
            return "deb"
    except Exception:
        pass
    # Fallback: check for package manager binaries
    if os.path.exists("/usr/bin/dnf") or os.path.exists("/usr/bin/yum"):
        return "rpm"
    if os.path.exists("/usr/bin/apt"):
        return "deb"
    return "rpm"  # default to rpm (this script's new focus)


DISTRO_FAMILY = get_distro_family()


# ---------------- OS ARCH ----------------
def get_os_arch():
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "64-bit"
    elif machine in ("i386", "i686"):
        return "32-bit"
    elif machine.startswith("aarch64") or machine.startswith("arm64"):
        return "64-bit ARM"
    elif machine.startswith("arm"):
        return "32-bit ARM"
    return machine or "Unknown"


# ---------------- HW INFO ----------------
def get_hw_info():
    """Fetches RAM and Primary Disk information"""
    try:
        ram_gb = f"{round(psutil.virtual_memory().total / (1024**3))} GB"
        disk_usage = psutil.disk_usage("/")
        disk_gb = f"{round(disk_usage.total / (1024**3))} GB"
        return ram_gb, disk_gb
    except Exception as e:
        logging.error(f"HW Info Error: {e}")
        return "Unknown", "Unknown"


# ---------------- BIOS / SERIAL ----------------
def get_bios_serial():
    """
    Tries multiple sources for a machine serial number on Linux.
    Requires root (or sudo) for DMI access.
    """
    sources = [
        ["dmidecode", "-s", "system-serial-number"],
        ["dmidecode", "-s", "baseboard-serial-number"],
    ]
    for cmd in sources:
        try:
            result = subprocess.run(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                universal_newlines=True, timeout=5
            )
            serial = result.stdout.strip()
            if serial and serial.lower() not in ("", "not specified", "to be filled by o.e.m."):
                return serial
        except Exception:
            pass

    # Fallback: /sys/class/dmi/id/product_serial (may need root)
    try:
        with open("/sys/class/dmi/id/product_serial") as f:
            serial = f.read().strip()
            if serial and serial.lower() not in ("", "not specified"):
                return serial
    except Exception:
        pass

    # Last resort: machine-id (always available, unique per install)
    try:
        with open("/etc/machine-id") as f:
            return f.read().strip()
    except Exception:
        pass

    return "Unknown"


# ---------------- DISK INFO ----------------
def get_disk_info():
    """
    C: = root partition (/)
    D: = /export/home if it exists, then /home, otherwise 0
    """
    disks = {"root": {}, "extra": {}}

    try:
        usage = psutil.disk_usage("/")
        disks["root"]["used_gb"] = round(usage.used / (1024**3))
        disks["root"]["total_gb"] = round(usage.total / (1024**3))
    except Exception as e:
        logging.error("Root disk usage error: {}".format(e))
        disks["root"]["used_gb"] = 0
        disks["root"]["total_gb"] = 0

    d_found = False
    for mount in ["/export/home", "/home"]:
        try:
            usage = psutil.disk_usage(mount)
            root_dev = psutil.disk_partitions()
            root_device = next(
                (p.device for p in root_dev if p.mountpoint == "/"), None
            )
            mount_device = next(
                (p.device for p in root_dev if p.mountpoint == mount), None
            )
            if mount_device and mount_device == root_device:
                continue
            disks["extra"]["used_gb"] = round(usage.used / (1024**3))
            disks["extra"]["total_gb"] = round(usage.total / (1024**3))
            logging.info("D: mapped to {}".format(mount))
            d_found = True
            break
        except Exception:
            continue

    if not d_found:
        disks["extra"]["used_gb"] = 0
        disks["extra"]["total_gb"] = 0

    return disks


# ================================================================
#  CPU INFO
# ================================================================

def get_cpu_info():
    """
    Linux equivalent of Win32_Processor. Reads /proc/cpuinfo for the model
    name and combines it with psutil core/thread/frequency data.
    """
    cpus = []
    try:
        model_name = ""
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.lower().startswith(("model name", "hardware", "cpu model")):
                        model_name = line.split(":", 1)[1].strip()
                        break
        except Exception as e:
            logging.warning(f"[CPU] /proc/cpuinfo read failed: {e}")

        physical_cores = psutil.cpu_count(logical=False) or 0
        logical_cores  = psutil.cpu_count(logical=True) or 0

        max_speed_mhz = None
        try:
            freq = psutil.cpu_freq()
            if freq and freq.max:
                max_speed_mhz = round(freq.max)
        except Exception:
            pass

        manufacturer = "Unknown"
        lname = model_name.lower()
        if "intel" in lname:
            manufacturer = "Intel"
        elif "amd" in lname:
            manufacturer = "AMD"
        elif "arm" in lname or "aarch64" in platform.machine().lower():
            manufacturer = "ARM"

        cpus.append({
            "name":          model_name or "Unknown",
            "cores":         physical_cores,
            "threads":       logical_cores,
            "max_speed_mhz": max_speed_mhz,
            "socket":        "N/A",
            "manufacturer":  manufacturer
        })
        logging.info(f"[CPU] Found CPU: {model_name or 'Unknown'} ({physical_cores}c/{logical_cores}t)")
    except Exception as e:
        logging.warning(f"[CPU] Failed: {e}")
    return cpus


# ================================================================
#  NETWORK INFO
# ================================================================

def get_network_info():
    interfaces = []
    try:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()

        for iface_name, addr_list in addrs.items():
            if iface_name.lower() in ("lo", "loopback"):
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
            if not mac or mac == "00:00:00:00:00:00":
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


# ================================================================
#  GPU INFO
# ================================================================

def get_gpu_info():
    """
    Linux equivalent of Win32_VideoController, parsed from `lspci`.
    Driver version / VRAM / resolution aren't reliably exposed without
    vendor-specific tools (nvidia-smi, etc.), so those fields best-effort.
    """
    gpus = []
    try:
        result = subprocess.run(
            ["lspci", "-mm"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=10
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                if "VGA" in line or "3D controller" in line or "Display controller" in line:
                    fields = re.findall(r'"([^"]*)"', line)
                    # lspci -mm quoted fields are typically:
                    # slot, class, vendor, device, [subvendor, subdevice, revision]
                    name = fields[3] if len(fields) >= 4 else (fields[-1] if fields else line.strip())
                    gpus.append({
                        "name":           name,
                        "driver_version": "Unknown",
                        "ram_mb":         0,
                        "resolution":     "Unknown",
                        "status":         "OK"
                    })

        # Best-effort NVIDIA enrichment if nvidia-smi is present
        try:
            nv = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                 "--format=csv,noheader,nounits"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                universal_newlines=True, timeout=10
            )
            if nv.returncode == 0:
                for line in nv.stdout.strip().splitlines():
                    parts = [p.strip() for p in line.split(",")]
                    if len(parts) >= 3:
                        nv_name, drv, mem = parts[0], parts[1], parts[2]
                        for g in gpus:
                            if nv_name.lower() in g["name"].lower() or g["name"].lower() in nv_name.lower():
                                g["driver_version"] = drv
                                try:
                                    g["ram_mb"] = int(float(mem))
                                except Exception:
                                    pass
        except FileNotFoundError:
            pass
        except Exception as e:
            logging.warning(f"[GPU] nvidia-smi enrichment failed: {e}")

        logging.info(f"[GPU] Found {len(gpus)} GPU(s)")
    except FileNotFoundError:
        logging.warning("[GPU] lspci not found")
    except Exception as e:
        logging.warning(f"[GPU] Failed: {e}")
    return gpus


# ================================================================
#  ALL DISKS WITH PARTITIONS
# ================================================================

def get_all_disks():
    """
    Linux equivalent of Win32_DiskDrive + Win32_DiskPartition, using lsblk's
    JSON output to walk physical disks -> partitions -> mountpoints.
    """
    disks = []
    try:
        result = subprocess.run(
            ["lsblk", "-J", "-b", "-o", "NAME,TYPE,MODEL,SERIAL,SIZE,MOUNTPOINT,FSTYPE,LABEL"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=15
        )
        if result.returncode == 0:
            data = json.loads(result.stdout or "{}")
            for dev in data.get("blockdevices", []):
                if dev.get("type") != "disk":
                    continue

                disk_entry = {
                    "model":      (dev.get("model") or "Unknown").strip(),
                    "serial":     (dev.get("serial") or "Unknown").strip(),
                    "size_gb":    round(int(dev.get("size") or 0) / (1024**3)),
                    "partitions": []
                }

                for child in (dev.get("children") or []):
                    part = {
                        "letter":   "/dev/" + child.get("name", ""),
                        "label":    child.get("label") or "",
                        "fs":       child.get("fstype") or "",
                        "total_gb": round(int(child.get("size") or 0) / (1024**3)),
                        "used_gb":  0,
                        "free_gb":  0,
                        "percent":  0
                    }
                    mountpoint = child.get("mountpoint")
                    if mountpoint:
                        try:
                            usage = psutil.disk_usage(mountpoint)
                            part["used_gb"] = round(usage.used / (1024**3))
                            part["free_gb"] = round(usage.free / (1024**3))
                            part["percent"] = usage.percent
                        except Exception:
                            pass
                    disk_entry["partitions"].append(part)

                disks.append(disk_entry)

        logging.info(f"[DISK] Found {len(disks)} physical disk(s)")
    except FileNotFoundError:
        logging.warning("[DISK] lsblk not found")
    except Exception as e:
        logging.warning(f"[DISK] Failed: {e}")
    return disks


# ================================================================
#  DISK ENCRYPTION STATUS (BitLocker equivalent -> LUKS)
# ================================================================

def get_encryption_info():
    """
    Linux equivalent of BitLocker status. Walks lsblk looking for
    crypto_LUKS filesystem types and reports whether the mapped device
    is currently unlocked (active) via cryptsetup.
    Expected values mirror the Windows status strings for consistency:
      "Unprotected (Off)"
      "Protected (On / Encrypted)"
      "Protected (On / Encrypted, Unlocked)"
    """
    encryption_info = {}
    try:
        result = subprocess.run(
            ["lsblk", "-J", "-o", "NAME,TYPE,FSTYPE,MOUNTPOINT"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=15
        )
        if result.returncode == 0:
            data = json.loads(result.stdout or "{}")

            def walk(devices):
                for dev in devices:
                    name       = dev.get("name")
                    fstype     = (dev.get("fstype") or "").lower()
                    mountpoint = dev.get("mountpoint")

                    if fstype == "crypto_luks":
                        status = "Protected (On / Encrypted)"
                        try:
                            status_result = subprocess.run(
                                ["cryptsetup", "status", name],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True, timeout=5
                            )
                            if status_result.returncode == 0 and "is active" in status_result.stdout.lower():
                                status = "Protected (On / Encrypted, Unlocked)"
                        except FileNotFoundError:
                            pass
                        except Exception:
                            pass
                        encryption_info["/dev/" + name] = status
                    elif mountpoint:
                        encryption_info[mountpoint] = "Unprotected (Off)"

                    if dev.get("children"):
                        walk(dev["children"])

            walk(data.get("blockdevices", []))

        logging.info(f"[ENCRYPTION] Found {len(encryption_info)} entries")
    except FileNotFoundError:
        logging.warning("[ENCRYPTION] lsblk not found")
    except Exception as e:
        logging.warning(f"[ENCRYPTION] Failed: {e}")
    return encryption_info


# ================================================================
#  LOGGED IN USERS
# ================================================================

def get_logged_in_users():
    """
    Linux equivalent of the Windows whoami/query-user logic. Uses
    psutil.users() (backed by utmp) supplemented by `who` for anything
    psutil might miss.
    """
    users = []
    hostname = socket.gethostname().upper()

    try:
        for u in psutil.users():
            users.append({
                "username": u.name,
                "domain":   hostname,
                "type":     "local"
            })
        logging.info(f"[USERS] psutil found {len(users)} session(s)")
    except Exception as e:
        logging.warning(f"[USERS] psutil.users failed: {e}")

    try:
        result = subprocess.run(
            ["who"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=5
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                parts = line.split()
                if not parts:
                    continue
                uname = parts[0]
                if not any(u["username"] == uname for u in users):
                    users.append({
                        "username": uname,
                        "domain":   hostname,
                        "type":     "local"
                    })
    except FileNotFoundError:
        pass
    except Exception as e:
        logging.warning(f"[USERS] who failed: {e}")

    logging.info(f"[USERS] Final: {users}")
    return users


# ================================================================
#  RPM-BASED SOFTWARE COLLECTION (RHEL / CentOS / Rocky / Fedora)
# ================================================================

# System/base RPM name prefixes to filter out
SYSTEM_RPM_PREFIXES = (
    "kernel", "glibc", "systemd", "dbus", "grub2", "plymouth",
    "dracut", "selinux", "policycoreutils", "linux-firmware",
    "microcode", "firmware", "udev",
)

# Vendor strings that indicate a Red Hat / distro base package (skip these)
SYSTEM_RPM_VENDORS = (
    "red hat", "centos", "rocky enterprise", "almalinux", "fedora project",
    "oracle", "scientific linux",
)


def get_dnf_history_packages():
    """
    Reads `dnf history list` and then `dnf history info <id>` to reconstruct
    packages that were explicitly installed by the user (not pulled in as deps).
    This is the closest RPM equivalent to apt history.log.

    Requires dnf (RHEL 8+, Rocky 8+, Fedora). Falls back gracefully on RHEL 7/yum.
    """
    packages = {}

    # --- Step 1: Get history transaction IDs ---
    try:
        result = subprocess.run(
            ["dnf", "history", "list", "--no-auto-update"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=30
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())
    except FileNotFoundError:
        logging.warning("dnf not found, skipping dnf history")
        return []
    except Exception as e:
        logging.warning("dnf history list failed: {}".format(e))
        return []

    transaction_ids = []
    for line in result.stdout.splitlines():
        # Lines look like: "    12 | ... | Install | ..."
        m = re.match(r'^\s*(\d+)\s*\|', line)
        if m:
            transaction_ids.append(m.group(1))

    if not transaction_ids:
        logging.warning("dnf history: no transactions found")
        return []

    # --- Step 2: Parse each transaction for user-installed packages ---
    for tid in transaction_ids:
        try:
            detail = subprocess.run(
                ["dnf", "history", "info", tid],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                universal_newlines=True, timeout=15
            )
            if detail.returncode != 0:
                continue

            in_install_block = False
            for line in detail.stdout.splitlines():
                line_stripped = line.strip()

                # Section headers
                if line_stripped.lower().startswith("install"):
                    in_install_block = True
                    continue
                elif re.match(r'^(Upgrade|Remove|Downgrade|Reinstall|Obsolete)', line_stripped, re.I):
                    in_install_block = False
                    continue

                if not in_install_block:
                    continue

                # Skip dependency lines (marked with 'D' or '<auto>' or indented differently)
                # dnf history info format: "    <name>-<ver>.<arch>  [Install/Dep-Install]"
                if "dep-install" in line.lower() or "<auto>" in line.lower():
                    continue

                # Parse package name + version
                # Format varies: "    packagename-version-release.arch"
                m = re.match(r'^\s+([\w.+-]+)-([\w.~^]+(?:-[\w.]+)?)\.([\w]+)\s*', line)
                if m:
                    name, version, arch = m.group(1), m.group(2), m.group(3)
                    if arch in ("src",):  # skip source RPMs
                        continue
                    packages[name] = version

        except Exception as e:
            logging.warning("dnf history info {} failed: {}".format(tid, e))
            continue

    # --- Step 3: Filter system packages ---
    result_list = []
    for name, version in packages.items():
        if any(name.startswith(p) for p in SYSTEM_RPM_PREFIXES):
            continue
        result_list.append({
            "name": name,
            "version": version,
            "publisher": "dnf",
        })

    logging.info("dnf history: {} user-installed packages".format(len(result_list)))
    print("dnf history: {} user-installed packages".format(len(result_list)))
    return result_list


def get_rpm_userinstalled_packages():
    """
    Queries the RPM database directly for all installed packages,
    then filters to non-system packages by vendor string.
    This works on RHEL 7/8/9, CentOS, Rocky, Fedora  anything with rpm.

    Used as a fallback or supplement to dnf history.
    """
    packages = []
    try:
        result = subprocess.run(
            [
                "rpm", "-qa",
                "--queryformat",
                "%{NAME}\t%{VERSION}-%{RELEASE}\t%{VENDOR}\t%{INSTALLTIME}\n"
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=30
        )
        if result.returncode != 0:
            logging.warning("rpm -qa failed: {}".format(result.stderr.strip()))
            return []

        for line in result.stdout.strip().splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            name, version, vendor = parts[0], parts[1], parts[2]

            # Skip if vendor looks like a base distro vendor
            vendor_lower = vendor.lower()
            if any(v in vendor_lower for v in SYSTEM_RPM_VENDORS):
                continue

            # Skip obvious system package names
            if any(name.startswith(p) for p in SYSTEM_RPM_PREFIXES):
                continue

            # Skip library packages
            if name.startswith("lib") and not name.startswith("lib32"):
                continue

            packages.append({
                "name": name,
                "version": version,
                "publisher": vendor[:50] if vendor else "rpm",
            })

    except FileNotFoundError:
        logging.warning("rpm command not found")
    except Exception as e:
        logging.warning("rpm -qa error: {}".format(e))

    logging.info("rpm db: {} third-party packages".format(len(packages)))
    print("rpm db: {} third-party packages".format(len(packages)))
    return packages


def get_yum_history_packages():
    """
    For RHEL 7 / CentOS 7 systems that use yum instead of dnf.
    Parses `yum history list` and `yum history info <id>`.
    """
    packages = {}

    try:
        result = subprocess.run(
            ["yum", "history", "list"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=30
        )
        if result.returncode != 0:
            return []
    except FileNotFoundError:
        return []
    except Exception as e:
        logging.warning("yum history list failed: {}".format(e))
        return []

    transaction_ids = []
    for line in result.stdout.splitlines():
        m = re.match(r'^\s*(\d+)\s*\|', line)
        if m:
            transaction_ids.append(m.group(1))

    for tid in transaction_ids[:50]:  # cap at 50 to avoid excessive runtime
        try:
            detail = subprocess.run(
                ["yum", "history", "info", tid],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                universal_newlines=True, timeout=15
            )
            if detail.returncode != 0:
                continue

            for line in detail.stdout.splitlines():
                if "Install" not in line:
                    continue
                if "Dep-Install" in line or "auto" in line.lower():
                    continue
                m = re.search(r'([\w.+-]+)-([\w.~]+(?:-[\w.]+)?)\.([\w_]+)', line)
                if m:
                    name, version = m.group(1), m.group(2)
                    if any(name.startswith(p) for p in SYSTEM_RPM_PREFIXES):
                        continue
                    packages[name] = version
        except Exception as e:
            logging.warning("yum history info {} failed: {}".format(tid, e))

    result_list = [
        {"name": n, "version": v, "publisher": "yum"}
        for n, v in packages.items()
    ]
    logging.info("yum history: {} packages".format(len(result_list)))
    print("yum history: {} packages".format(len(result_list)))
    return result_list


# ================================================================
#  DEB-BASED SOFTWARE COLLECTION (Ubuntu / Debian)  kept intact
# ================================================================

SYSTEM_PKG_PREFIXES = (
    "linux-", "initramfs", "grub", "plymouth", "udev",
    "systemd", "dbus", "libc-", "libstdc", "gcc-",
)

SYSTEM_SNAPS = {
    "core", "core18", "core20", "core22", "core24",
    "bare", "snapd", "gtk-common-themes",
    "gnome-3-28-1804", "gnome-3-34-1804",
    "gnome-3-38-2004", "gnome-42-2204"
}


def get_apt_history_packages():
    import glob
    installed = {}
    removed = set()
    log_files = sorted(glob.glob("/var/log/apt/history.log*"))
    for log_path in log_files:
        try:
            if log_path.endswith(".gz"):
                opener = lambda p: gzip.open(p, "rt", errors="replace")
            else:
                opener = lambda p: open(p, "r", errors="replace")
            with opener(log_path) as f:
                content = f.read()
            for block in content.split("\n\n"):
                for line in block.splitlines():
                    if line.startswith("Install:"):
                        pkgs = line[len("Install:"):].strip()
                        for match in re.finditer(r'([\w.+-]+)(?::\w+)?\s+\(([^)]+)\)', pkgs):
                            name, ver = match.group(1), match.group(2)
                            if "automatic" in ver:
                                continue
                            installed[name] = ver.split(",")[0].strip()
                            removed.discard(name)
                    elif line.startswith("Remove:") or line.startswith("Purge:"):
                        pkgs = line.split(":", 1)[1].strip()
                        for match in re.finditer(r'([\w.+-]+)(?::\w+)?', pkgs):
                            name = match.group(1)
                            installed.pop(name, None)
                            removed.add(name)
        except Exception as e:
            logging.warning("apt history parse error {}: {}".format(log_path, e))

    packages = []
    for name, ver in installed.items():
        if any(name.startswith(p) for p in SYSTEM_PKG_PREFIXES):
            continue
        packages.append({"name": name, "version": ver, "publisher": "apt"})
    logging.info("apt history: {} user-installed packages".format(len(packages)))
    return packages


def get_dpkg_manual_packages():
    import glob
    dpkg_installed = {}
    log_files = sorted(glob.glob("/var/log/dpkg.log*"))
    for log_path in log_files:
        try:
            if log_path.endswith(".gz"):
                f = gzip.open(log_path, "rt", errors="replace")
            else:
                f = open(log_path, "r", errors="replace")
            with f:
                for line in f:
                    parts = line.strip().split()
                    if len(parts) < 5:
                        continue
                    action = parts[2]
                    name = parts[3].split(":")[0]
                    if action == "install":
                        dpkg_installed[name] = parts[5] if len(parts) > 5 else None
                    elif action in ("remove", "purge"):
                        dpkg_installed.pop(name, None)
        except Exception as e:
            logging.warning("dpkg log parse error {}: {}".format(log_path, e))

    packages = []
    for name, version in dpkg_installed.items():
        if any(name.startswith(p) for p in SYSTEM_PKG_PREFIXES):
            continue
        if name.startswith("lib") and not name.startswith("lib32"):
            continue
        packages.append({"name": name, "version": version, "publisher": "dpkg (manual .deb)"})
    return packages


def get_flatpak_packages():
    packages = []
    try:
        result = subprocess.run(
            ["flatpak", "list", "--app", "--columns=name,version,origin"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=15
        )
        if result.returncode == 0:
            for line in result.stdout.strip().splitlines():
                parts = line.split("\t")
                if not parts[0].strip():
                    continue
                packages.append({
                    "name": parts[0].strip() + " (flatpak)",
                    "version": parts[1].strip() if len(parts) > 1 else None,
                    "publisher": parts[2].strip()[:50] if len(parts) > 2 else None,
                })
    except FileNotFoundError:
        pass
    except Exception as e:
        logging.warning("flatpak list failed: {}".format(e))
    return packages


def get_snap_packages():
    packages = []
    try:
        result = subprocess.run(
            ["snap", "list"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, timeout=15
        )
        if result.returncode == 0:
            for line in result.stdout.strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) < 2:
                    continue
                snap_name = parts[0]
                if snap_name in SYSTEM_SNAPS:
                    continue
                packages.append({
                    "name": snap_name + " (snap)",
                    "version": parts[1],
                    "publisher": parts[4] if len(parts) > 4 else None,
                })
    except FileNotFoundError:
        pass
    except Exception as e:
        logging.warning("snap list failed: {}".format(e))
    return packages


# ================================================================
#  UNIFIED SOFTWARE COLLECTION (dispatches by distro family)
# ================================================================

def get_installed_software():
    """
    Returns a clean user-installed software list.
    Automatically dispatches to the right package manager based on distro.

    RPM (RHEL/CentOS/Rocky/Fedora):
      1. dnf history   explicit user installs (RHEL 8+)
      2. yum history   explicit user installs (RHEL 7 fallback)
      3. rpm -qa       third-party vendor packages (supplement)
      4. Flatpak apps
      5. Snap apps (if snapd is installed)

    DEB (Ubuntu/Debian):
      1. apt history.log
      2. dpkg manual .deb installs
      3. Flatpak
      4. Snap
    """
    packages = []

    if DISTRO_FAMILY == "rpm":
        logging.info("Distro family: RPM (RHEL/CentOS/Rocky/Fedora)")
        print("Distro family: RPM")

        # Try dnf first (RHEL 8+, Rocky, Fedora)
        dnf_pkgs = get_dnf_history_packages()
        if dnf_pkgs:
            packages += dnf_pkgs
        else:
            # Fallback to yum (RHEL 7 / CentOS 7)
            yum_pkgs = get_yum_history_packages()
            packages += yum_pkgs

        # Always supplement with rpm vendor filter (catches .rpm files installed manually)
        rpm_pkgs = get_rpm_userinstalled_packages()
        # Merge  avoid duplicates with what we already have
        existing_names = {p["name"].lower() for p in packages}
        for pkg in rpm_pkgs:
            if pkg["name"].lower() not in existing_names:
                packages.append(pkg)
                existing_names.add(pkg["name"].lower())

    else:
        logging.info("Distro family: DEB (Ubuntu/Debian)")
        print("Distro family: DEB")

        apt_pkgs = get_apt_history_packages()
        if apt_pkgs:
            packages += apt_pkgs
        else:
            logging.warning("apt history empty, falling back to apt-mark showmanual")
            try:
                manual_result = subprocess.run(
                    ["apt-mark", "showmanual"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    universal_newlines=True, timeout=30
                )
                if manual_result.returncode == 0:
                    manual_names = set(
                        n.strip() for n in manual_result.stdout.splitlines() if n.strip()
                    )
                    if manual_names:
                        query_result = subprocess.run(
                            ["dpkg-query", "-W", "-f=${Package}\t${Version}\t${Maintainer}\n"]
                            + sorted(manual_names),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            universal_newlines=True, timeout=30
                        )
                        for line in query_result.stdout.strip().splitlines():
                            parts = line.split("\t")
                            name = parts[0].strip() if parts else ""
                            if not name:
                                continue
                            publisher = parts[2].strip() if len(parts) > 2 else ""
                            if any(s in publisher.lower() for s in (
                                "ubuntu", "debian", "canonical", "launchpad"
                            )):
                                continue
                            if any(name.startswith(p) for p in SYSTEM_PKG_PREFIXES):
                                continue
                            packages.append({
                                "name": name,
                                "version": parts[1].strip() if len(parts) > 1 else None,
                                "publisher": publisher[:50] or "apt",
                            })
            except Exception as e:
                logging.warning("apt-mark fallback failed: {}".format(e))

        packages += get_dpkg_manual_packages()

    # These work on both distro families
    packages += get_flatpak_packages()
    packages += get_snap_packages()

    print("Total user software found: {}".format(len(packages)))
    logging.info("Total user software found: {}".format(len(packages)))
    return packages


# ================================================================
#  SHARED UTILITIES
# ================================================================

def sanitize_software(sw):
    if not sw.get("name") or sw.get("name").strip() == "":
        return None
    version = sw.get("version") or None
    publisher = sw.get("publisher") or None
    software_hash = hashlib.md5((sw["name"] + (version or "")).encode()).hexdigest()
    return {
        "name": sw["name"],
        "version": version,
        "publisher": publisher,
        "hash": software_hash
    }


def get_real_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    try:
        for iface, addrs in psutil.net_if_addrs().items():
            if iface == "lo":
                continue
            for addr in addrs:
                if addr.family == socket.AF_INET:
                    if not addr.address.startswith("127."):
                        return addr.address
    except Exception:
        pass
    return "Unknown"


# ---------------- MAIN REPORT FUNCTION ----------------
def send_report():
    hostname = socket.gethostname()
    ip = get_real_ip()

    try:
        os_name = ""
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    os_name = line.split("=", 1)[1].strip().strip('"')
                    break
        if not os_name:
            os_name = f"{platform.system()} {platform.release()}"
    except Exception:
        os_name = f"{platform.system()} {platform.release()}"

    full_os_info = "{} ({})".format(os_name, get_os_arch())[:100]
    print("OS string: '{}' ({} chars)".format(full_os_info, len(full_os_info)))

    ram, disk       = get_hw_info()
    disk_info       = get_disk_info()
    bios_serial     = get_bios_serial()
    cpu_info        = get_cpu_info()
    network_info    = get_network_info()
    gpu_info        = get_gpu_info()
    all_disks       = get_all_disks()
    encryption_info = get_encryption_info()
    logged_users    = get_logged_in_users()

    software_list = get_installed_software()
    if not isinstance(software_list, list):
        software_list = []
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

    for sw in software_list:
        if sw.get("publisher") and len(sw["publisher"]) > 50:
            sw["publisher"] = sw["publisher"][:50]

    payload = {
        "machine_uuid":    hostname,
        "hostname":        hostname,
        "ip":              ip,
        "os":              full_os_info,
        "ram":             ram,
        "disk":            disk,
        "disk_serial":     bios_serial,
        "c_used_gb":       disk_info["root"]["used_gb"],
        "c_total_gb":      disk_info["root"]["total_gb"],
        "d_used_gb":       disk_info["extra"]["used_gb"],
        "d_total_gb":      disk_info["extra"]["total_gb"],
        "software":        software_list,
        "logged_in_users": logged_users,
        "network_info":    network_info,
        "all_disks":       all_disks,
        "cpu_info":        cpu_info,
        "gpu_info":        gpu_info,
        "bitlocker_info":  encryption_info
    }

    try:
        json_bytes = json.dumps(payload).encode("utf-8")
        compressed = gzip.compress(json_bytes)

        size_kb_raw = len(json_bytes) / 1024
        size_kb_gz  = len(compressed) / 1024
        logging.info(f"Payload: {size_kb_raw:.1f} KB raw ? {size_kb_gz:.1f} KB gzipped ({len(software_list)} packages)")
        print(f"Payload: {size_kb_raw:.1f} KB raw ? {size_kb_gz:.1f} KB gzipped ({len(software_list)} packages)")

        headers = {
            "Content-Type": "application/json",
            "Content-Encoding": "gzip"
        }
        r = requests.post(SERVER_URL, data=compressed, headers=headers, timeout=30)
        if r.status_code == 200:
            print(f"? Report sent. Next run in {current_sleep_time} seconds")
            logging.info(f"Report sent successfully. Status: {r.status_code}")
        else:
            print(f"? Server returned {r.status_code}: {r.text}")
            logging.error(f"Server error {r.status_code}: {r.text}")
    except Exception as e:
        print("? Report error:", e)
        logging.error(f"Report send failed: {e}")


# ---------------- LOOP ----------------
def agent_loop():
    global current_sleep_time

    try:
        r = requests.get(VERSION_URL, timeout=5)
        r.raise_for_status()
        data = r.json()
        if "check_interval" in data:
            current_sleep_time = int(data["check_interval"])
        logging.info(f"Version check OK, interval={current_sleep_time}")
    except Exception:
        current_sleep_time = DEFAULT_SLEEP_TIME
        logging.warning("Version check failed, using default interval", exc_info=True)

    while running:
        send_report()
        time.sleep(current_sleep_time)


# ---------------- START ----------------
if __name__ == "__main__":
    agent_loop()
