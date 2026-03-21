#!/bin/bash
# =============================================================
#  build-all.sh — Builds BOTH .deb and .rpm for system-agent
#
#  Run this on a machine that has BOTH dpkg-deb and rpmbuild.
#  Easiest way: Rocky Linux with dpkg installed, or Ubuntu with
#  rpm installed.
#
#  On Rocky/RHEL — install dpkg-dev:
#    dnf install -y dpkg-dev rpm-build
#
#  On Ubuntu/Debian — install rpm:
#    apt-get install -y rpm dpkg-dev
#
#  Usage:
#    chmod +x build-all.sh
#    bash build-all.sh
#
#  Output:
#    ./dist/system-agent_1.0.0_all.deb
#    ./dist/system-agent-1.0.0-1.noarch.rpm
# =============================================================

set -e

PACKAGE_NAME="system-agent"
VERSION="1.0.0"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
DIST_DIR="$SCRIPT_DIR/dist"

mkdir -p "$DIST_DIR"

# Verify required source files exist
for f in agent.py agent_updater.py system-agent.service; do
    if [ ! -f "$SCRIPT_DIR/$f" ]; then
        echo "❌ Missing required file: $f"
        echo "   Make sure agent.py and system-agent.service are in the same folder as this script."
        exit 1
    fi
done

echo "============================================"
echo "  system-agent package builder"
echo "  Version: $VERSION"
echo "  Output:  $DIST_DIR"
echo "============================================"
echo ""

# ================================================================
#  FUNCTION: build_deb
# ================================================================
build_deb() {
    echo "──────────────────────────────────────────"
    echo "  Building .deb package..."
    echo "──────────────────────────────────────────"

    if ! command -v dpkg-deb &>/dev/null; then
        echo "❌ dpkg-deb not found."
        echo "   On Rocky/RHEL:   dnf install -y dpkg-dev"
        echo "   On Ubuntu:       apt-get install -y dpkg-dev"
        return 1
    fi

    local BUILD_DIR
    BUILD_DIR="$(mktemp -d)"
    local PKG_ROOT="$BUILD_DIR/${PACKAGE_NAME}_${VERSION}_all"

    # ── Directory structure ──
    mkdir -p "$PKG_ROOT/DEBIAN"
    mkdir -p "$PKG_ROOT/opt/system-agent"
    mkdir -p "$PKG_ROOT/etc/systemd/system"

    # ── Copy files ──
    cp "$SCRIPT_DIR/agent.py"               "$PKG_ROOT/opt/system-agent/agent.py"
    cp "$SCRIPT_DIR/agent_updater.py"       "$PKG_ROOT/opt/system-agent/agent_updater.py"
    cp "$SCRIPT_DIR/system-agent.service"   "$PKG_ROOT/etc/systemd/system/system-agent.service"
    chmod 755 "$PKG_ROOT/opt/system-agent/agent.py"
    chmod 755 "$PKG_ROOT/opt/system-agent/agent_updater.py"
    chmod 644 "$PKG_ROOT/etc/systemd/system/system-agent.service"

    # ── DEBIAN/control ──
    cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: $PACKAGE_NAME
Version: $VERSION
Architecture: all
Maintainer: Your Name <admin@yourcompany.com>
Depends: gcc, make, wget, tar, libssl-dev, libbz2-dev, libffi-dev, zlib1g-dev
Description: System Monitoring Agent
 Collects hostname, IP, OS, hardware specs, and installed software,
 then reports them to the central asset management server.
 Includes a self-contained Python 3.12 at /opt/system-agent/python3.
EOF

    # ── DEBIAN/postinst ──
    cat > "$PKG_ROOT/DEBIAN/postinst" <<'POSTINST'
#!/bin/bash
set -e

INSTALL_DIR="/opt/system-agent"
PYTHON_VERSION="3.12.3"
PYTHON_BIN="$INSTALL_DIR/python3"
PYTHON_TAR="Python-${PYTHON_VERSION}.tgz"
PYTHON_URL="https://www.python.org/ftp/python/${PYTHON_VERSION}/${PYTHON_TAR}"
BUILD_DIR="/tmp/python312-build"

if [ -x "$PYTHON_BIN" ]; then
    echo "[system-agent] Python 3.12 already installed, skipping build."
else
    echo "[system-agent] ============================================"
    echo "[system-agent] Installing Python 3.12 into $INSTALL_DIR"
    echo "[system-agent] This will take 3-8 minutes. Please wait..."
    echo "[system-agent] ============================================"

    echo "[system-agent] Installing build dependencies..."
    apt-get install -y gcc make wget tar libssl-dev libbz2-dev \
        libffi-dev zlib1g-dev libreadline-dev libsqlite3-dev \
        liblzma-dev tk-dev 2>/dev/null || true

    mkdir -p "$BUILD_DIR"
    cd "$BUILD_DIR"

    echo "[system-agent] Downloading Python ${PYTHON_VERSION}..."
    if command -v wget &>/dev/null; then
        wget -q "$PYTHON_URL" -O "$PYTHON_TAR"
    elif command -v curl &>/dev/null; then
        curl -sL "$PYTHON_URL" -o "$PYTHON_TAR"
    else
        echo "[system-agent] ERROR: wget/curl not found."
        exit 1
    fi

    tar -xzf "$PYTHON_TAR"
    cd "Python-${PYTHON_VERSION}"

    PYENV_DIR="$INSTALL_DIR/pyenv"
    echo "[system-agent] Configuring..."
    ./configure --prefix="$PYENV_DIR" --enable-optimizations --with-ensurepip=install --quiet 2>&1 | tail -3

    echo "[system-agent] Compiling (this takes a few minutes)..."
    make -j$(nproc) --quiet
    make install --quiet

    ln -sf "$PYENV_DIR/bin/python3.12" "$PYTHON_BIN"
    echo "[system-agent] Installed: $("$PYTHON_BIN" --version 2>&1)"

    cd /
    rm -rf "$BUILD_DIR"
fi

PIP_BIN="$INSTALL_DIR/pyenv/bin/pip3"
echo "[system-agent] Installing pip packages..."
"$PIP_BIN" install requests psutil --quiet

systemctl daemon-reload
systemctl enable system-agent.service
systemctl restart system-agent.service

echo ""
echo "[system-agent] ✔ Installation complete!"
echo "[system-agent]   Python : $($PYTHON_BIN --version 2>&1)"
echo "[system-agent]   Binary : $PYTHON_BIN"
echo "[system-agent] Check status : systemctl status system-agent"
echo "[system-agent] View logs    : journalctl -u system-agent -f"
POSTINST
    chmod 755 "$PKG_ROOT/DEBIAN/postinst"

    # ── DEBIAN/prerm ──
    cat > "$PKG_ROOT/DEBIAN/prerm" <<'PRERM'
#!/bin/bash
set -e
systemctl stop system-agent.service 2>/dev/null || true
systemctl disable system-agent.service 2>/dev/null || true
PRERM
    chmod 755 "$PKG_ROOT/DEBIAN/prerm"

    # ── DEBIAN/postrm ──
    cat > "$PKG_ROOT/DEBIAN/postrm" <<'POSTRM'
#!/bin/bash
set -e
if [ "$1" = "purge" ]; then
    rm -rf /opt/system-agent
    rm -f /var/log/agent_logs.txt
fi
systemctl daemon-reload 2>/dev/null || true
POSTRM
    chmod 755 "$PKG_ROOT/DEBIAN/postrm"

    # ── Build .deb ──
    local DEB_FILE="$DIST_DIR/${PACKAGE_NAME}_${VERSION}_all.deb"
    dpkg-deb --build --root-owner-group "$PKG_ROOT" "$DEB_FILE"

    rm -rf "$BUILD_DIR"
    echo "✔ DEB built: $DEB_FILE"
    echo ""
}


