import requests
import os
import subprocess
import time
import threading
import sys
import socket
import platform
import ctypes
import pystray
from pystray import MenuItem as item
from PIL import Image
import logging
import psutil
import wmi
import tkinter as tk
from tkinter import messagebox


# ================= CONFIG =================
TARGET_DIR = "c:/do_not_touch_system"
AGENT_EXE = os.path.join(TARGET_DIR, "agent.exe")
LOCAL_VERSION_FILE = os.path.join(TARGET_DIR, "version.txt")
VERSION_URL = "http://192.168.4.56:3000/agent/version"

current_sleep_time = 60
running = True
# =========================================
LOG_FILE = r"C:\do_not_touch_system\agent_update_logs.txt"

# Ensure directory exists
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


# ---------- REQUIRED FOR PYINSTALLER ----------
def resource_path(relative_path):
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative_path)
    return relative_path
# ---------------------------------------------


def is_agent_running():
    try:
        output = subprocess.check_output(
            ['tasklist', '/FI', 'IMAGENAME eq agent.exe'],
            shell=True
        ).decode()
        return "agent.exe" in output
    except:
        return False


def run_update_cycle():
    global current_sleep_time

    if not os.path.exists(TARGET_DIR):
        os.makedirs(TARGET_DIR, exist_ok=True)

    local_ver = "0.0.0"
    if os.path.exists(LOCAL_VERSION_FILE):
        try:
            with open(LOCAL_VERSION_FILE, "r") as f:
                local_ver = f.read().strip()
        except:
            pass

    try:
        r = requests.get(VERSION_URL, timeout=5)
        data = r.json()

        if "check_interval" in data:
            current_sleep_time = int(data["check_interval"])-10

        remote_ver = data["version"]
        download_url = data["url"]

        if remote_ver != local_ver:
            subprocess.run(
                ["taskkill", "/f", "/im", "agent.exe"],
                capture_output=True
            )
            time.sleep(2)
            
            binary_resp = requests.get(download_url)
            with open(AGENT_EXE, "wb") as f:
                f.write(binary_resp.content)

            with open(LOCAL_VERSION_FILE, "w") as f:
                f.write(remote_ver)

    except Exception:
        logging.warning("Version check failed, using default interval", exc_info=True)
        pass

    if not is_agent_running() and os.path.exists(AGENT_EXE):
        subprocess.Popen([AGENT_EXE], shell=True)


def updater_loop():
    while running:
        run_update_cycle()
        time.sleep(current_sleep_time)


# ================= MACHINE DETAILS =================

def get_machine_details():
    c = wmi.WMI()

    hostname = socket.gethostname()

    serial = "Unknown"
    for bios in c.Win32_BIOS():
        serial = bios.SerialNumber.strip()

    ips = []
    for iface, addrs in psutil.net_if_addrs().items():
        for addr in addrs:
            if addr.family == socket.AF_INET and not addr.address.startswith("127."):
                ips.append(addr.address)

    cpu_name = platform.processor()
    cores = psutil.cpu_count(logical=False)
    threads = psutil.cpu_count(logical=True)

    ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 2)

    disk_info = []
    for disk in c.Win32_DiskDrive():
        size_gb = round(int(disk.Size) / (1024 ** 3), 2)
        disk_info.append(
            f"Model: {disk.Model}\n"
            f"Size: {size_gb} GB\n"
            f"Serial: {disk.SerialNumber.strip()}"
        )

    return f"""
Hostname:
{hostname}

System Serial Number:
{serial}

IP Addresses:
{chr(10).join(ips)}

CPU:
{cpu_name}
Cores: {cores}
Threads: {threads}

RAM:
{ram_gb} GB

DISKS:
{chr(10).join(disk_info)}
"""


def show_machine_details(icon=None, item=None):
    info = get_machine_details()

    root = tk.Tk()
    root.withdraw()
    messagebox.showinfo("Machine Details", info)
    root.destroy()


# ================= TRAY =================

def on_exit(icon, item):
    global running
    running = False
    icon.stop()
    subprocess.run(
                ["taskkill", "/f", "/im", "agent.exe"],
                capture_output=True
            )
    sys.exit(0)


def create_tray():
    image = Image.open(resource_path("agent.png"))

    menu = (
        item("Show Machine Details", show_machine_details),
        item("Exit", on_exit),
    )

    icon = pystray.Icon(
        "AgentUpdater",
        image,
        "Agent Updater Running",
        menu
    )

    # DOUBLE CLICK ACTION
    icon.on_activate = show_machine_details

    icon.run()


# ================= MAIN =================
 

if __name__ == "__main__":
    #create_tray()
    # --- SINGLE INSTANCE CHECK (MUTEX) ---
    # Change this string to something unique to your app
    app_id = "Global\\MyUniqueAgentUpdater_v1"
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, app_id)
    if ctypes.windll.kernel32.GetLastError() == 183: # ERROR_ALREADY_EXISTS
        #root = tk.Tk()
        #root.withdraw()
        #messagebox.showinfo("App Alert", "The application is already running.")
        #root.destroy()
        sys.exit(0)
    # -------------------------------------

    t = threading.Thread(target=updater_loop, daemon=True)
    t.start() 
    time.sleep(5)

    # ---- START TRAY (MAIN THREAD ONLY) ----
    create_tray()
    
#if __name__ == "__main__":
#    t = threading.Thread(target=updater_loop, daemon=True)
#    t.start()

#    create_tray()
