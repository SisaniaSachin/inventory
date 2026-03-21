import requests
import os
import subprocess
import time

# Target Configuration
TARGET_DIR = "c:/do_not_touch_system"
AGENT_EXE = os.path.join(TARGET_DIR, "agent.exe")
LOCAL_VERSION_FILE = os.path.join(TARGET_DIR, "version.txt")
VERSION_URL = "http://127.0.0.1:3000/agent/version"

# Global interval state
current_sleep_time = 60 

def is_agent_running():
    try:
        output = subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq agent.exe'], shell=True).decode()
        return "agent.exe" in output
    except:
        return False

def run_update_cycle():
    global current_sleep_time
    
    if not os.path.exists(TARGET_DIR):
        os.makedirs(TARGET_DIR, exist_ok=True)

    # 1. Get Local Version
    local_ver = "0.0.0"
    if os.path.exists(LOCAL_VERSION_FILE):
        try:
            with open(LOCAL_VERSION_FILE, "r") as f:
                local_ver = f.read().strip()
        except: pass

    # 2. Check Server
    try:
        r = requests.get(VERSION_URL, timeout=5)
        data = r.json()
        
        # --- UPDATE INTERVAL ---
        if "check_interval" in data:
            current_sleep_time = int(data["check_interval"])
            print(f"Interval sync: {current_sleep_time}s")

        remote_ver = data['version']
        download_url = data['url']

        # --- UPDATE DOWNLOAD ---
        if remote_ver != local_ver:
            print(f"Update Found! {local_ver} -> {remote_ver}")
            
            # Kill agent to unlock file
            subprocess.run(["taskkill", "/f", "/im", "agent.exe"], capture_output=True)
            time.sleep(2)

            # Download - Using absolute URL if it starts with http, otherwise relative
            binary_resp = requests.get(download_url)
            with open(AGENT_EXE, "wb") as f:
                f.write(binary_resp.content)
            
            with open(LOCAL_VERSION_FILE, "w") as f:
                f.write(remote_ver)
            print("Update applied successfully.")

    except Exception as e:
        print(f"Sync failed: {e}")

    # 3. Ensure Agent is running
    if not is_agent_running():
        if os.path.exists(AGENT_EXE):
            print("Agent not running. Starting it now...")
            subprocess.Popen([AGENT_EXE], shell=True)
        else:
            print("Agent.exe missing - waiting for next cycle download.")

if __name__ == "__main__":
    print("🔄 Service Started. Press Ctrl+C to stop.")
    while True:
        run_update_cycle()
        print(f"Next check in {current_sleep_time} seconds...")
        time.sleep(current_sleep_time)
