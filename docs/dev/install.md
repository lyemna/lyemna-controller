# Installing the UI's dependencies (Debian 13 / LinuxCNC image)

For users: `docs/INSTALL.md`. Its "Install by hand" part, `install.sh` and
`.github/workflows/ci.yml` hold the same package list: change them together
(`tests/test_docs_site.py` compares the guide with the script).

The UI uses Debian's PySide6 packages. Debian splits PySide6 into one
package per Qt module, and installing PySide6 doesn't pull them all in.
The UI needs:

| Module | Debian package |
|---|---|
| QtCore | `python3-pyside6.qtcore` |
| QtGui | `python3-pyside6.qtgui` |
| QtWidgets | `python3-pyside6.qtwidgets` |
| QtSvg (icons, `widgets/icons.py`) | `python3-pyside6.qtsvg` |
| QtNetwork | `python3-pyside6.qtnetwork` |
| QtOpenGLWidgets (3D views drawn in the window, `widgets/vtk_gl_widget.py`) | `python3-pyside6.qtopenglwidgets` |
| QtPdf (PDF drawings on the Help page; optional) | `python3-pyside6.qtpdf` |
| QtTest (some tests only, e.g. `tests/test_hal_graph.py`; not the controller) | `python3-pyside6.qttest` |
| VTK (3D view) | `python3-vtk9` |
| numpy | `python3-numpy` |
| pyserial (pendant) | `python3-serial` |

```
sudo apt install python3-pyside6.qtcore python3-pyside6.qtgui \
  python3-pyside6.qtwidgets python3-pyside6.qtsvg python3-pyside6.qtnetwork \
  python3-pyside6.qtopenglwidgets python3-pyside6.qtpdf python3-vtk9 \
  python3-numpy python3-serial
```

Use apt, not pip: the versions are pinned by the Debian release. The UI
then uses the same PySide6 build as the system Qt.

To check: `python3 -c "import PySide6.QtSvg, PySide6.QtOpenGLWidgets, PySide6.QtPdf, vtk, numpy, serial"`.

Without `qtopenglwidgets` the controller still starts: the 3D views fall
back to VTK's native widget (as with `LYEMNA_VTK_NATIVE=1`) and the log
says which package to install. Without `qtpdf`, only PDF drawings are
refused, with a message.
