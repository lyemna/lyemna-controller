# Plugin API reference

Everything a plugin's code can use, with examples. For what a plugin is,
how to package and install it, and the permissions, see
[plugins.md](plugins.md). For a step-by-step page plugin, see
[Make a sidebar page plugin](plugins.md#make-a-sidebar-page-plugin).

A plugin reaches the app only through the `context` it is given:
`context.machine`, `context.design` and `context.ui`. Use these rather
than importing the app's modules yourself:

- they check the plugin's permissions;
- they stay the same when the app's code changes (`api_version` 1);
- the controller's license lets a plugin have its own license only when
  it uses the app through this interface (`PLUGIN-EXCEPTION.md`).

## Contents

- [The entry file](#the-entry-file)
- [Plugin methods](#plugin-methods)
- [context](#context)
- [context.machine](#contextmachine)
- [context.ui: the app's widgets](#contextui-the-apps-widgets)
- [context.design](#contextdesign)
- [Rules for pages](#rules-for-pages)
- [Errors](#errors)

## The entry file

The file named in `plugin.json` `"entry"` (default `plugin.py`) defines
`create_plugin(context)` and returns the plugin object:

```python
from cnc_ui.plugins import Plugin


class HelloPlugin(Plugin):          # Plugin.__init__ keeps self.context
    def create_sidebar_page(self, parent):
        return self.context.ui.label("Hello from a plugin", "title")


def create_plugin(context):
    return HelloPlugin(context)
```

The plugin folder is the package `lyemna_plugins.<id>`: split your code
over several files and use relative imports (`from . import helpers`).

## Plugin methods

Every method is optional. Each one that makes a widget gets a `parent`
and returns a `QWidget` (or None for "none").

| Method | Called | Returns |
|---|---|---|
| `create_sidebar_page(parent)` | When the plugin starts, and again after each theme or layout change. | A page of its own in the right column, with a button in the sidebar (the plugin's `name` and `icon`). |
| `create_page(parent)` | The same. | A tab on the **Plugins** page. |
| `create_design_view(parent)` | The same; needs `design`. | The Design section's 3D view (left column). |
| `create_design_tools(parent)` | The same; needs `design`. | Buttons for the Design view's top-right corner. |
| `create_design_panel(parent)` | The same; needs `design`. | The right column's panel while the plugin's 3D view shows. |
| `read_cam_step(path)` | By ncCam, on its worker thread; needs `cam`. | The part in a STEP file (see [plugins.md](plugins.md#reading-step-files-for-nccam)). |
| `deactivate()` | Plugin switched off, uninstalled or app closing. | Nothing. Stop timers, close files. |

A page widget may also have these methods. The app calls them when they
exist:

| Page method | Called |
|---|---|
| `shutdown()` | Just before the page is deleted: plugin off, theme or layout change, app exit. Release OpenGL here (a VTK view's `Finalize()`). |
| `set_active(active)` | Sidebar pages: `True` when the operator opens the page's section, `False` when they leave it. Start and stop work that only matters while it shows (a fast timer). |
| `undo()`, `redo()`, `can_undo()`, `can_redo()` | Design views (`create_design_view`): the top bar's Undo / Redo while the view shows, instead of the Design page's own history. Give the steps Ctrl+Z / Ctrl+Y take in the view (a sketch's while sketching). |
| `snapshot_png()` | Design views: the view as PNG bytes (or None), for the project's preview picture at Save. |
| `fullscreenToggled` (a `Signal(bool)` attribute) | Design views: emit `True` to have the app hide its top bar, sidebar and pages column (as the machine 3D view's fullscreen button does), `False` to bring them back. Offer a way back in the view itself: the sidebar is hidden meanwhile. |

### Sidebar page

```python
class MyPlugin(Plugin):
    def create_sidebar_page(self, parent):
        page = QWidget(parent)
        layout = QVBoxLayout(page)
        layout.addWidget(self.context.ui.label("My page", "title"))
        return page
```

- The button shows the plugin's `name` (keep it short: about 10
  characters fit) and its `icon` from `plugin.json`.
- New pages go just before **Settings** in the sidebar. The operator
  can move or hide them in **Settings › Sidebar**.
- The page sits in the right column and scrolls vertically, like the
  app's pages. It is 850 px wide by default.
- With `"page_layout": "full"` in `plugin.json` the page gets all the
  room right of the sidebar: the 3D view and the Spindle / Feed / Main
  panel are hidden while it is open. While a program runs the usual
  layout comes back, so Pause and Stop stay at hand: lay the page out so
  it still works 850 px wide.

```json
{
  "id": "my_page",
  "name": "My Page",
  "version": "1.0.0",
  "api_version": 1,
  "page_layout": "full"
}
```

## context

| Member | Type | What |
|---|---|---|
| `context.id` | `str` | The plugin's id. |
| `context.manifest` | `Manifest` | The parsed `plugin.json`: `name`, `version`, `permissions`, ... |
| `context.folder` | `Path` | The plugin's folder: read your own files from here. |
| `context.data_folder` | `Path` | `plugins/.<id>.data` (not created): large or downloaded data, kept across updates, removed on uninstall. |
| `context.settings` | `dict` | A copy of `plugin.json` `"settings"`. Check the values: an operator can edit the file. |
| `context.machine` | `MachineApi` | [The machine](#contextmachine). |
| `context.ui` | `UiApi` | [The app's widgets](#contextui-the-apps-widgets). |
| `context.design` | `DesignApi` | [The part designer](#contextdesign). |
| `context.log(text)` | | Writes to the app's log. |
| `context.report_problem(text, why="", fix=())` | | Shows `text` in the Machine page's Problems tab, with the plugin's name in front, and logs it. With `why` and `fix` (a list of short steps) it is also a known problem: the problem window and Settings › Logs explain it, and its bug report goes to the plugin's `"contact"`. |
| `context.add_problem_rule(pattern, title, what, why, fix=())` | | Teaches the controller one of the plugin's known problems: a log line matching `pattern` (a regular expression; its named groups fill `{name}` in the texts) is explained with these texts. At most 20; removed when the plugin stops. `ValueError` for a bad pattern or a text over 600 characters. |

```python
height = context.settings.get("button_height", 120)
if not isinstance(height, int) or not 40 <= height <= 400:
    context.report_problem("button_height must be 40 to 400: using 120.")
    height = 120
logo = context.folder / "logo.png"
```

### Problems the operator can fix

Say what happened, why, and how to fix it: the operator gets the
controller's problem window (with Help and Send Bug Report), and the
report goes to the address in your `plugin.json` `"contact"`.

```python
# A problem the plugin finds itself:
context.report_problem(
    "The probe does not answer.",
    why="Its cable is unplugged, or its battery is flat.",
    fix=["Check the cable at the spindle.", "Change the battery (CR2032)."],
)

# A problem only the log shows (your logger, a library's message):
context.add_problem_rule(
    r"probe_serial: timeout on (?P<port>\S+)",
    "The probe does not answer",
    "No answer from the probe's receiver on {port}.",
    "The receiver is unplugged or on another USB port.",
    ["Plug the receiver in again.", "Check the port in the plugin's settings."],
)
context.logger.error("probe_serial: timeout on /dev/ttyUSB0")   # now explained
```

See [docs/dev/logs-and-reports.md](dev/logs-and-reports.md#plug-in-a-problem-a-plugin).

## context.machine

| Member | Needs | What |
|---|---|---|
| `machine_on`, `estopped` | `status` | The current state (`bool`). |
| `machineOnChanged(bool)`, `estopChanged(bool)` | `status` | Qt signals. |
| `positionChanged(x, y, z)` | `status` | Qt signal: the work position. |
| `mist`, `flood` | `coolant` or `status` | The coolant state (`bool`). |
| `coolantChanged(mist, flood)` | `coolant` or `status` | Qt signal. |
| `set_mist(on)`, `set_flood(on)` | `coolant` | Switch the coolant. |
| `mdi(line)` | `mdi` | Send one MDI line (at most 255 characters, no line breaks). `ValueError` otherwise. |
| `estop()` | `estop` | Trip the E-stop. A plugin can't release it. |

Follow the machine, not your own taps: show what the machine reports.

```python
class CoolantPage(QWidget):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.machine = context.machine
        self.mist = context.ui.button("Mist", self.machine.set_mist, "toggle", self)
        # Connected to the page's own methods: they stop when it is deleted.
        self.machine.coolantChanged.connect(self.refresh)
        self.machine.machineOnChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_args):
        self.mist.blockSignals(True)        # showing the state must not switch it
        self.mist.setChecked(self.machine.mist)
        self.mist.blockSignals(False)
        self.mist.setEnabled(self.machine.machine_on)
```

**Before anything that moves the machine, ask** (`ui.confirm`), and
move in machine coordinates (`G53`) when the move must not depend on the
work offset:

```python
def safe_z(self):
    if self.context.ui.confirm(self, "Safe Z", "Raise the spindle to the top?", "Move", "Cancel"):
        self.context.machine.mdi("G53 G0 Z0")
```

## context.ui: the app's widgets

The controller's own widgets, made for your pages: they look like the
rest of the app and follow its theme. Each call returns a new widget.
Add it to your layout like any `QWidget`.

| Call | Needs | Returns |
|---|---|---|
| `position_dro(parent=None)` | `status` | The Machine page's DRO: Machine / Workspace / DTG rows (A/B/C when the machine has them), kept up to date. Its **Zero** buttons (touch off an axis) show only when the plugin also has `mdi`. |
| `gcode_editor(parent=None, read_only=False)` | | The Program page's editor: line numbers, G-code colours (the editor font and colours from Settings). `setPlainText()`, `toPlainText()`, `highlight_line(n)`, `search(text)`, `textCursor()`: it is a `QPlainTextEdit`. |
| `button(text, on_click=None, kind="normal", parent=None)` | | A button 40 px tall. `kind`: `"normal"`, `"toggle"` (checkable; `on_click(checked)`), `"play"` (green), `"stop"` (red). `on_click()` gets no argument for the other kinds. |
| `action_button(text, icon_name, on_click=None, size=(72, 72), parent=None)` | | The bottom panel's big square button, icon over text. `set_state("idle" / "active" / "disabled")`. Size 34–400 px. |
| `label(text, kind="normal", parent=None)` | | Text: `"normal"`, `"title"` (a page title), `"section"` (small capitals over a group), `"muted"` (a hint). |
| `icon(name)` | | An app icon in the theme's colour (`QIcon`), for example `"nav_machine.svg"`. |
| `icon_names()` | | The app icons' names (`home.svg`, `mist.svg`, `play.svg`, `stop.svg`, `probe.svg`...). |
| `colors()` | | The theme's colours as a `dict`: `text`, `text_muted`, `accent`, `panel_bg`, `app_bg`, `border`, `button_bg`, `status_low`... |
| `style(name)` | | One of the app's style sheets for a widget of your own: `"button"`, `"toggle"`, `"play"`, `"stop"`, `"panel"`, `"tab"`, `"checkbox"`. |
| `confirm(parent, title, text, confirm="Yes", cancel="No")` | | The app's question box; `True` when the operator taps `confirm`. |
| `info(parent, title, text)`, `error(parent, title, text)` | | The app's message boxes. |

Wrong values (an unknown `kind`, an icon path with folders, text over
200 characters) raise `ValueError`. A widget that needs a permission the
plugin doesn't have raises `PluginPermissionError`.

### Examples

A DRO and three buttons:

```python
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

def create_sidebar_page(self, parent):
    ui = self.context.ui
    page = QWidget(parent)
    layout = QVBoxLayout(page)
    layout.addWidget(ui.label("Position", "section"))
    layout.addWidget(ui.position_dro())              # needs "status"
    row = QHBoxLayout()
    row.addWidget(ui.button("Mist", self.context.machine.set_mist, "toggle"))
    row.addWidget(ui.button("Stop", self.context.machine.estop, "stop"))   # needs "estop"
    row.addWidget(ui.action_button("Home", "home.svg", self.home))
    layout.addLayout(row)
    return page
```

A G-code editor, read-only, showing a file of the plugin:

```python
editor = ui.gcode_editor(read_only=True)
editor.setPlainText((self.context.folder / "warmup.ngc").read_text(encoding="utf-8"))
editor.highlight_line(3)
```

A widget of your own in the app's colours (never fixed colours: the
operator can change the theme):

```python
colors = ui.colors()
box = QFrame()
box.setStyleSheet(f"background: {colors['panel_bg']}; border: 1px solid {colors['border']};")
title = QLabel("Spindle hours", box)
title.setStyleSheet(f"color: {colors['text_muted']};")
```

## context.design

The part designer, with the `design` permission. See
[plugins.md › The design API](plugins.md#the-design-api-contextdesign).

```python
part = self.context.design.current()            # a copy, or None
self.context.design.designChanged.connect(self.on_design)
path = self.context.design.step_path("bracket")  # step_files/bracket.step
```

## Rules for pages

- **Keep state on the plugin object, not in the page.** The page is made
  again after a theme or layout change: what the operator typed must
  come back (the example keeps its script on the plugin).
- **Connect machine signals to the page's own methods** (not to a
  lambda): they stop when the page is deleted.
- **Touch first:** buttons at least about 34 px tall (`ui.button` is
  40), nothing that only works with a mouse hover.
- **Colours from the theme** (`ui.colors()`, `ui.style()`), never fixed.
- **Ask before moving the machine** (`ui.confirm`), and never leave the
  machine armed after a bad setting: check `context.settings` and fall
  back to something safe.
- **The UI is not a safety device.** The E-stop stays hard-wired.

## Errors

An exception in a plugin's code is caught: it is shown in the Problems
tab, and the plugin is switched off when it happens while starting. One
that escapes (in a timer or a thread of yours) opens the problem window,
which names your file and line; its bug report goes to your `"contact"`. The
app keeps running. A failed `create_sidebar_page` means the plugin has
no page this time (the reason is in Problems).

| Exception | When |
|---|---|
| `PluginPermissionError` | A call that needs a permission missing from `plugin.json`. |
| `ValueError` | A wrong value: an MDI line that is too long, an unknown button kind, a bad file name. |
| `RuntimeError` | `context.machine` used after the plugin was switched off. |
