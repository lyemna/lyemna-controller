# Vendored: rs274 (LinuxCNC)

Source: https://github.com/LinuxCNC/linuxcnc, path `lib/python/rs274/`
License: GPLv2 (see `LICENSE` in this directory)

Only the OpenGL-independent modules are vendored here:

- `__init__.py`
- `interpret.py` — defines `Translated` (G92/G5x offset + XY rotation
  application) and `ArcsToSegmentsMixin` (arc_feed -> line segments via
  `gcode.arc_to_segments`).

Both depend on the compiled `gcode` Python extension module, which is
installed as part of a LinuxCNC installation (wraps the real `rs274ngc`
interpreter). This vendored copy does **not** include that extension —
it must be available on the target system's Python path (i.e. this
project must run on a machine with LinuxCNC installed).

Not vendored (OpenGL/Tk-specific, not needed for the VTK viewport):
`glcanon.py`, `glcanon_gl.py`, `glcanon_bake.py`, `glcanon_batch.py`,
`glcanon_scene.py`, `OpenGLTk.py`, `author.py`, `options.py`, and
`lib/python/glnav.py`.

This directory may be modified locally; per GPLv2, any distributed
modified version must keep the license and make source available.
