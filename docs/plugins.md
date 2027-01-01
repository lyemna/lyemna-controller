# Plugins

A plugin adds a feature to the Lyemna controller without changing the app's
code. It is a folder with:

- a `plugin.json` manifest that gives the plugin's name, version and permissions;
- a Python entry file (usually `plugin.py`).

An enabled plugin can add a page of its own with a button in the
**sidebar**, or a tab to the **Plugins** page. It builds its pages from
the app's own widgets (`context.ui`: the DRO, the G-code editor, the
buttons), and it controls the machine through a small API that checks
every call.

- **Make one:** [Make a sidebar page plugin](#make-a-sidebar-page-plugin),
  step by step.
- **Every call, with examples:** [plugin-api.md](plugin-api.md).

> **Security:** a plugin is ordinary Python running inside the app. The
> permission checks stop a plugin from using the API for things the operator
> didn't agree to, but they are not a sandbox: plugin code can still import any
> Python module. Install only plugins you trust.

## Using plugins

| Where | What |
|---|---|
| Settings > Plugins > **Install from .zip…** | Pick a plugin `.zip` from the **Plugins** folder (`plugins/` next to the ini) or a USB stick. The list shows each zip's Version (its `plugin.json`, read with every install check: `installer.zip_version`; "?" when it isn't a valid plugin) and Date (the file's modification time, `installer.file_date`; Linux keeps no creation time), through `FileBrowserDialog(details=...)`. The plugin is checked, then shown with its permissions before it's installed. |
| Settings > Plugins > **Set Repository… / Browse Repository** | Install or update plugins from a repository (see [Repository](#repository)). |
| Settings > Plugins > **Enable / Uninstall** | A newly installed plugin is **off**. Enabling it lists its permissions and asks first. |
| **Plugins** (sidebar) | One tab per enabled plugin that has a page. |
| **Sidebar** | One button per enabled plugin with a sidebar page (`create_sidebar_page`), before Settings. |
| Settings > **Sidebar** | Show / hide and reorder the sidebar's buttons, the plugins' pages too (`cnc_ui/sidebar_config.py`). |

Changes in Settings > Plugins take effect right away; the dialog's Save button
isn't needed. Enabled plugins start again when the app starts. If a plugin
fails, its error goes to the **Problems** tab, the plugin is switched off, and
the app keeps running.

The `plugins/` folder next to the ini file holds both:

- **plugin `.zip` files to install:** drop them there, or copy them in from
  USB in the picker;
- **installed plugins:** one sub-folder per plugin id.

The picker lists only the `.zip` files, not the installed folders. Git ignores
`plugins/`: every machine has its own plugins.

## Plugin structure

```
mist_button/            folder name = plugin id
├── plugin.json         manifest (required)
├── plugin.py           entry file (required, named in "entry")
├── icon.svg            tab icon (optional, named in "icon")
└── helpers.py          any other files: modules, pictures, data...
```

### plugin.json

```json
{
  "id": "mist_button",
  "name": "Mist Button",
  "version": "1.0.0",
  "description": "A big button that switches the mist coolant on and off.",
  "author": "Mohamed Bakhouche, Lyemna (lyemna.com)",
  "license": "GPL-2.0-or-later",
  "homepage": "https://example.com/mist-button",
  "contact": "support@example.com",
  "api_version": 1,
  "entry": "plugin.py",
  "icon": "icon.svg",
  "permissions": ["coolant", "status"],
  "settings": { "button_height": 120 }
}
```

| Key | Required | Rules |
|---|---|---|
| `id` | yes | 3–32 characters: lowercase letters, digits and `_`, starting with a letter. Unique; it is also the folder name. |
| `name` | yes | At most 60 characters. Shown as the tab title. |
| `version` | yes | `MAJOR.MINOR.PATCH`, for example `1.2.0`. |
| `api_version` | yes | Must be `1`, the API version this app supports. |
| `description`, `author`, `homepage` | no | Shown in Settings > Plugins. |
| `license` | no | The plugin's license, at most 80 characters: an SPDX id (`MIT`, `GPL-2.0-or-later`) or a name (`My Plugin License`). Shown in Settings > Plugins. Put the full text in a `LICENSE` file in the plugin folder. |
| `contact` | no | An e-mail address for bug reports about this plugin: the problem window's Send Bug Report writes there instead of to Lyemna. A plain address (no `?subject=`...). |
| `entry` | no | Python file in the plugin folder. Default `plugin.py`. |
| `icon` | no | `.svg` or `.png` in the plugin folder, shown on the plugin's tab. It can be in a sub-folder, like `icons/tab.svg`. The zip must contain it. Use a light colour (for example `#e6edf8`) so it shows on the dark theme. |
| `page_layout` | no | A sidebar page's room: `"normal"` (default, the pages column beside the 3D view) or `"full"` (all the room right of the sidebar; the 3D view and Spindle / Feed / Main are hidden while it is open, and come back while a program runs). |
| `permissions` | no | What the plugin may use (see [Permissions](#permissions)). Default: none. |
| `settings` | no | The plugin's own options and their default values: true/false, numbers or short text. Up to 50 options. |

Unknown keys are refused, so a typo like `"permision"` fails at install time
instead of being silently ignored.

### Entry file

The entry file must define `create_plugin(context)` and return the plugin
object. Subclass `cnc_ui.plugins.Plugin`; every method is optional:

```python
from PySide6.QtWidgets import QPushButton
from cnc_ui.plugins import Plugin


class MyPlugin(Plugin):            # self.context is set by Plugin.__init__
    def create_page(self, parent):
        """Return a QWidget for this plugin's tab, or None for no tab."""
        return QPushButton("Hello", parent)

    def deactivate(self):
        """Called on disable, uninstall and app exit: stop timers, close files."""


def create_plugin(context):
    return MyPlugin(context)
```

The plugin folder is loaded as the package `lyemna_plugins.<id>`, so a plugin
can split its code across files with relative imports
(`from . import helpers`).

### The context

| `context.` | What |
|---|---|
| `id`, `manifest` | The plugin's id and parsed `plugin.json`. |
| `folder` | The plugin's folder (a `Path`); read your own files from here. |
| `data_folder` | `plugins/.<id>.data` (a `Path`, not created): for large or downloaded data. Kept when the plugin is updated, removed when it is uninstalled. |
| `settings` | A copy of the `settings` defaults from `plugin.json`. |
| `machine` | The machine API (below). |
| `design` | The part designer API (below, permission `design`). |
| `ui` | The app's widgets for your pages: DRO, G-code editor, buttons, labels, icons, theme colours, confirm box ([plugin-api.md](plugin-api.md#contextui-the-apps-widgets)). |
| `log(text)` | Writes to the app's log. |
| `report_problem(text, why="", fix=())` | Shows a message in the Problems tab, prefixed with the plugin's name. With `why` and `fix` the problem window explains it ([plugin-api.md](plugin-api.md#problems-the-operator-can-fix)). |
| `add_problem_rule(pattern, title, what, why, fix=())` | Explains a log line that matches `pattern` in the problem window. |

### The machine API (`context.machine`)

| Member | Needs | What |
|---|---|---|
| `mist`, `flood` | `coolant` or `status` | Current coolant state (bool). |
| `coolantChanged(mist, flood)` | `coolant` or `status` | Qt signal, sent when coolant changes. |
| `machine_on`, `estopped` | `status` | Current state (bool). |
| `machineOnChanged(bool)`, `estopChanged(bool)` | `status` | Qt signals. |
| `positionChanged(x, y, z)` | `status` | Qt signal: work position. |
| `set_mist(on)`, `set_flood(on)` | `coolant` | Switch the coolant. |
| `mdi(line)` | `mdi` | Send one MDI line, for example `"G0 Z10"`. One line, at most 255 characters. |
| `estop()` | `estop` | Trip the E-stop, like the on-screen E-Stop button. A plugin can't release it: the operator does, on the screen. |

### The design API (`context.design`)

| Member | Needs | What |
|---|---|---|
| `current()` | `design` | The Design page's part as a dict (the `.lyd` format: plate, features), a copy; None before the page has one. |
| `designChanged(dict)` | `design` | Qt signal, sent after each change on the Design page. |
| `show_3d(show)` | `design` | Switch the Design section to 3D (your view and panel) or back to 2D (the drawing and the designer's values), e.g. from your panel's own 2D button. |
| `step_path(name)` | `design` | Where to write a STEP file called `name` in `step_files/`: the name is checked (no folders, no `..`), `.step` is added. Raises `ValueError` with the reason. |
| `set_base3d(base)` | `design` | What the 3D part starts from: `"empty"` (origin planes only; new designs) or `"design"` (the 2D part; older files). One edit on the Design page (Undo). `ValueError` for anything else. |
| `undo()` / `redo()` | `design` | Undo or redo the Design page's last edit, as its Undo / Redo buttons (which are hidden while your 3D panel shows). |
| `history()` | `design` | `(can_undo, can_redo)` on the Design page. |
| `historyChanged(bool, bool)` | `design` | Qt signal: the Design page's `(can_undo, can_redo)` changed. |
| `set_model3d(list)` | `design` | Replace the design's 3D features (`current()["model3d"]`): a list of JSON objects, each with a `"type"`. The Design page applies it as one edit (Undo undoes it) and saves it in the `.lyd`. Plain JSON only (at most 500 features, 1 MB); otherwise `ValueError`. The app doesn't interpret them, and Send to ncCam is refused while there are any. |

### In the Design section

A plugin with the `design` permission can add to the Design section
instead of (or as well as) a Plugins tab:

| Method | What |
|---|---|
| `create_design_view(parent)` | A widget for the left column, where the 2D drawing is. The Design a Part page then shows **2D \| 3D** under its title; 3D shows this widget (and your panel). Optional methods: `set_active(bool)` (shown / hidden: work only while shown) and `shutdown()` (before it is deleted). |
| `create_design_tools(parent)` | A widget for the Design view's top-right corner (buttons such as Export STEP…). It may have `shutdown()`. |
| `create_design_panel(parent)` | A panel for the right column, shown instead of the designer's values while your view is shown (3D), e.g. a toolbar of 3D tools. Give it a 2D button that calls `context.design.show_3d(False)`. It may have `shutdown()`. |

Both are made again after a theme change; keep your state on the plugin
object, not in these widgets.

### Reading STEP files for ncCam

A plugin with the `cam` permission can read the STEP files the operator
opens in ncCam, with its own CAD kernel:

```python
def read_cam_step(self, path):
    """A dict like the CAD Kernel worker's "read_step" reply, or None."""
```

- Called on ncCam's worker thread, not the UI's: it may block, but must be
  thread-safe.
- Return None when it can't read now (its kernel isn't installed): ncCam
  reads the file itself.
- Raise to report a failure: ncCam reads the file itself and tells the
  operator.
- The reply's format and its checks: `cnc_ui/nccam/kernel_mesh.py`. ncCam
  checks everything in it.

### A page with a 3D view

If your page has a `shutdown()` method, the app calls it just before the
page is deleted: when the plugin is switched off, when the interface is
rebuilt for a new theme, and when the app closes. Release OpenGL there
(for a VTK view, `Finalize()` its render window), or Windows reports
errors as the window goes.

Calling a command without its permission raises `PluginPermissionError`.
When the plugin is deactivated, everything it connected to these signals is
disconnected.

### Permissions

| Name | Allows |
|---|---|
| `status` | Reading the machine state: machine on, E-stop, position, coolant. |
| `coolant` | Switching mist and flood. |
| `mdi` | Sending MDI commands to the machine. Ask for this only if you need it: MDI can move the machine. |
| `estop` | Tripping the E-stop (a pendant's stop key). Never releasing it. |
| `design` | Reading the part designer's design and writing STEP files to `step_files/`. No machine access. |
| `cam` | Reading the STEP files the operator opens in ncCam (`read_cam_step`, below). No machine access. |

Ask for the fewest permissions you need. The operator sees the list before
installing and before enabling the plugin.

## Make a sidebar page plugin

A sidebar page plugin adds a section of its own: a button in the
sidebar and a page in the right column, like Machine or Program. This
walks through a small one; the full example is
`examples/plugins/operator_page`.

### 1. The folder and plugin.json

```
my_page/
├── plugin.json
├── plugin.py
└── icon.svg          the sidebar button's icon (24 x 24, light stroke)
```

```json
{
  "id": "my_page",
  "name": "My Page",
  "version": "1.0.0",
  "api_version": 1,
  "icon": "icon.svg",
  "permissions": ["status", "coolant"]
}
```

The `name` is the button's text: keep it short (about 10 characters).
Add `"page_layout": "full"` for a page that needs the whole screen
(no 3D view beside it), as the Operator example does.
Ask only for the permissions you use: `status` for the DRO, `coolant`
for the coolant buttons, `mdi` only if the page sends G-code.

### 2. The page, from the app's widgets

```python
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from cnc_ui.plugins import Plugin


class MyPage(QWidget):
    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        ui, machine = plugin.context.ui, plugin.context.machine
        self.machine = machine
        layout = QVBoxLayout(self)
        layout.addWidget(ui.label("My Page", "title"))
        layout.addWidget(ui.label("Position", "section"))
        layout.addWidget(ui.position_dro())                 # the Machine page's DRO
        layout.addWidget(ui.label("Notes", "section"))
        self.notes = ui.gcode_editor()                     # the Program page's editor
        self.notes.setPlainText(plugin.notes)
        self.notes.textChanged.connect(lambda: setattr(plugin, "notes", self.notes.toPlainText()))
        layout.addWidget(self.notes, stretch=1)
        row = QHBoxLayout()
        self.mist = ui.button("Mist", machine.set_mist, "toggle")
        row.addWidget(self.mist)
        layout.addLayout(row)
        machine.coolantChanged.connect(self.refresh)       # the page's own method
        machine.machineOnChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_args):
        self.mist.blockSignals(True)
        self.mist.setChecked(self.machine.mist)            # the machine's state, not the tap
        self.mist.blockSignals(False)
        self.mist.setEnabled(self.machine.machine_on)


class MyPagePlugin(Plugin):
    def __init__(self, context):
        super().__init__(context)
        self.notes = ""                                    # kept here: the page is made again

    def create_sidebar_page(self, parent):
        return MyPage(self, parent)


def create_plugin(context):
    return MyPagePlugin(context)
```

Three rules make a page behave:

- **State on the plugin, not the page.** After a theme or layout change
  the page is made again with `create_sidebar_page`.
- **Machine signals to the page's methods**, so they stop with the page.
- **Ask before moving the machine:** `ui.confirm(...)` first, then
  `context.machine.mdi(...)` (with the `mdi` permission).

### 3. Try it

1. While writing it: `python3 tools/dev_plugin.py examples/plugins/my_page`
   installs it from its folder and enables it. Restart the controller
   after each change.
2. To ship it: `python3 tools/make_plugin_zip.py examples/plugins/my_page`
   writes `plugins/my_page-<version>.zip`, and you install it with
   **Settings › Plugins › Install from .zip…** (the picker opens on
   `plugins/`). With no argument the tool packages the page example
   (`operator_page`); `--all` packages every example, and `--out <folder>`
   writes the zips somewhere else (a USB stick).
   - It leaves out `__pycache__`, `*.pyc`, hidden files and links.
   - It checks the zip with the app's own installer before writing it,
     so a plugin the app would refuse is never packaged.
   - The zip is reproducible (sorted entries, fixed date and permissions):
     the same sources give the same SHA-256. The tool prints that
     SHA-256 for a repository index.
   Tests: `tests/test_make_plugin_zip.py`.
3. The **My Page** button is in the sidebar, before Settings. Move it or
   hide it in **Settings › Sidebar**.

Test it like `tests/test_sidebar_plugins.py` (`OperatorPagePluginTest`):
install the zip into a temporary folder with a `PluginManager` and a fake
bridge, then call `manager.create_sidebar_page(id, None)`.

## Example: Operator page

`examples/plugins/operator_page` is a
sidebar page made only from `context.ui`:

- the **DRO** (with its Zero buttons, since it has `mdi`);
- a **G-code editor** with a short MDI script: tap a line, **Run Line**
  asks, sends it, and steps to the next line; comments and blank lines are
  skipped;
- **Mist** and **Flood** toggles that follow the machine, and a **Safe Z**
  action button (a `G53` Z move from its `safe_z` setting, checked: any
  other line falls back to `G53 G0 Z0`), confirmed first.

Its script is kept on the plugin object, so it survives a theme change.
Tests: `tests/test_sidebar_plugins.py`.

## Example: Mist Button

The example is in `examples/plugins/mist_button`:
one big button that switches mist on and off.

- **The button follows the machine:** it lights up from `coolantChanged`,
  not from being tapped. If the command fails, the button stays off.
- **It is disabled while the machine is off:** it listens to
  `machineOnChanged`, which needs the `status` permission.
- **It reads an option:** `button_height` comes from `settings`.

To try it:

1. Zip the folder: `python -m zipfile -c mist_button.zip examples/plugins/mist_button/`
2. Copy `mist_button.zip` to `plugins/` (next to the ini) or a USB stick.
3. Go to Settings > Plugins > Install from .zip…, choose the zip, then press **Install**.
4. Press **Enable** and accept the permissions.
5. Open **Plugins** in the sidebar: the **Mist Button** tab is there.

Its automated test is `tests/test_plugins.py` (`ManagerTest.test_mist_button_plugin`).

## Example: XHC WHB04B-6 pendant

`examples/plugins/xhc_whb04b_6` runs an
XHC WHB04B-6 wireless MPG pendant without changing the app: it starts
LinuxCNC's `xhc-whb04b-6` driver and wires its HAL pins with `halcmd` while
enabled, taking over (and giving back on disable) the inputs other HAL files
use, and runs its macro buttons as MDI commands from its settings. It shows
what a plugin can do beyond the machine API (`halcmd`, the `hal` module) -
and why only trusted plugins should be installed. See its README; tests in
`tests/test_xhc_plugin.py`.

## License of a plugin

The controller is GPL-2.0-or-later with the **Lyemna Plugin Exception**
(`PLUGIN-EXCEPTION.md`): a plugin that is loaded only through this
plugin interface (`plugin.json`, the entry file, `context`) and copies
no controller code may have any license, including a paid, closed one.
The exception does not cover LinuxCNC (`linuxcnc`, `hal` modules) or
`third_party/rs274`: a plugin that imports those directly must follow
their GPL. Lyemna's own plugins (`examples/plugins/`) are free software
under the controller's license, GPL-2.0-or-later with the exception: you
may copy from them, and then your plugin takes that license too.

## Packaging

A plugin `.zip` holds the plugin's files, either at the top of the zip or in
one top-level folder. These are refused:

- zips over 20 MB, or that unpack to more than 50 MB or 500 files;
- absolute paths, `..`, backslashes or links;
- a missing or invalid `plugin.json`, or a missing entry file.

A plugin is unpacked into a temporary folder and then moved into place, so a
failed install never leaves half a plugin behind. Installing a plugin that is
already installed replaces it (after you confirm), and a running plugin is
restarted on the new code.

## Repository

A repository is an index JSON at an `https://` address. `file://` also works,
for a repository on a USB stick or a shared folder.

```json
{
  "plugins": [
    {
      "id": "mist_button",
      "name": "Mist Button",
      "version": "1.0.0",
      "description": "A big Mist button.",
      "url": "mist_button-1.0.0.zip",
      "sha256": "<sha256 of the zip, 64 hex characters>"
    }
  ]
}
```

- **`url`:** the zip's address, absolute or relative to the index.
- **`sha256` is required.** The download is installed only if its hash
  matches. Compute it with:
  `python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" mist_button-1.0.0.zip`
- **Plain `http://` is refused,** including a redirect to it.
- **Limits:** downloads time out after 15 s, the index can be at most 1 MB,
  and each zip at most 20 MB.

## Code map

| File | What |
|---|---|
| `cnc_ui/plugins/manifest.py` | `plugin.json` parsing, `PERMISSIONS`, `API_VERSION`. |
| `cnc_ui/plugins/installer.py` | Zip checks, install and uninstall, repository index and download. |
| `cnc_ui/plugins/api.py` | `Plugin`, `PluginContext`, `MachineApi` (permission checks). |
| `cnc_ui/plugins/ui_api.py` | `UiApi` (`context.ui`): the app's widgets for plugin pages. |
| `cnc_ui/sidebar_config.py` | The sidebar's buttons: order, shown, plugin sections (`plugin:<id>`). |
| `cnc_ui/widgets/sidebar_settings_page.py` | Settings › Sidebar. |
| `cnc_ui/plugins/manager.py` | `PluginManager`: discovery, enabled state, loading and stopping, error isolation. |
| `cnc_ui/widgets/plugins_page.py` | The Plugins page (one tab per plugin). |
| `cnc_ui/widgets/plugins_settings_page.py` | Settings > Plugins. |
| `examples/plugins/mist_button/` | The example plugin. |
| `examples/plugins/operator_page/` | The example sidebar page (DRO, editor, buttons from `context.ui`). |
| `builtin_plugins/cad_kernel/` | The CAD kernel, built into the app (not installed or enabled) but written as a plugin (`docs/dev/cad-kernel-plugin.md`): a page with a 3D view, a worker process, its own venv. |
| `cnc_ui/design_feed.py` | The designer's current design, for `context.design`. |
| `tests/test_plugins.py` | Tests for the manifest, the installer (unsafe zips, SHA-256), permissions, and the Mist Button plugin. |

To grow the API, add a method to `MachineApi` that checks a permission, add
that permission to `PERMISSIONS`, and document it here. Raise `API_VERSION`
only for changes that break existing plugins.
