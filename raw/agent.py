import socket
import platform
import os
import requests
import hashlib
import psutil  # New import for hardware details
from windows_tools.installed_software import get_installed_software

SERVER_URL = "http://127.0.0.1:3000/agent/report"

def get_os_arch():
    arch = os.environ.get("PROCESSOR_ARCHITECTURE", "").lower()
    wow64 = os.environ.get("PROCESSOR_ARCHITEW6432", "").lower()
    if wow64 == "amd64" or arch == "amd64":
        return "64-bit"
    elif arch == "x86":
        return "32-bit"
    else:
        return "Unknown"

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

# 1. Identity & OS Info
hostname = socket.gethostname()
ip = socket.gethostbyname(hostname)
full_os_info = f"{platform.system()} {platform.release()} ({get_os_arch()}) build {platform.version()}"

# 2. Hardware Info (NEW)
ram, disk = get_hw_info()

# 3. Software Collection
software_list = get_installed_software()
software_list = [s for s in (sanitize_software(s) for s in software_list) if s]

# Deduplicate software
unique_software = {}
for sw in software_list:
    key = (sw["name"].strip().lower())
    if key not in unique_software:
        unique_software[key] = sw

software_list = list(unique_software.values())

# 4. Prepare Updated Payload
payload = {
    "hostname": hostname,
    "ip": ip,
    "os": full_os_info,
    "ram": ram,    # New field
    "disk": disk,  # New field
    "software": software_list
}

# 5. Send to Server
try:
    r = requests.post(SERVER_URL, json=payload, timeout=30)
    print(f"Report Status: {r.status_code} | RAM: {ram} | Disk: {disk}")
except Exception as e:
    print("ERROR:", e)