# ================================================================
#  FUNCTION: build_rpm
# ================================================================
build_rpm() {
    echo "──────────────────────────────────────────"
    echo "  Building .rpm package..."
    echo "──────────────────────────────────────────"

    if ! command -v rpmbuild &>/dev/null; then
        echo "❌ rpmbuild not found."
        echo "   On Rocky/RHEL:   dnf install -y rpm-build"
        echo "   On Ubuntu:       apt-get install -y rpm"
        return 1
    fi

    local RPM_BUILD_ROOT="$HOME/rpmbuild"
    mkdir -p "$RPM_BUILD_ROOT"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

    # ── Copy sources ──
    cp "$SCRIPT_DIR/agent.py"               "$RPM_BUILD_ROOT/SOURCES/agent.py"
    cp "$SCRIPT_DIR/agent_updater.py"       "$RPM_BUILD_ROOT/SOURCES/agent_updater.py"
    cp "$SCRIPT_DIR/system-agent.service"   "$RPM_BUILD_ROOT/SOURCES/system-agent.service"

    # ── Write spec inline ──
    cat > "$RPM_BUILD_ROOT/SPECS/system-agent.spec" <<'SPECEOF'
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
management server. Includes self-contained Python 3.12 at /opt/system-agent/python3.

%prep

%build

%install
rm -rf %{buildroot}
install -d %{buildroot}/opt/system-agent
install -d %{buildroot}/etc/systemd/system
install -m 755 %{_sourcedir}/agent.py              %{buildroot}/opt/system-agent/agent.py
install -m 755 %{_sourcedir}/agent_updater.py      %{buildroot}/opt/system-agent/agent_updater.py
install -m 644 %{_sourcedir}/system-agent.service  %{buildroot}/etc/systemd/system/system-agent.service

%files
/opt/system-agent/agent.py
/opt/system-agent/agent_updater.py
/etc/systemd/system/system-agent.service

%post
INSTALL_DIR="/opt/system-agent"
PYTHON_VERSION="3.12.3"
PYTHON_BIN="$INSTALL_DIR/python3"
PYTHON_TAR="Python-${PYTHON_VERSION}.tgz"
PYTHON_URL="https://www.python.org/ftp/python/${PYTHON_VERSION}/${PYTHON_TAR}"
BUILD_DIR="/tmp/python312-build"

if [ -x "$PYTHON_BIN" ]; then
    echo "[system-agent] Python 3.12 already installed, skipping build."
else
    echo "[system-agent] ============================================"
    echo "[system-agent] Installing Python 3.12 into $INSTALL_DIR"
    echo "[system-agent] This will take 3-8 minutes. Please wait..."
    echo "[system-agent] ============================================"

    echo "[system-agent] Installing build dependencies..."
    dnf install -y gcc make wget tar openssl-devel bzip2-devel \
        libffi-devel zlib-devel readline-devel sqlite-devel \
        xz-devel tk-devel 2>/dev/null || \
    yum install -y gcc make wget tar openssl-devel bzip2-devel \
        libffi-devel zlib-devel readline-devel sqlite-devel \
        xz-devel tk-devel 2>/dev/null || true

    mkdir -p "$BUILD_DIR"
    cd "$BUILD_DIR"

    echo "[system-agent] Downloading Python ${PYTHON_VERSION}..."
    if command -v wget &>/dev/null; then
        wget -q "$PYTHON_URL" -O "$PYTHON_TAR"
    elif command -v curl &>/dev/null; then
        curl -sL "$PYTHON_URL" -o "$PYTHON_TAR"
    else
        echo "[system-agent] ERROR: wget/curl not found."
        exit 1
    fi

    tar -xzf "$PYTHON_TAR"
    cd "Python-${PYTHON_VERSION}"

    PYENV_DIR="$INSTALL_DIR/pyenv"
    echo "[system-agent] Configuring..."
    ./configure --prefix="$PYENV_DIR" --enable-optimizations --with-ensurepip=install --quiet 2>&1 | tail -3

    echo "[system-agent] Compiling (this takes a few minutes)..."
    make -j$(nproc) --quiet
    make install --quiet

    ln -sf "$PYENV_DIR/bin/python3.12" "$PYTHON_BIN"
    echo "[system-agent] Installed: $($PYTHON_BIN --version 2>&1)"

    cd /
    rm -rf "$BUILD_DIR"
fi

PIP_BIN="$INSTALL_DIR/pyenv/bin/pip3"
echo "[system-agent] Installing pip packages..."
"$PIP_BIN" install requests psutil --quiet

systemctl daemon-reload
systemctl enable system-agent.service
systemctl restart system-agent.service

echo ""
echo "[system-agent] ✔ Installation complete!"
echo "[system-agent]   Python : $($PYTHON_BIN --version 2>&1)"
echo "[system-agent]   Binary : $PYTHON_BIN"
echo "[system-agent] Check status : systemctl status system-agent"
echo "[system-agent] View logs    : journalctl -u system-agent -f"

%preun
if [ $1 -eq 0 ]; then
    systemctl stop system-agent.service 2>/dev/null || true
    systemctl disable system-agent.service 2>/dev/null || true
fi

%postun
if [ $1 -eq 0 ]; then
    rm -rf /opt/system-agent
    rm -f /var/log/agent_logs.txt
    systemctl daemon-reload 2>/dev/null || true
fi

%changelog
* Thu Jan 01 2025 Your Name <admin@yourcompany.com> - 1.0.0-1
- Initial release with bundled Python 3.12
SPECEOF

    rpmbuild -bb "$RPM_BUILD_ROOT/SPECS/system-agent.spec"

    local RPM_FILE
    RPM_FILE=$(find "$RPM_BUILD_ROOT/RPMS" -name "${PACKAGE_NAME}-${VERSION}*.rpm" | head -1)

    if [ -z "$RPM_FILE" ]; then
        echo "❌ RPM build failed — output file not found"
        return 1
    fi

    cp "$RPM_FILE" "$DIST_DIR/"
    echo "✔ RPM built: $DIST_DIR/$(basename "$RPM_FILE")"
    echo ""
}


# ================================================================
#  MAIN — run both builds
# ================================================================
DEB_OK=false
RPM_OK=false

build_deb && DEB_OK=true || echo "⚠ DEB build failed (see above)"
build_rpm && RPM_OK=true || echo "⚠ RPM build failed (see above)"

echo "============================================"
echo "  Build Summary"
echo "============================================"
ls -lh "$DIST_DIR/" 2>/dev/null || true
echo ""

if $DEB_OK && $RPM_OK; then
    echo "✔ Both packages built successfully!"
elif $DEB_OK; then
    echo "✔ DEB built successfully"
    echo "✘ RPM failed — install rpm-build and retry"
elif $RPM_OK; then
    echo "✔ RPM built successfully"
    echo "✘ DEB failed — install dpkg-dev and retry"
else
    echo "✘ Both builds failed"
    exit 1
fi

echo ""
echo "Install DEB:  sudo apt install ./dist/${PACKAGE_NAME}_${VERSION}_all.deb"
echo "Install RPM:  sudo dnf install ./dist/${PACKAGE_NAME}-${VERSION}-1.noarch.rpm"
echo ""
