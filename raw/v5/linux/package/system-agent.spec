Name:           system-agent
Version:        1.0.0
Release:        1%{?dist}
Summary:        System Monitoring Agent
License:        Proprietary
URL:            http://192.168.4.56
BuildArch:      noarch

Requires:       gcc make wget tar openssl-devel bzip2-devel libffi-devel zlib-devel

%description
System Monitoring Agent that collects hostname, IP, OS, hardware specs,
and installed software inventory, then reports to the central asset
management server at 192.168.4.56.
Includes a self-contained Python 3.12 installation at /opt/system-agent/python3.

%prep

%build

# ================================================================
# %install — copy files into RPM buildroot
# ================================================================
%install
rm -rf %{buildroot}

install -d %{buildroot}/opt/system-agent
install -d %{buildroot}/etc/systemd/system

# Agent files
install -m 755 %{_sourcedir}/agent.py              %{buildroot}/opt/system-agent/agent.py
install -m 755 %{_sourcedir}/agent_updater.py      %{buildroot}/opt/system-agent/agent_updater.py

# Main service (runs agent_updater.py — only starts AFTER setup completes)
install -m 644 %{_sourcedir}/system-agent.service  %{buildroot}/etc/systemd/system/system-agent.service

# Setup service (builds Python 3.12 — runs ONCE on first boot after install)
cat > %{buildroot}/etc/systemd/system/system-agent-setup.service << 'EOF'
[Unit]
Description=System Agent - First Time Python Setup
After=network-online.target
Wants=network-online.target
# Run before the main agent service
Before=system-agent.service
# Only run if python3 symlink doesn't exist yet
ConditionPathExists=!/opt/system-agent/python3

[Service]
Type=oneshot
RemainAfterExit=yes
User=root
ExecStart=/bin/bash /opt/system-agent/setup.sh
StandardOutput=journal
StandardError=journal
SyslogIdentifier=system-agent-setup
TimeoutStartSec=1200

[Install]
WantedBy=multi-user.target
EOF

# The setup shell script (does the actual Python build)
cat > %{buildroot}/opt/system-agent/setup.sh << 'EOF'
#!/bin/bash
set -e

INSTALL_DIR="/opt/system-agent"
PYTHON_VERSION="3.12.3"
PYTHON_BIN="$INSTALL_DIR/python3"
PYTHON_TAR="Python-${PYTHON_VERSION}.tgz"
PYTHON_URL="https://www.python.org/ftp/python/${PYTHON_VERSION}/${PYTHON_TAR}"
BUILD_DIR="/tmp/python312-build"

# Already done — nothing to do
if [ -x "$PYTHON_BIN" ]; then
    echo "[setup] Python 3.12 already at $PYTHON_BIN — skipping."
    exit 0
fi

echo "[setup] ============================================"
echo "[setup] Building Python 3.12 — this takes 3-8 min"
echo "[setup] ============================================"

# Install build dependencies
echo "[setup] Installing build dependencies..."
dnf install -y gcc make wget tar openssl-devel bzip2-devel \
    libffi-devel zlib-devel readline-devel sqlite-devel \
    xz-devel tk-devel 2>/dev/null || \
yum install -y gcc make wget tar openssl-devel bzip2-devel \
    libffi-devel zlib-devel readline-devel sqlite-devel \
    xz-devel tk-devel 2>/dev/null || true

# Download
mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

echo "[setup] Downloading Python ${PYTHON_VERSION}..."
if command -v wget &>/dev/null; then
    wget -q "$PYTHON_URL" -O "$PYTHON_TAR"
elif command -v curl &>/dev/null; then
    curl -sL "$PYTHON_URL" -o "$PYTHON_TAR"
else
    echo "[setup] ERROR: wget/curl not found."
    exit 1
fi

# Extract & build
echo "[setup] Extracting..."
tar -xzf "$PYTHON_TAR"
cd "Python-${PYTHON_VERSION}"

PYENV_DIR="$INSTALL_DIR/pyenv"
echo "[setup] Configuring..."
./configure \
    --prefix="$PYENV_DIR" \
    --enable-optimizations \
    --with-ensurepip=install \
    --quiet 2>&1 | tail -3

echo "[setup] Compiling..."
make -j$(nproc) --quiet
make install --quiet

# Symlink
ln -sf "$PYENV_DIR/bin/python3.12" "$PYTHON_BIN"

# Verify
echo "[setup] Installed: $($PYTHON_BIN --version 2>&1)"

# pip packages
echo "[setup] Installing pip packages..."
"$PYENV_DIR/bin/pip3" install requests psutil --quiet

# Cleanup
cd /
rm -rf "$BUILD_DIR"

echo "[setup] ✔ Setup complete. system-agent service will now start."
EOF
chmod 755 %{buildroot}/opt/system-agent/setup.sh

# ---- File list ----
%files
/opt/system-agent/agent.py
/opt/system-agent/agent_updater.py
/opt/system-agent/setup.sh
/etc/systemd/system/system-agent.service
/etc/systemd/system/system-agent-setup.service

# ================================================================
# %post — just register and enable both services
#         Python build happens on first boot via setup service
# ================================================================
%post

echo "[system-agent] Registering services..."
systemctl daemon-reload

# Enable setup service — runs once on next boot (builds Python)
systemctl enable system-agent-setup.service

# Enable main agent service — waits for setup to finish
systemctl enable system-agent.service

# Start setup service right now (non-blocking — runs in background)
# Main service will auto-start when setup finishes
echo "[system-agent] Starting Python setup in background..."
echo "[system-agent] This will take 3-8 minutes on first install."
echo ""
echo "[system-agent] Watch progress with:"
echo "  journalctl -u system-agent-setup -f"
echo ""
echo "[system-agent] Once setup is done, check agent with:"
echo "  systemctl status system-agent"
echo ""

systemctl start system-agent-setup.service &

echo "[system-agent] ✔ Installation registered."
echo "[system-agent] The agent will start automatically after Python setup completes."

# ================================================================
# %preun — stop and disable both services
# ================================================================
%preun
if [ $1 -eq 0 ]; then
    echo "[system-agent] Stopping services..."
    systemctl stop system-agent.service 2>/dev/null || true
    systemctl stop system-agent-setup.service 2>/dev/null || true
    systemctl disable system-agent.service 2>/dev/null || true
    systemctl disable system-agent-setup.service 2>/dev/null || true
fi

# ================================================================
# %postun — full cleanup
# ================================================================
%postun
if [ $1 -eq 0 ]; then
    echo "[system-agent] Removing all files..."
    rm -rf /opt/system-agent
    rm -f /var/log/agent_logs.txt
    rm -f /var/log/agent_updater.log
    systemctl daemon-reload 2>/dev/null || true
    echo "[system-agent] Uninstall complete."
fi

%changelog
* Sun Mar 08 2026 Your Name <admin@yourcompany.com> - 1.0.0-1
- Fixed: service now starts correctly after Python 3.12 build completes
- Added system-agent-setup.service for async first-time Python install
