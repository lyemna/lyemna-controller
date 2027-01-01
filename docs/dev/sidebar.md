# Sidebar: custom buttons and plugin pages

The sidebar's buttons are not fixed. The operator chooses which sections
show, and in what order, in **Settings › Sidebar**. A plugin can add a
section of its own (`Plugin.create_sidebar_page`), built from the app's
widgets through `context.ui`.

## Files

| File | What |
|---|---|
| `cnc_ui/sidebar_config.py` (no Qt widgets) | The layout model: `BUILTIN_SECTIONS` (id, icon; the default order), `check_layout`, `merge`, `shown_sections`, `place` (a drop: shown at an index among the drawn buttons), `move`, `set_shown`, `load` / `save` (QSettings `interface/sidebar`, JSON). |
| `cnc_ui/widgets/sidebar.py` | `SideBarWidget(sections=...)`, `set_sections([(id, label, icon)])` (icon: an app icon file or a `QIcon`), `active_section()`, `label()`. |
| `cnc_ui/widgets/sidebar_settings_page.py` | Settings › Sidebar in two parts: SIDEBAR (`_SidebarColumn`, a copy of the sidebar: tap a tile to take it out, drag to move, a line where a drop lands) and AVAILABLE (`_AvailableArea`, the sections not shown, a grid: tap adds at the bottom, drag to a spot; a drop here takes a button out). Both parts are drop zones (`_zone_style`: idle / ready / over; the page lights them in `_drag_started`, AVAILABLE only for a sidebar button that may leave). Tiles (`_Tile`) start a `QDrag` past the start distance (touch comes as mouse events); the page is not redrawn while a drag runs (`_drag_started` / `_drag_finished`, the redraw waits for `exec()` to return, so the dragged tile is never deleted under it). `add(section, index)` / `remove(section)` are what taps and drops call. `reset()` is called by the Settings panel's Reset to Default (`settings_dialog._resets`). `set_sections(layout, available)` in, `layoutChanged(list)` out. |
| `cnc_ui/widgets/stackside.py` | `add_section_page(id, page)`, `remove_section_page(id)`, `has_section`, `current_section`. Pages are kept by section id → scroll area, not by stack index, since plugin pages come and go. |
| `cnc_ui/plugins/ui_api.py` | `UiApi` (`context.ui`): the app's widgets for plugin pages. |
| `cnc_ui/main_window.py` | The wiring (below). |
| `examples/plugins/operator_page/` | The example page plugin. |
| `tests/test_sidebar_plugins.py` | Tests for all of the above. |

## The layout

A list of `{"id": section, "shown": bool}`. A section id is a built-in
section's name (`"Machine"`) or `"plugin:<plugin id>"`.

- **Checked on load** (`check_layout`): a list of at most 100 entries,
  known ids only (built-in names, `plugin:` + a valid plugin id), no
  repeats, `shown` a bool. A bad saved value gives the default layout,
  never an empty sidebar.
- **Settings is locked shown** (`LOCKED`): it is the only way back to
  this setting. `check_layout`, `set_shown` and the page force it.
- **Unavailable sections are kept** (`merge`): a plugin switched off
  keeps its entry and place, so its button comes back there. HAL keeps
  its entry where the HAL editor is off. They are only left out when
  drawn (`shown_sections`) and listed (the settings page).
- **New sections** (`merge`): a built-in section missing from an older
  saved layout goes after the built-in section before it in the default
  order; a new plugin page goes before Settings.
- **Move** steps over unavailable entries, so one tap always passes a
  visible row.

Applied at once, not at the dialog's Save (like Settings › Plugins): the
operator sees the sidebar change behind the overlay.

## Main window

- `_sidebar_layout` (loaded once in `__init__`, kept across rebuilds),
  `_sidebar_pages` ({plugin id: page}, made again by each `_build_ui`).
- `_available_sections()`: the built-in sections (HAL where the HAL
  editor is on) and the running plugins' pages (manifest name, plugin
  icon). `_sidebar_sections()` merges the layout over them; the sidebar is
  built with it, and `_refresh_sidebar()` sets it again after any change.
- `PluginManager.activated` → `_attach_sidebar_page`: `create_sidebar_page`
  in a hidden holder (a failure halfway leaves nothing loose), then
  `stackside.add_section_page("plugin:<id>", page)`. `deactivated` →
  `_detach_sidebar_page`: `page.shutdown()`, back to Machine if it was
  open, `remove_section_page`, `deleteLater`.
- Before a rebuild and at exit: `_shutdown_sidebar_pages()` (each page's
  `shutdown()`), like the Design plugins' widgets.
- `_on_section_selected` calls each plugin page's `set_active(bool)`.
  A plugin section's left view is the 3D viewport, like Machine.
- `"page_layout": "full"` (manifest, `PAGE_LAYOUTS`): `_apply_full_page()`
  (from `_on_section_selected` and `_on_interp_idle`) hides
  `left_container` (3D view + Spindle / Feed / Main) and lets
  `right_container` take any width; `_full_page` blocks
  `_apply_pages_width` meanwhile. Not while a program runs (Pause / Stop
  must stay at hand, as `_update_fixedside` does for Design), not in the
  3D view's fullscreen; reset by each `_build_ui`. In portrait the
  pages already have the width, only the view goes.
- A rebuild restores the open section when the stack still has it
  (`has_section`), so an open plugin page stays open across a theme
  change.
- `SideBarWidget.set_active_section(name)` with no button for `name` (a
  hidden section opened from F-keys or the top bar) unchecks them all.

## Height

The window's minimum height comes from the sidebar (792 px). With more
than 13 buttons they share the same room (`_BUTTONS_ROOM` = 13 x 48 plus
gaps), down to 34 px each (`_TOUCH_MIN_HEIGHT`); only past about 18
buttons does the window grow. The portrait row shares its width as
before.

## context.ui

`UiApi(bridge, permissions)`, one per running plugin (closed with it).
Each call imports the widget module at the call, so a page made after a
theme change (`theme_reload` reloads the widget modules) gets the new
colours. Machine widgets are bound here, so the plugin never holds the
bridge:

- `position_dro()`: needs `status`; `PositionDRO.bind(bridge, zero=...)`
  shows its Zero buttons (`bridge.zero_axis`, G10 L20: it writes the
  work offset) only with `mdi`.
- `gcode_editor()`, `button()`, `action_button()`, `label()`, `icon()`,
  `colors()`, `style()`, `confirm()`, `info()`, `error()`: no permission;
  their values are checked (kinds, icon names without folders, text
  length, sizes).

Anything that moves the machine stays a `context.machine` call, after
`ui.confirm()`.

## Ideas for later

- Settings › Sidebar: a custom label per button; scroll the SIDEBAR part while dragging near its edge.
- More `context.ui` widgets: the jog panel (with a `jog` permission),
  the spindle and feed overrides, the 3D view.
