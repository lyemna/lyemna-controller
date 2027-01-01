#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
#
# Prepares the Lyemna Controller on a LinuxCNC computer (Debian 13):
#   1. checks the system;
#   2. installs the missing Debian packages (the only step that uses sudo);
#   3. adds "Lyemna Controller (simulation)" to the applications menu.
# It never touches a machine configuration, and never starts anything.
#
#   ./install.sh            install
#   ./install.sh --check    only say what is missing
set -eu

PACKAGES="python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets
python3-pyside6.qtsvg python3-pyside6.qtnetwork python3-pyside6.qtopenglwidgets
python3-pyside6.qtpdf python3-vtk9 python3-numpy python3-serial"
IMPORTS="import PySide6.QtSvg, PySide6.QtNetwork, PySide6.QtOpenGLWidgets, PySide6.QtPdf, vtk, numpy, serial"

say() { printf '%s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

check_only=no
case "${1:-}" in
    "") ;;
    --check) check_only=yes ;;
    *) die "unknown option. Use ./install.sh or ./install.sh --check" ;;
esac

[ "$(id -u)" -ne 0 ] || die "run this as your normal user, not with sudo."
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ ! -f "$here/main.py" ] || [ ! -f "$here/lyemna_sim.ini" ]; then
    die "run this from the controller's own folder."
fi
# The path goes into a launcher file, where these characters have a meaning.
case "$here" in
    *[!A-Za-z0-9/._-]*) die "the folder's path may only hold letters, digits and . _ - : $here" ;;
esac
[ -w "$here" ] || die "$here must be writable: the controller saves its settings there."

# shellcheck disable=SC1091  # a system file
codename=$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-unknown}")
[ "$codename" = trixie ] || say "Warning: this is '$codename'. Only Debian 13 (trixie) is supported."
command -v linuxcnc >/dev/null 2>&1 ||
    die "LinuxCNC is not installed. Start from the LinuxCNC image: see docs/INSTALL.md"

missing=
for package in $PACKAGES; do
    status=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)
    [ "$status" = installed ] || missing="$missing $package"
done
if [ -z "$missing" ]; then
    say "All packages are installed."
elif [ "$check_only" = yes ]; then
    say "Missing packages:$missing"
    exit 1
else
    say "Installing:$missing"
    sudo apt-get update
    # shellcheck disable=SC2086  # one word per package
    sudo apt-get install --yes --no-install-recommends $missing
fi
# The system's Python, even inside a virtual environment.
/usr/bin/python3 -c "$IMPORTS" || die "the packages are installed but Python can't load them (see above)."
[ "$check_only" = no ] || { say "Ready."; exit 0; }

apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/lyemna-controller-sim.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Lyemna Controller (simulation)
Comment=CNC controller, simulated machine
Exec=linuxcnc $here/lyemna_sim.ini
Path=$here
Icon=$here/cnc_ui/icons/logo_01.png
Terminal=false
Categories=Science;Engineering;
DESKTOP

say "Done. Start the simulation from the applications menu, or with:"
say "  linuxcnc $here/lyemna_sim.ini"
