# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The HAL section (sidebar, experimental): the machine's HAL wiring as
nodes and wires on the canvas (hal_node_canvas.py, the left column while
this section is open), edited here and saved back to HAL files.

Top: Open machine HAL (every HAL file of the ini, in load order) or Open
HAL file… (one .hal), Save (over the files, each old one kept as .bak)
and Save as… (a new .hal), Undo and Revert, and the files read.
Then Live values (the running HAL's types, directions and values, read
through the bridge each second) and two tabs. Graph: the library of
components to add (as a 3D program's asset browser: categories, then
the components with what they do), the selected node, pin or signal,
and the problems HAL would report (two writers, mismatched types, a pin
on two signals...). HAL tree: every component, pin, parameter, signal,
function and thread, as Halshow (hal_browser.py), to watch, test and add
to the graph.

Run (no running HAL here: Windows, a Pi without realtime): the graph run
period by period (hal_graph.HalSimulator), its values on the cards, the
wires and the Monitor nodes; values set while it runs (double tap, Press /
Set 1 / Set 0 on an Input) stay in the run, not in the files. HAL
commands: each button's and menu entry's halcmd line in its tooltip.

Safety: nothing here changes the running HAL. A saved file takes effect
at the next LinuxCNC start; on a real machine check it before then. The
UI is not a safety device.
"""

from functools import partial
from pathlib import Path

from PySide6.QtCore import QMimeData, QPointF, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QTabWidget,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import hal_catalog, hal_examples, hal_graph, hal_hints, interface_config
from ..theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    PANEL_BG,
    STATUS_HIGH,
    STATUS_MID,
    TEXT_COLOR,
    TEXT_MUTED,
    TAB_STYLE,
    TEXT_STRONG,
    TOGGLE_STYLE,
    scrollbar_style,
)
from .hal_browser import HalBrowser
from .hal_graph_tabs import HalGraphTabs
from .hal_selection_panel import HalSelectionPanel
from .hal_text_view import HalTextView
from .file_browser_dialog import FileBrowserDialog
from .hal_node_canvas import component_type, type_icon
from .hal_pin_dialog import PinChooserDialog
from .message_dialog import ask_choice, ask_confirm, ask_text, show_info, show_warning

_BUTTON_H = 38
_LIVE_MS = 1000
# The signal values for the moving wires and Monitor nodes: read straight
# from HAL's shared memory (bridge.read_hal_signals, ~0.3 ms) this often
# while the page shows and Live values is on; the halcmd snapshot above
# stays once a second (pins, types, the tree).
_FAST_MS = 100
# Run: one simulated period this often (hal_graph.HalSimulator), and how
# long Press holds an Input at 1.
_RUN_MS = 50
_PRESS_S = 0.3
LAYOUT_FILE = "hal_nodes.json"
_MAX_LAYOUTS = 50
_LIST_STYLE = (
    f"QListWidget {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    " border-radius: 4px; font-size: 13px; }"
    "QListWidget::item { padding: 6px 4px; min-height: 22px; }"
    f"QListWidget::item:selected {{ background-color: {ACCENT}; color: {TEXT_STRONG}; }}"
) + scrollbar_style()
_EDIT_STYLE = (
    f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER};"
    f" border-radius: 4px; padding: 4px 8px; font-size: 14px; }}"
    f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
)
_BOX_STYLE = f"QFrame#halBox {{ background-color: {PANEL_BG}; border: 1px solid {BORDER}; border-radius: 6px; }}"
_ALL, _INPUTS, _OUTPUTS, _UI = "All", "Inputs", "Outputs", "UI buttons"


class _LibraryList(QListWidget):
    """The library's nodes, draggable onto the canvas (hal_graph.NODE_MIME,
    the item's (kind, comp / type))."""

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setDefaultDropAction(Qt.CopyAction)

    def mimeTypes(self):
        return [hal_graph.NODE_MIME]

    def supportedDropActions(self):
        return Qt.CopyAction

    def mimeData(self, items):
        what = items[0].data(Qt.UserRole) if items else None
        if not what:
            return None
        data = QMimeData()
        data.setData(hal_graph.NODE_MIME, hal_graph.encode_dropped_node(*what))
        return data


def _heading(text):
    label = QLabel(text)
    label.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px; font-weight: 700;")
    return label


def _caption(text, color=TEXT_MUTED):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {color}; font-size: 12px;")
    return label


def _button(text, slot, style=BUTTON_STYLE):
    button = QPushButton(text)
    button.setMinimumHeight(_BUTTON_H)
    button.setStyleSheet(style)
    button.clicked.connect(slot)
    return button


def _box():
    frame = QFrame()
    frame.setObjectName("halBox")
    frame.setStyleSheet(_BOX_STYLE)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(10, 8, 10, 10)
    layout.setSpacing(6)
    return frame, layout


def load_layouts(path):
    """{document key: layout} from hal_nodes.json (see hal_graph.clean_layout)."""
    import json  # noqa: PLC0415

    try:
        if Path(path).stat().st_size > hal_graph.MAX_FILE_BYTES:
            return {}
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    layouts = data.get("layouts") if isinstance(data, dict) else None
    if not isinstance(layouts, dict):
        return {}
    return {k: hal_graph.clean_layout(v) for k, v in list(layouts.items())[:_MAX_LAYOUTS]
            if isinstance(k, str) and len(k) <= 120}


def save_layouts(path, layouts):
    import json  # noqa: PLC0415

    data = {"version": 1, "layouts": {k: hal_graph.clean_layout(v) for k, v in list(layouts.items())[:_MAX_LAYOUTS]}}
    hal_graph.write_atomic(path, json.dumps(data, indent=1) + "\n")


class HalNodesPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge = None
        self._canvas = None
        self._doc = None
        self._key = "machine"          # the layout's key: "machine" or a file name
        # The open graphs, one per tab: {"key", "doc", "view"} (view: the
        # canvas's zoom / pan / open container when it was left, None = fit).
        self._open = []
        self._current = -1
        # Above the canvas in the left column (main_window puts it there).
        self.graph_tabs = HalGraphTabs()
        self.graph_tabs.currentChanged.connect(self._switch_tab)
        self.graph_tabs.closeRequested.connect(self.close_tab)
        self._layouts = {}
        self._add_at = None            # where the Nodes Commander adds (scene x, y)
        self._live_on = True
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(_LIVE_MS)
        self._live_timer.timeout.connect(self._request_live)
        self._fast_timer = QTimer(self)
        self._fast_timer.setInterval(_FAST_MS)
        self._fast_timer.timeout.connect(self._read_fast)
        self._sim = None               # hal_graph.HalSimulator while Run is on
        self._press_left = {}          # {Input pin: periods it stays pressed}
        # Run: the UI buttons the graph's halui pins press (main_window,
        # hal_hints.UI_PINS) and their last values, for the rising edge.
        self._ui_actions = {}
        self._ui_last = {}
        self._panel_for = (None, None)  # what the selection panel shows
        self._run_timer = QTimer(self)
        self._run_timer.setInterval(_RUN_MS)
        self._run_timer.timeout.connect(self._run_step)
        self._commands_on = interface_config.load_hal_commands()
        self._loading_example = None     # the example halcmd is loading now

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(8)
        title = QHBoxLayout()
        title.addWidget(_heading("HAL connections"))
        badge = QLabel("EXPERIMENTAL")
        badge.setStyleSheet(f"color: {STATUS_MID}; font-size: 11px; font-weight: 700;")
        title.addWidget(badge)
        title.addStretch(1)
        root.addLayout(title)
        root.addWidget(_caption("Saved files take effect at the next LinuxCNC start; "
                                "nothing here changes the running machine."))

        # -- files
        files, files_layout = _box()
        row = QHBoxLayout()
        row.addWidget(_button("Open machine HAL", self.open_machine))
        row.addWidget(_button("Open HAL file…", self.open_file_dialog))
        row.addWidget(_button("New HAL file…", self.new_file_dialog))
        files_layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(_button("Load HAL file as container…", self.load_container_dialog))
        # Linked: the file stays its own HALFILE (TWOPASS), not copied in.
        row.addWidget(_button("Link HAL file as container…", self.link_container_dialog))
        files_layout.addLayout(row)
        row = QHBoxLayout()
        # Developer mode (Settings › Interface): the HAL examples, to open
        # or to load into the running HAL.
        self._examples_btn = _button("Examples…", self.examples_dialog)
        row.addWidget(self._examples_btn)
        # Only ever hidden here: showing a widget that has no parent yet
        # opens it as a window of its own (an empty "main.py" window).
        if not interface_config.load_developer_mode():
            self._examples_btn.hide()
        files_layout.addLayout(row)
        row = QHBoxLayout()
        self._save_btn = _button("Save", self.save)
        self._save_as_btn = _button("Save as…", self.save_as)
        self._undo_btn = _button("Undo", self.undo)
        self._revert_btn = _button("Revert", self.revert)
        for button in (self._save_btn, self._save_as_btn, self._undo_btn, self._revert_btn):
            row.addWidget(button)
        files_layout.addLayout(row)
        # The machine's HAL files, one a line: read at a glance, so in the
        # text colour and larger than the grey captions.
        self._files_label = QLabel("")
        self._files_label.setWordWrap(True)
        self._files_label.setStyleSheet(f"color: {TEXT_COLOR}; font-size: 14px;")
        files_layout.addWidget(self._files_label)
        root.addWidget(files)

        # -- live
        live, live_layout = _box()
        row = QHBoxLayout()
        self._live_btn = _button("Live values", self._toggle_live, TOGGLE_STYLE)
        self._live_btn.setCheckable(True)
        self._live_btn.setChecked(True)
        row.addWidget(self._live_btn)
        self._live_label = _caption("")
        row.addWidget(self._live_label, stretch=1)
        live_layout.addLayout(row)
        # Run the graph here, without LinuxCNC (hal_graph.HalSimulator).
        row = QHBoxLayout()
        self._run_btn = _button("▶ Run", self._toggle_run, TOGGLE_STYLE)
        self._run_btn.setCheckable(True)
        self._run_btn.setToolTip("Run the graph here without LinuxCNC: toggles, timers and generators "
                                 "work, values show on the nodes, wires and Monitor nodes")
        row.addWidget(self._run_btn)
        self._reset_btn = _button("Reset", self._reset_run)
        self._reset_btn.setToolTip("Start the run again: every component back to its start state")
        row.addWidget(self._reset_btn)
        self._run_label = _caption("")
        row.addWidget(self._run_label, stretch=1)
        live_layout.addLayout(row)
        row = QHBoxLayout()
        self._commands_btn = _button("HAL commands", self._toggle_commands, TOGGLE_STYLE)
        self._commands_btn.setCheckable(True)
        self._commands_btn.setChecked(self._commands_on)
        self._commands_btn.setToolTip("Show the halcmd command of each button and menu entry in its tooltip")
        row.addWidget(self._commands_btn)
        row.addWidget(_caption("In the tooltips: the halcmd line each action stands for."), stretch=1)
        live_layout.addLayout(row)
        root.addWidget(live)

        # Graph | HAL tree
        self._tabs = QTabWidget()
        self._tabs.setStyleSheet(TAB_STYLE)
        graph_tab = QWidget()
        graph_layout = QVBoxLayout(graph_tab)
        graph_layout.setContentsMargins(0, 6, 0, 0)
        graph_layout.setSpacing(8)
        self._tabs.addTab(graph_tab, "Graph")
        self.browser = HalBrowser()
        self._tabs.addTab(self.browser, "HAL tree")
        # The open file as HAL text, coloured (what Save would write): a
        # panel left of the graph (main_window puts it there), shown by
        # the graph tab bar's toggle.
        self.text_view = HalTextView()
        self._text_shown = interface_config.load_hal_text_panel()
        # No parent until main_window puts it beside the graph: only hide
        # it here, as showing it now would open it as its own window.
        if not self._text_shown:
            self.text_view.hide()
        self.graph_tabs.set_panels(self._text_shown, True)
        self.graph_tabs.textToggled.connect(self.set_text_shown)
        self._tabs.currentChanged.connect(self._on_tab)
        root.addWidget(self._tabs)

        # -- library
        library, lib_layout = _box()
        lib_layout.addWidget(_heading("Add a node"))
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search components")
        self._search.setMinimumHeight(_BUTTON_H)
        self._search.setStyleSheet(_EDIT_STYLE)
        self._search.textChanged.connect(self._fill_library)
        lib_layout.addWidget(self._search)
        panes = QHBoxLayout()
        self._categories = QListWidget()
        self._categories.setStyleSheet(_LIST_STYLE)
        self._categories.setFixedWidth(150)
        for name in (_ALL, _INPUTS, _OUTPUTS, _UI, *hal_catalog.CATEGORIES):
            self._categories.addItem(name)
        self._categories.setCurrentRow(0)
        self._categories.currentRowChanged.connect(self._fill_library)
        panes.addWidget(self._categories)
        self._items = _LibraryList()
        self._items.setStyleSheet(_LIST_STYLE)
        self._items.setIconSize(QSize(18, 18))
        self._items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._items.setTextElideMode(Qt.ElideRight)
        # Drag one onto the view to add it there; a double tap adds it in
        # the middle; a tap only adds after the Nodes Commander.
        self._items.itemClicked.connect(self._library_tapped)
        self._items.itemDoubleClicked.connect(self._add_from_library)
        panes.addWidget(self._items, stretch=1)
        lib_layout.addLayout(panes)
        self._categories.setFixedHeight(300)
        self._items.setFixedHeight(300)
        lib_layout.addWidget(_caption("Drag one onto the view to add it there (double-tap: in the "
                                      "middle). On the view: right-click or hold a finger for the Add menu."))
        graph_layout.addWidget(library)

        # -- selection: a panel floating over the graph (bind puts it on the
        # canvas), its values and buttons; hidden with nothing selected.
        self.selection_panel = HalSelectionPanel()
        self.selection_panel.hide()
        self.selection_panel.closeRequested.connect(self._clear_selection)
        self._sel_title = self.selection_panel.title
        self._sel_text = self.selection_panel.text
        self._sel_buttons = self.selection_panel.buttons

        # -- problems
        problems, prob_layout = _box()
        self._problems_title = _heading("Problems")
        prob_layout.addWidget(self._problems_title)
        self._problems = QListWidget()
        self._problems.setStyleSheet(_LIST_STYLE)
        self._problems.setWordWrap(True)
        self._problems.setFixedHeight(180)
        self._problems.itemClicked.connect(self._select_problem)
        prob_layout.addWidget(self._problems)
        graph_layout.addWidget(problems)
        graph_layout.addStretch(1)
        root.addStretch(1)
        self._fill_library()
        self._update_buttons()

    # -- binding --------------------------------------------------------------

    def bind(self, bridge, canvas):
        self._bridge = bridge
        self._canvas = canvas
        canvas.add_overlay(self.selection_panel)
        bridge.halSnapshotRead.connect(self._on_live)
        bridge.halFileLoaded.connect(self._on_example_loaded)
        canvas.connectRequested.connect(self._connect)
        canvas.joinRequested.connect(self._join)
        canvas.actionRequested.connect(self._action)
        canvas.addComponentRequested.connect(self._add_component)
        canvas.addSignalNodeRequested.connect(self._add_signal_node)
        canvas.addWiredRequested.connect(self._add_wired)
        canvas.monitorRequested.connect(self._monitor_pin)
        canvas.portRequested.connect(self._make_port)
        canvas.removeNodesRequested.connect(self._remove_nodes)
        canvas.commanderRequested.connect(self._commander)
        canvas.pinsDropped.connect(self._drop_pins)
        canvas.valueEdited.connect(self._value_edited)
        canvas.nodeDropped.connect(self._node_dropped)
        canvas.selectionChanged.connect(self._show_selection)
        canvas.layoutChanged.connect(self._save_layout)
        canvas.set_command_hint(self._command_hint if self._commands_on else None)
        self.browser.bind(bridge)
        self.browser.addToGraphRequested.connect(self._show_pins)
        self.browser.goToRequested.connect(self._go_to)
        self.browser.watchChanged.connect(self._save_watch)
        self.browser.showAllChanged.connect(self._save_show_all)
        self._layouts = load_layouts(self._layout_path())
        self.open_machine(confirm=False)

    def _config_dir(self):
        return Path(self._bridge.ini_path).parent

    def _layout_path(self):
        return self._config_dir() / LAYOUT_FILE

    def _layout(self):
        return self._layouts.setdefault(self._key, hal_graph.clean_layout({}))

    def _save_layout(self):
        if self._canvas is None:
            return
        self._layouts[self._key] = self._canvas.layout()
        if self._doc is not None:
            self._layouts[self._key]["outputs"] = list(self._doc.outputs)
            self._layouts[self._key]["extra_pins"] = list(self._doc.extra)
        try:
            save_layouts(self._layout_path(), self._layouts)
        except OSError as exc:
            self._live_label.setText(f"Layout not saved: {exc.strerror or exc}")

    def showEvent(self, event):
        super().showEvent(event)
        if self._live_on:
            self._request_live()
            self._live_timer.start()
            self._fast_timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._live_timer.stop()
        self._fast_timer.stop()
        # Leaving the page: tests on the running HAL ask again next time.
        self.browser.disarm()

    def _on_tab(self, _index):
        self._request_live()
        self._fill_browser()
        self._fill_text()

    def _text_open(self):
        return self._text_shown

    def set_text_shown(self, on):
        """The HAL text panel (graph tab bar toggle), remembered."""
        self._text_shown = bool(on)
        self.text_view.setVisible(self._text_shown)
        self.graph_tabs.set_panels(self._text_shown, self.graph_tabs.pages_btn.isChecked())
        interface_config.save_hal_text_panel(self._text_shown)
        self._fill_text()

    def _fill_text(self):
        """The HAL text tab follows the open graph (only while it shows:
        a graph edit doesn't re-colour a hidden file)."""
        if not self._text_open():
            return
        self.text_view.set_document(self._doc)
        if self._doc is not None and self._canvas is not None:
            self.text_view.show_selection(*self._canvas.selected(), self._doc.graph())

    def _tree_open(self):
        return self._tabs.currentWidget() is self.browser

    # -- documents ----------------------------------------------------------

    # Each open graph has a tab (graph_tabs): opening one that is open
    # already switches to its tab; the others keep their changes, undo and
    # view while another is shown.

    def _tab_index(self, key):
        return next((i for i, entry in enumerate(self._open) if entry["key"] == key), -1)

    def _tab_name(self, key):
        return "Machine HAL" if key == "machine" else key

    def _tab_tooltip(self, entry):
        return "\n".join(str(f.path) if getattr(f, "path", None) else f.label for f in entry["doc"].files)

    def _leave_current(self):
        """Keep the shown graph's layout and view before another is shown
        (a run stops: it runs the graph it was started on)."""
        self._stop_run()
        if 0 <= self._current < len(self._open) and self._canvas is not None:
            self._save_layout()
            self._open[self._current]["view"] = self._canvas.view_state()

    def _add_tab(self, key, doc):
        """Show `doc` (just opened as `key`) in a new tab."""
        self._open.append({"key": key, "doc": doc, "view": None})
        entry = self._open[-1]
        self.graph_tabs.add_tab(self._tab_name(key), self._tab_tooltip(entry), bool(doc.changed_files()))
        self._activate(len(self._open) - 1)

    def _activate(self, index):
        entry = self._open[index]
        self._current = index
        self._key, self._doc = entry["key"], entry["doc"]
        self.graph_tabs.set_current(index)
        self.browser.set_watch(self._layout()["watch"])
        self.browser.set_show_all(self._layout()["tree_all"])
        self._show_document(fit=entry["view"] is None)
        if entry["view"] is not None:
            self._canvas.view_state(entry["view"])
        self._request_live()

    def _switch_tab(self, index):
        """A tab was picked: show its graph."""
        if index == self._current or not 0 <= index < len(self._open):
            return
        self._leave_current()
        self._activate(index)

    def _switch_to(self, key):
        """Show the tab of `key` when it is open; False when it isn't."""
        index = self._tab_index(key)
        if index < 0:
            return False
        self._switch_tab(index)
        return True

    def close_tab(self, index):
        """Close tab `index` (its ✕): asks first when it has changes that
        aren't saved. Closing the last one opens the machine HAL again,
        as read from its files."""
        if not 0 <= index < len(self._open):
            return
        entry = self._open[index]
        changed = entry["doc"].changed_files()
        if changed:
            names = ", ".join(entry["doc"].files[i].label for i in changed)
            if not ask_confirm(self, "Close graph", f"{names} has changes that aren't saved. Close it and "
                               "drop them?", confirm="Close", cancel="Keep", destructive=True):
                return
        if index == self._current:
            self._save_layout()
        self._open.pop(index)
        self.graph_tabs.remove_tab(index)
        if not self._open:
            self._current = -1
            self._doc = None
            self.open_machine()
        elif index == self._current:
            self._current = -1
            self._activate(min(index, len(self._open) - 1))
        else:
            if index < self._current:
                self._current -= 1
            self.graph_tabs.set_current(self._current)

    def open_documents(self):
        """[(key, document)] of the open tabs, in order."""
        return [(entry["key"], entry["doc"]) for entry in self._open]

    def unsaved(self):
        """The names of the open graphs with changes that aren't saved."""
        return [self._tab_name(entry["key"]) for entry in self._open if entry["doc"].changed_files()]

    def confirm_leave(self):
        """Before the window closes: True when no open graph has changes
        that aren't saved, or the user drops them."""
        names = self.unsaved()
        if not names:
            return True
        return ask_confirm(self, "Unsaved HAL changes", f"Not saved: {', '.join(names)}. Close and drop "
                           "these changes?", confirm="Drop", cancel="Keep", destructive=True)

    def _update_tabs(self):
        for i, entry in enumerate(self._open):
            self.graph_tabs.set_tab(i, self._tab_name(entry["key"]), self._tab_tooltip(entry),
                                    bool(entry["doc"].changed_files()))

    def open_machine(self, confirm=True):
        """Show the machine HAL: its tab when it is open, else a new tab."""
        if self._switch_to("machine"):
            return
        self._leave_current()
        key = self._key
        self._key = "machine"
        try:
            doc = hal_graph.HalDocument.open_machine(self._bridge.ini_path, self._layout()["outputs"],
                                                     self._layout()["extra_pins"])
        except (hal_graph.HalEditError, OSError) as exc:
            self._key = key
            show_warning(self, "Open machine HAL", str(exc))
            return
        self._add_tab("machine", doc)

    def open_file_dialog(self):
        dialog = FileBrowserDialog(self, nc_root=self._config_dir(), title="Open HAL file", extensions=(".hal",),
                                   confirm="Open", copy_from_usb=False, root_label="Machine config",
                                   root_folders=False, new_files=False)
        if dialog.exec() and dialog.chosen_path:
            self.open_file(dialog.chosen_path)

    # -- examples (Developer mode) ---------------------------------------------

    def set_developer_mode(self, on):
        """Settings › Interface › Developer mode, saved: the Examples button
        shows or hides at once."""
        self._examples_btn.setVisible(bool(on))

    def _running_ini(self):
        # Loading goes into the HAL running now: its ini, not the tab's.
        return Path(self._bridge.ini_path)

    def _example_problem(self, example):
        bridge = self._bridge
        running = bridge is not None and not bridge.is_simulated
        return hal_examples.load_problem(
            example, self._running_ini(), linuxcnc_running=running,
            program_idle=bridge is not None and bridge.interp_idle,
            exists=bridge.hal_component_exists if running else None)

    def examples_dialog(self):
        from .hal_examples_dialog import HalExamplesDialog  # noqa: PLC0415 - Developer mode only
        ini = self._running_ini()
        dialog = HalExamplesDialog(self, hal_examples.list_examples(), self._example_problem,
                                   lambda example: hal_examples.loaded_at_start(example, ini))
        if not dialog.exec() or dialog.chosen is None:
            return
        example = dialog.chosen
        if dialog.action == "open":
            self.open_file(example.hal)
        elif dialog.action == "load":
            self.load_example(example)

    def load_example(self, example):
        """Add the example to the running HAL after a confirmation, then
        open it as nodes (with Live values its wires move). halcmd's
        answer comes in _on_example_loaded."""
        problem = self._example_problem(example)
        if problem:
            show_warning(self, "Load into running HAL", problem)
            return
        if not ask_confirm(
                self, "Load into running HAL",
                f"Add {example.hal.name} to the running HAL?\n\n"
                "It stays until LinuxCNC stops, and it can change what buttons and outputs do "
                "(read its README first). If a line fails, halcmd stops there and the lines "
                "before it stay loaded: restart LinuxCNC to undo it.",
                confirm="Load", cancel="Cancel"):
            return
        try:
            self._bridge.load_hal_file(example.hal)
        except hal_graph.HalEditError as exc:
            show_warning(self, "Load into running HAL", str(exc))
            return
        self._loading_example = example

    def _on_example_loaded(self, text, ok):
        example, self._loading_example = self._loading_example, None
        if example is None:
            return
        if not ok:
            show_warning(self, "Load into running HAL", f"{example.hal.name} didn't load:\n\n{text[:2000]}")
            return
        show_info(self, "Load into running HAL",
                  f"{example.hal.name} is loaded until LinuxCNC stops. To load it at every start, "
                  f"add it to the ini:\nPOSTGUI_HALFILE = examples/hal/{example.name}/{example.hal.name}")
        self.open_file(example.hal)

    def load_container_dialog(self):
        """Load another HAL file's nodes into the open one, as a container
        (HalDocument.import_file): its Input / Output nodes stay outside,
        wired to the container's ports."""
        if self._doc is None:
            return
        dialog = FileBrowserDialog(self, nc_root=self._config_dir(), title="Load HAL file as container",
                                   extensions=(".hal",), confirm="Load", copy_from_usb=False,
                                   root_label="Machine config", root_folders=True, new_files=False)
        dialog._new_folder_btn.setVisible(False)       # pick a file, don't make folders here
        if dialog.exec() and dialog.chosen_path:
            self.load_container(dialog.chosen_path)

    def load_container(self, path):
        path = Path(path)
        if self._canvas.inside() is not None:
            self._canvas.leave_container()
        try:
            new, kept = self._doc.import_file(path)
        except (hal_graph.HalEditError, OSError) as exc:
            show_warning(self, "Load HAL file as container", str(exc))
            return
        if not new:
            show_info(self, "Load HAL file as container", f"{path.name} has no nodes to load.")
            return
        self._sync_outputs()
        self._refresh()
        self._place_container(new, path.stem)
        if kept:
            show_info(self, "Load HAL file as container",
                      f"{path.name} also loads {', '.join(kept[:6])}: kept by name (the machine HAL must load "
                      "them; they aren't components the node page can add).")

    def link_container_dialog(self):
        """Link a HAL file to the machine as a container: it stays its own
        [HAL] HALFILE (TWOPASS), a module other machines can share, instead
        of being copied into the open file (hal_graph.plan_link)."""
        if self._doc is None or self._key != "machine" or self._doc.ini_path is None:
            show_info(self, "Link HAL file as container",
                      "A file is linked to the machine: open the machine HAL first (Open machine HAL).")
            return
        dialog = FileBrowserDialog(self, nc_root=self._config_dir(), title="Link HAL file as container",
                                   extensions=(".hal",), confirm="Link", copy_from_usb=False,
                                   root_label="Machine config", root_folders=True, new_files=False)
        dialog._new_folder_btn.setVisible(False)       # pick a file, don't make folders here
        if dialog.exec() and dialog.chosen_path:
            self.link_container(dialog.chosen_path)

    def link_container(self, path):
        """Show what linking `path` changes, write it after a confirmation,
        then read the machine again with the file's nodes as a container."""
        path = Path(path)
        try:
            plan = hal_graph.plan_link(self._doc, path)
        except (hal_graph.HalEditError, OSError) as exc:
            show_warning(self, "Link HAL file as container", str(exc))
            return
        text = (f"Link {path.name} to the machine as its own HAL file? These change, each old file kept "
                "beside it as .bak:\n\n" + "\n".join("• " + c for c in plan.changes()))
        if plan.notes:
            text += "\n\n" + "\n".join(plan.notes)
        text += ("\n\nIt takes effect at the next LinuxCNC start: check that it starts, and the machine "
                 "with its power off, before running it.")
        if not ask_confirm(self, "Link HAL file as container", text, confirm="Link", cancel="Cancel"):
            return
        try:
            hal_graph.apply_link(plan)
        except (hal_graph.HalEditError, OSError) as exc:
            show_warning(self, "Link HAL file as container", f"Not linked: {exc}")
            return
        if not self._reload_machine():
            return
        index = next((i for i, f in enumerate(self._doc.files)
                      if f.path and Path(f.path).resolve() == plan.path), None)
        graph = self._doc.graph()
        new = [n for n, node in graph.nodes.items() if index is not None and node.file == index]
        if new:
            self._place_container(new, path.name)

    def _reload_machine(self):
        """Read the machine's files again into its tab (after a link)."""
        index = self._tab_index("machine")
        try:
            doc = hal_graph.HalDocument.open_machine(self._bridge.ini_path, self._layout()["outputs"],
                                                     self._layout()["extra_pins"])
        except (hal_graph.HalEditError, OSError) as exc:
            show_warning(self, "Open machine HAL", str(exc))
            return False
        self._leave_current()
        self._open[index]["doc"] = doc
        self._current = -1
        self._activate(index)
        return True

    def _place_container(self, new, title):
        """Make the nodes `new` one container titled `title` in the middle
        of the view, with their Input nodes at its left and Output nodes
        at its right."""
        graph = self._doc.graph()
        inner = [n for n in new if not n.startswith(hal_graph.SIG_PREFIX)]
        signals = [n for n in new if n.startswith(hal_graph.SIG_PREFIX)]
        # Its nodes laid out by flow among themselves, then the container
        # card at the middle of the view, its Input nodes at its left and
        # its Output nodes at its right.
        sizes = self._canvas.node_sizes()
        flow = hal_graph.auto_layout(graph, sizes, names=set(inner))
        if flow:
            x0 = min(x for x, _y in flow.values())
            y0 = min(y for _x, y in flow.values())
            centre = self._canvas._view_centre()
            for node, (x, y) in flow.items():
                self._canvas.place(node, centre.x() + x - x0, centre.y() + y - y0)
        self._canvas.set_graph(graph)
        centre = self._canvas._view_centre()
        index = self._canvas.make_container(inner, title=title, at=QPointF(centre.x() - 120, centre.y() - 40),
                                            emit=False) if inner else None
        y_in = y_out = centre.y() - 40
        for name in signals:
            if graph.nodes[name].kind == "input":
                self._canvas.place(name, centre.x() - 420, y_in)
                y_in += 70
            else:
                self._canvas.place(name, centre.x() + 360, y_out)
                y_out += 70
        self._canvas.set_graph(graph)
        self._save_layout()
        if index is not None:
            self._canvas.select("container", str(index))

    def _container_ports(self, index):
        """A container's Ports… list: its nodes' pins; ticked ones are its
        ports. A pin wired across its edge is always a port."""
        canvas = self._canvas
        items = canvas.layout().get("containers", [])
        if not 0 <= index < len(items):
            return
        graph = self._doc.graph()
        members = sorted(canvas._members(index), key=hal_graph.natural_key)
        live = self._doc.live if self._doc.live and self._doc.live.get("full") else None
        inputs, outputs = canvas.container_ports(index)
        crossing = {k[2:] for k, *_r in inputs + outputs if k.startswith("s:")}
        choices = []
        for node in members:
            if node.startswith(hal_graph.SIG_PREFIX):
                continue
            for name, _short, kind, direction, _used in hal_graph.node_pin_choices(graph, node, live):
                pin = graph.pins.get(name)
                wired_across = pin is not None and pin.signal in crossing
                choices.append((name, name, kind, direction, wired_across))
        if not choices:
            show_info(self, "Ports", "The container's nodes have no pins to choose from.")
            return
        shown = {c[0] for c in choices if c[4]} | set(items[index].get("ports", ()))
        dialog = PinChooserDialog(self, items[index]["title"], choices, shown,
                                  hint="Tick a pin to make it an input or output of the container. "
                                       "Pins wired across its edge always are.")
        if not dialog.exec():
            return
        extra = [c[0] for c in choices if c[0] in dialog.chosen and not c[4]]
        missing = [p for p in extra if p not in graph.pins]
        if missing:
            self._doc.show_pins(missing)
            self._sync_outputs()
            self._refresh()
        canvas.set_container_ports(index, extra)
        self._save_layout()

    def new_file_dialog(self):
        """Start a new HAL file next to the ini, built with nodes and
        written by Save (in a new tab)."""

        def check(text):
            name = text.strip()
            if not name.endswith(".hal"):
                name += ".hal"
            if not hal_graph.valid_file_name(name):
                raise ValueError("Letters, digits, - _ and . only.")
            return name

        name = ask_text(self, "New HAL file", f"Name of the new file (in {self._config_dir().name}/)",
                        "my_nodes.hal", validator=check)
        if name is None:
            return
        path = self._config_dir() / name
        if path.exists():
            if ask_confirm(self, "New HAL file", f"{name} exists already. Open it?", confirm="Open",
                           cancel="Cancel"):
                self.open_file(path)
            return
        # The machine it is for: its pins (EtherCAT, drives...) and its
        # load lines come from that machine's HAL, which needn't be the
        # config running now (the simulation has no EtherCAT).
        inis = hal_graph.machine_inis(self._config_dir())
        ini = Path(self._bridge.ini_path)
        if len(inis) > 1:
            labels = []
            for p in inis:
                main = next((v for k, v in hal_graph.read_ini(p).get("HAL", []) if k == "HALFILE"), "")
                labels.append(f"{p.name}" + (f" ({main})" if main else "")
                              + (" - running now" if p.resolve() == ini.resolve() else ""))
            picked = ask_choice(self, "New HAL file", "For which machine?", labels)
            if picked is None:
                return
            ini = inis[labels.index(picked)]
        main = (hal_graph.machine_context(ini) or {}).get("label") or "the machine HAL"
        complete_label = "Complete file (loads what its nodes need)"
        kind = ask_choice(self, "New HAL file", "What kind of file?",
                          [complete_label, f"Add-on (loaded after {main})"])
        if kind is None:
            return
        self.new_file(path, complete=kind == complete_label, machine_ini=ini)

    def _machine_ini(self):
        """The ini whose machine a file on its own goes with: the one
        remembered for it, else the ini that loads it (EL7_machine.hal ->
        lyemna_machine.ini, even while the simulation runs), else the
        config running now."""
        name = self._layout().get("machine_ini")
        if name and (self._config_dir() / name).is_file():
            return self._config_dir() / name
        return hal_graph.ini_for_file(self._config_dir(), self._key) or Path(self._bridge.ini_path)

    def new_file(self, path, complete=False, machine_ini=None):
        key = Path(path).name
        if self._tab_index(key) >= 0:
            # Its name is open in a tab: show that one, don't start over it.
            self._switch_to(key)
            return
        self._leave_current()
        previous = self._key
        try:
            self._key = key
            if machine_ini is not None:
                self._layout()["machine_ini"] = Path(machine_ini).name
            machine = self._machine_ini()
            doc = hal_graph.HalDocument.new_file(path, hal_graph.read_ini(machine),
                                                 self._layout()["outputs"], self._layout()["extra_pins"],
                                                 hal_graph.machine_context(machine), complete=complete)
        except (hal_graph.HalEditError, OSError) as exc:
            self._key = previous
            show_warning(self, "New HAL file", str(exc))
            return
        self._add_tab(key, doc)
        self._save_layout()             # remembers the machine it is for

    def open_file(self, path):
        """Open a HAL file in a new tab (its tab when it is open)."""
        key = Path(path).name
        if self._switch_to(key):
            return
        self._leave_current()
        previous = self._key
        try:
            self._key = key
            machine = self._machine_ini()
            doc = hal_graph.HalDocument.open_file(path, hal_graph.read_ini(machine),
                                                  self._layout()["outputs"], self._layout()["extra_pins"],
                                                  hal_graph.machine_context(machine))
        except (hal_graph.HalEditError, OSError) as exc:
            self._key = previous
            show_warning(self, "Open HAL file", str(exc))
            return
        self._add_tab(key, doc)

    def _show_document(self, fit=False):
        layout = self._layout()
        self._canvas.set_value_room(self._value_room())
        self._canvas.set_graph(self._doc.graph(), layout)
        if fit:
            QTimer.singleShot(0, self._canvas.fit)
        self._refresh()

    def _refresh(self, graph_changed=True):
        if self._canvas is not None:
            self._canvas.set_file_labels([f.label for f in self._doc.files])
        if graph_changed and self._canvas is not None:
            self._canvas.set_graph(self._doc.graph())
        if self._sim is not None:
            # An edit while it runs: the run goes on with the new graph.
            self._sim.set_graph(self._doc.graph())
        elif self._canvas is not None:
            self._canvas.set_values(*self._signal_values())
        changed = set(self._doc.changed_files())
        lines = []
        for i, f in enumerate(self._doc.files):
            state = f.note or ("changed" if i in changed else "read")
            lines.append(f"• {f.label}  —  {state}")
        graph = self._doc.graph()
        lines.append(f"{len(graph.nodes)} nodes, {len(graph.signals)} signals")
        self._files_label.setText("\n".join(lines))
        self._fill_problems(graph)
        self._show_selection(*self._canvas.selected())
        self._update_buttons()
        self._fill_browser()

    def _fill_browser(self):
        if self._doc is None or not self._tree_open():
            return
        live = self._doc.live if self._doc.live and self._doc.live.get("full") else None
        self.browser.set_data(hal_graph.browse_items(self._doc.graph(), live), live is not None)

    def _drop_pins(self, names, x, y):
        """Pins dragged from the HAL tree and dropped on the canvas: their
        node(s) appear where they were dropped (a node already on the graph
        stays where it is and is shown)."""
        before = set(self._doc.graph().nodes)
        added = self._doc.show_pins(names)
        graph = self._doc.graph()
        new = [n for n in graph.nodes if n not in before]
        for node in new:
            self._canvas.place(node, x, y)
            y += 40 + 22 * len(graph.nodes[node].pins)
        if added < len([n for n in names if n not in self._doc.extra]):
            show_info(self, "Add to graph", f"Only the first {hal_graph.MAX_EXTRA_PINS} pins added from "
                                            "the tree are shown.")
        self._unhide(names)
        self._sync_outputs()
        self._refresh()
        self._save_layout()
        if new:
            self._canvas.select("node", new[0])
        elif names:
            self._canvas.go_to("pin", names[0])

    def _unhide(self, names):
        """Pins asked for again (tree, drop) aren't hidden any more."""
        hidden = self._layout().get("hidden_pins", {})
        graph = self._doc.graph()
        for name in names:
            pin = graph.pins.get(name)
            if pin is not None and pin.short in hidden.get(pin.node, ()):
                hidden[pin.node] = [s for s in hidden[pin.node] if s != pin.short]
                if not hidden[pin.node]:
                    del hidden[pin.node]

    def _choose_pins(self, node):
        """The node's Pins… list: show (add) or hide its pins."""
        graph = self._doc.graph()
        if node not in graph.nodes:
            return
        live = self._doc.live if self._doc.live and self._doc.live.get("full") else None
        choices = hal_graph.node_pin_choices(graph, node, live)
        if not choices:
            show_info(self, "Pins", f"{node} has no pins to choose from.")
            return
        hidden = set(self._layout().get("hidden_pins", {}).get(node, ()))
        shown = {p.name for p in graph.nodes[node].pins.values() if p.short not in hidden}
        dialog = PinChooserDialog(self, graph.nodes[node].title, choices, shown)
        if not dialog.exec():
            return
        chosen = dialog.chosen
        add = [name for name, _s, _k, _d, _u in choices if name in chosen and name not in graph.pins]
        drop = [name for name, _s, _k, _d, used in choices if name not in chosen and not used]
        self._doc.show_pins(add)
        self._doc.hide_pins(drop)
        hides = sorted({short for name, short, _k, _d, used in choices if name not in chosen and not used},
                       key=hal_graph.natural_key)
        layout = self._canvas.layout()
        if hides:
            layout.setdefault("hidden_pins", {})[node] = hides
        else:
            layout.setdefault("hidden_pins", {}).pop(node, None)
        self._sync_outputs()
        self._refresh()
        self._save_layout()

    def _signal_values(self):
        """({signal: value}, source) for the Output cards: the
        running HAL's when there is one, else worked out from the files."""
        graph = self._doc.graph()
        if self._doc.live is not None:
            return ({n: s.value for n, s in graph.signals.items() if s.value is not None}, "live")
        return hal_graph.simulate(graph), "sim"

    def _value_edited(self, full, value):
        """A pin's value set in its field on the canvas (double tap); while
        Run is on, in the run only."""
        if self._sim is not None:
            self._run_input(full, value)
            return
        if full in self._doc.graph().pins:
            self._edit(self._doc.set_value, full, value)

    def _hide_pin(self, full):
        """Right-click › Hide pin: an unused pin leaves its card (kept in
        the layout's hidden_pins, so the Pins… list and Show hidden pins
        can bring it back)."""
        graph = self._doc.graph()
        pin = graph.pins.get(full)
        if pin is None or pin.signal is not None or pin.value is not None:
            return
        hidden = self._canvas.layout().setdefault("hidden_pins", {})
        shorts = set(hidden.get(pin.node, ())) | {pin.short}
        hidden[pin.node] = sorted(shorts, key=hal_graph.natural_key)
        self._doc.hide_pins([full])
        self._canvas.select("node", pin.node)
        self._sync_outputs()
        self._refresh()
        self._save_layout()

    def _unhide_pins(self, name, every=False):
        """Show hidden pins again: one (`name` its full name) or, with
        `every`, all of node `name`'s."""
        hidden = self._canvas.layout().setdefault("hidden_pins", {})
        if every:
            node, shorts = name, list(hidden.get(name, ()))
        else:
            node = next((n for n in hidden if name.startswith(n + ".")), None)
            shorts = [name[len(node) + 1:]] if node else []
        if not node or not shorts:
            return
        kept = [s for s in hidden.get(node, ()) if s not in shorts]
        if kept:
            hidden[node] = kept
        else:
            hidden.pop(node, None)
        fulls = [f"{node}.{s}" for s in shorts]
        graph = self._doc.graph()
        self._doc.show_pins([f for f in fulls if f not in graph.pins])
        self._sync_outputs()
        self._refresh()
        self._save_layout()
        if len(fulls) == 1:
            self._canvas.select("pin", fulls[0])

    def _rename_signal(self, name):
        graph = self._doc.graph()
        if name not in graph.signals:
            return

        def check(text):
            text = text.strip()
            if not hal_graph.valid_name(text):
                raise ValueError("Letters, digits, - _ and dots only.")
            if text != name and (text in graph.signals or text in graph.pins):
                raise ValueError(f"{text} is already a signal or a pin.")
            return text
        new = ask_text(self, "Rename signal", f"New name for signal {name}", name, validator=check)
        if new is None or new == name:
            return
        # The wire's rerouters follow the signal to its new name.
        reroutes = self._canvas.layout().setdefault("reroutes", {})
        moved = reroutes.pop(name, None)
        if moved is not None:
            reroutes[new] = moved
        if self._edit(self._doc.rename_signal, name, new) is None:
            if moved is not None:
                reroutes[name] = reroutes.pop(new)
            return
        self._save_layout()
        self._canvas.select("signal", new)

    def _show_pins(self, names):
        added = self._doc.show_pins(names)
        self._unhide(names)
        if added < len([n for n in names if n not in self._doc.extra]):
            show_info(self, "Add to graph", f"Only the first {hal_graph.MAX_EXTRA_PINS} pins added from "
                                            "the tree are shown.")
        self._sync_outputs()
        self._refresh()
        self._save_layout()
        if names:
            self._canvas.go_to("pin", names[0])

    def _go_to(self, kind, name):
        if not self._canvas.go_to(kind, name):
            show_info(self, "Go to node", f"{name} isn't on the graph. Add to graph shows it.")

    def _save_show_all(self, on):
        self._layout()["tree_all"] = bool(on)
        self._save_layout()

    def _save_watch(self, names):
        self._layout()["watch"] = list(names)
        self._save_layout()

    def _update_buttons(self):
        has = self._doc is not None
        self._save_btn.setEnabled(has and bool(self._doc.changed_files()))
        self._save_as_btn.setEnabled(has and any(f.readable for f in self._doc.files))
        self._undo_btn.setEnabled(has and self._doc.can_undo())
        self._revert_btn.setEnabled(has and bool(self._doc.changed_files()))
        self._update_tabs()

    def undo(self):
        self._doc.undo()
        self._sync_outputs()
        self._refresh()

    def revert(self):
        if ask_confirm(self, "Revert", "Drop every change since the files were opened or saved?",
                       confirm="Revert", cancel="Keep", destructive=True):
            self._doc.revert()
            self._refresh()

    def save(self):
        changed = self._doc.changed_files()
        if not changed:
            return
        names = ", ".join(self._doc.files[i].label for i in changed)
        if not ask_confirm(self, "Save HAL files",
                           f"Save {names}?\n\nEach old file is kept beside it as .bak. The changes take "
                           "effect at the next LinuxCNC start: check them before running the machine.",
                           confirm="Save", cancel="Cancel"):
            return
        try:
            for i in changed:
                self._doc.save(i)
        except (OSError, hal_graph.HalEditError) as exc:
            show_warning(self, "Save HAL files", f"Not saved: {exc}")
        self._refresh(graph_changed=False)

    def save_as(self):
        readable = [i for i, f in enumerate(self._doc.files) if f.readable]
        index = readable[0]
        if len(readable) > 1:
            labels = [Path(self._doc.files[i].path).name for i in readable]
            picked = ask_choice(self, "Save as", "Which file?", labels)
            if picked is None:
                return
            index = readable[labels.index(picked)]
        source = Path(self._doc.files[index].path)

        def check(text):
            name = text.strip()
            if not name.endswith(".hal"):
                name += ".hal"
            if not hal_graph.valid_file_name(name):
                raise ValueError("Letters, digits, - _ and . only.")
            return name

        name = ask_text(self, "Save as", f"New name for {source.name} (in {source.parent.name}/)",
                        source.stem + "_nodes.hal", validator=check)
        if name is None:
            return
        target = source.parent / name
        if target.exists() and not ask_confirm(self, "Save as", f"{name} exists. Replace it (kept as .bak)?",
                                               confirm="Replace", cancel="Cancel", destructive=True):
            return
        try:
            written = self._doc.save(index, target)
        except (OSError, hal_graph.HalEditError) as exc:
            show_warning(self, "Save as", f"Not saved: {exc}")
            return
        show_info(self, "Save as", f"Saved {Path(written).name}.\nTo use it, name it in the ini's [HAL] section.")

    # -- live values ----------------------------------------------------------

    def _value_room(self):
        """Whether cards keep room for live values: Live values on and a
        running HAL (not the simulation without LinuxCNC, Windows), or Run."""
        return self._sim is not None or (
            self._live_on and self._bridge is not None and not getattr(self._bridge, "is_simulated", True))

    # -- Run: the graph without LinuxCNC -------------------------------------

    def running(self):
        return self._sim is not None

    def _toggle_run(self):
        if self._run_btn.isChecked():
            self.start_run()
        else:
            self._stop_run()

    def start_run(self):
        """Run the open graph here (no running HAL): every _RUN_MS one
        period of hal_graph.HalSimulator, shown as live values."""
        if self._doc is None or self._canvas is None:
            self._run_btn.setChecked(False)
            return
        if self._loaded_in_running_hal():
            self._run_btn.setChecked(False)
            self._run_label.setText("This HAL is loaded in the running LinuxCNC: Live values "
                                    "show its real values.")
            return
        if self._sim is None:
            self._sim = hal_graph.HalSimulator(self._doc.graph(), _RUN_MS / 1000.0)
        self._press_left = {}
        self._run_btn.setChecked(True)
        self._run_btn.setText("■ Stop")
        self._canvas.set_value_room(True)
        self._canvas.set_values(self._sim.step(), "run")
        self._run_timer.start()
        self._show_run_state()

    def _loaded_in_running_hal(self):
        """True when a component of the open graph is in the running HAL:
        its live values are the real ones, so Run (a simulation) would only
        hide them. A file that isn't loaded (an example, a new file) runs
        here even while LinuxCNC runs: Run never touches the real HAL."""
        live = self._doc.live if self._doc is not None else None
        if not live:
            return False
        live_pins = live.get("pins", {})
        graph = self._doc.graph()
        return any(node.comp is not None and node.loaded
                   and any(pin.name in live_pins for pin in graph.pins.values() if pin.node == name)
                   for name, node in graph.nodes.items())

    def _stop_run(self):
        if self._sim is None:
            return
        self._run_timer.stop()
        self._sim = None
        self._press_left = {}
        self._ui_last = {}
        self._run_btn.setChecked(False)
        self._run_btn.setText("▶ Run")
        self._run_label.setText("")
        if self._canvas is not None:
            self._canvas.set_value_room(self._value_room())
            if self._doc is not None:
                self._canvas.set_values(*self._signal_values())
        self._show_selection(*self._canvas.selected()) if self._canvas is not None else None

    def _reset_run(self):
        if self._sim is None:
            return
        self._sim = hal_graph.HalSimulator(self._doc.graph(), _RUN_MS / 1000.0)
        self._press_left = {}
        self._canvas.set_values(self._sim.step(), "run")

    def set_ui_actions(self, actions):
        """{hal_hints action key: callable}: what a rising edge on a halui
        pin does in Run (Play, Stop, Home all...)."""
        self._ui_actions = dict(actions)

    def _press_ui(self, values):
        """A halui pin of the graph went 0 -> 1 in the run: press its UI
        button. Only in the simulation without LinuxCNC (bridge.is_simulated):
        on a machine the real halui does it, and Run is off there."""
        if not self._ui_actions or not getattr(self._bridge, "is_simulated", False):
            return
        graph = self._doc.graph()
        for pin, (key, label) in hal_hints.UI_PINS.items():
            p = graph.pins.get(pin)
            if p is None or p.signal is None:
                continue
            on = values.get(p.signal) == "1"
            was = self._ui_last.get(pin, on)
            self._ui_last[pin] = on
            if on and not was and key in self._ui_actions:
                self._run_label.setText(f"{p.signal} → {pin}: {label}")
                self._ui_actions[key]()

    def _run_step(self):
        if self._sim is None:
            return
        for pin in list(self._press_left):
            self._press_left[pin] -= 1
            if self._press_left[pin] <= 0:
                del self._press_left[pin]
                try:
                    self._sim.set_input(pin, "0")      # Press lets go
                except ValueError:
                    pass
        values = self._sim.step()
        self._canvas.set_live_values(values)
        self._show_run_state()
        self._press_ui(values)

    def _show_run_state(self):
        if self._sim is not None and "→" not in self._run_label.text():
            self._run_label.setText(f"Running here, not in HAL · {self._sim.time:.1f} s · values set "
                                    "now stay in the run, not in the file")

    def _run_input(self, pin, value):
        """Give an Input node's pin `value` ("0" / "1"...) in the run."""
        if self._sim is None:
            return
        try:
            self._sim.set_input(pin, value)
        except ValueError as exc:
            show_warning(self, "Run", str(exc))
            return
        self._press_left.pop(pin, None)
        values = self._sim.step()
        self._canvas.set_live_values(values)
        self._press_ui(values)

    def _live_signal(self, node):
        """The bit signal of Input node `node` when the running HAL has it
        (the file is loaded there and Live values is on), or None."""
        live = self._doc.live if self._doc is not None else None
        pin = next(iter(node.pins.values()), None)
        if not live or pin is None or pin.type != "bit" or not pin.signal:
            return None
        return pin.signal if pin.signal in live.get("signals", {}) else None

    def _set_live(self, sig, value):
        """Input `sig` to `value` in the running HAL (halcmd sets)."""
        if hal_graph.valid_name(sig) and value in ("0", "1"):
            self.browser._run(f"sets {sig} {value}")

    def _press_live(self, sig):
        """Press on the running HAL: 1, then 0 after _PRESS_S (a button)."""
        self._set_live(sig, "1")
        if self.browser._armed:          # refused: nothing to let go of
            QTimer.singleShot(round(_PRESS_S * 1000), partial(self._set_live, sig, "0"))

    def press_input(self, pin):
        """Press: the Input at 1 for _PRESS_S, then back to 0 (a button)."""
        if self._sim is None:
            return
        self._run_input(pin, "1")
        self._press_left[pin] = max(1, round(_PRESS_S * 1000 / _RUN_MS))

    # -- HAL commands in the tooltips ---------------------------------------

    def _toggle_commands(self):
        self._commands_on = self._commands_btn.isChecked()
        interface_config.save_hal_commands(self._commands_on)
        if self._canvas is not None:
            self._canvas.set_command_hint(self._command_hint if self._commands_on else None)
            self._show_selection(*self._canvas.selected())
        self._fill_library()

    def _command_hint(self, action, name, value=None):
        if self._doc is None:
            return ""
        return hal_graph.hal_command(self._doc.graph(), action, name, value)

    def _command_tip(self, button, action, name, value=None):
        """`button`'s tooltip: the halcmd line(s), when HAL commands is on."""
        if self._commands_on:
            text = self._command_hint(action, name, value)
            if text:
                button.setToolTip("halcmd:\n" + text)
        return button

    def _toggle_live(self):
        self._live_on = self._live_btn.isChecked()
        if self._canvas is not None:
            self._canvas.set_value_room(self._value_room())
        if self._live_on:
            self._request_live()
            self._live_timer.start()
            self._fast_timer.start()
        else:
            self._live_timer.stop()
            self._fast_timer.stop()
            self._doc.set_live(None)
            self._live_label.setText("Off: types and directions from the files.")
            self._refresh()

    def _read_fast(self):
        """Signal values for the moving wires and the Monitor nodes. With
        no running HAL here the timer stops (the snapshot says why)."""
        if self._sim is not None:
            return      # Run shows its own values; the real HAL's would overwrite them
        values = self._bridge.read_hal_signals() if self._bridge is not None and self._doc is not None else None
        if values is None:
            self._fast_timer.stop()
            return
        if self._canvas is not None:
            self._canvas.set_live_values(values)

    def _request_live(self):
        if self._bridge is not None and self._doc is not None:
            self._bridge.request_hal_snapshot(full=self._tree_open())

    def _on_live(self, snapshot):
        if not self._live_on or self._doc is None:
            return
        if snapshot is None:
            self._live_timer.stop()
            self._live_label.setText("No running HAL here (simulation without LinuxCNC): "
                                     "types and directions from the files.")
            if self._doc.live is not None:
                self._doc.set_live(None)
                self._refresh()
            return
        self._live_label.setText(f"On: {len(snapshot['pins'])} pins read from the running HAL.")
        self._doc.set_live(snapshot)
        self._refresh()

    # -- library ------------------------------------------------------------

    def _fill_library(self, *_args):
        self._items.clear()
        row = self._categories.currentRow()
        category = self._categories.item(row).text() if row >= 0 else _ALL
        text = self._search.text()
        words = text.lower().split()
        if category in (_ALL, _UI):
            # halui pins: wire a node to one to press that UI button (Run).
            for pin, (key, label) in hal_hints.UI_PINS.items():
                if all(w in f"{pin} {label}".lower() for w in words):
                    item = QListWidgetItem(type_icon("bit"), f"{label}    —  {pin}")
                    item.setData(Qt.UserRole, ("halui", pin))
                    item.setToolTip(f"The UI's {label} button as a HAL pin: wire a bit to it. In Run "
                                    "(no LinuxCNC), a 0 → 1 presses the button.")
                    self._items.addItem(item)
        if category in (_ALL, _INPUTS, _OUTPUTS):
            for kind, label in (("input", _INPUTS), ("output", _OUTPUTS)):
                if category not in (_ALL, label):
                    continue
                for hal_type in hal_graph.NODE_TYPES:
                    name = f"{kind.title()} {hal_type}"
                    if all(w in name.lower() for w in words):
                        what = "a signal you give a value" if kind == "input" else "shows the value it gets"
                        item = QListWidgetItem(type_icon(hal_type), f"{name}    —  {what}")
                        item.setData(Qt.UserRole, (kind, hal_type))
                        if self._commands_on:
                            item.setToolTip("halcmd:\n" + (self._command_hint("add_signal_node", "", hal_type)
                                                           or f"newsig <name> {hal_type}"))
                        self._items.addItem(item)
        for comp in hal_catalog.search(text):
            entry = hal_catalog.COMPONENTS[comp]
            if category not in (_ALL, entry[0]):
                continue
            item = QListWidgetItem(type_icon(component_type(comp)), f"{comp}    —  {entry[1]}")
            item.setToolTip(f"{entry[0]}: {entry[1]}" + (
                "\n\nhalcmd:\n" + self._command_hint("add_component", comp) if self._commands_on else ""))
            item.setData(Qt.UserRole, ("comp", comp))
            self._items.addItem(item)

    def _commander(self, x, y):
        self._add_at = (x, y)
        self._search.setFocus()
        self._search.selectAll()

    def _library_tapped(self, item):
        """A tap adds only when the Nodes Commander asked for a node (a
        drag adds where it is dropped, a double tap in the middle)."""
        if self._add_at is not None:
            self._add_from_library(item)

    def _node_dropped(self, kind, what, x, y):
        if kind == "halui":
            self._add_halui_pin(what, x, y)
        elif kind == "comp":
            self._add_component(what, x, y)
        else:
            self._add_signal_node(kind, what, x, y)

    def _add_from_library(self, item):
        what = item.data(Qt.UserRole)
        if self._add_at is not None:
            x, y = self._add_at
        else:
            centre = self._canvas._view_centre()
            x, y = centre.x() - 90, centre.y() - 40
        self._add_at = None
        if what[0] == "halui":
            self._add_halui_pin(what[1], x, y)
        elif what[0] == "comp":
            self._add_component(what[1], x, y)
        else:
            self._add_signal_node(what[0], what[1], x, y)

    # -- edits ----------------------------------------------------------------

    def _edit(self, fn, *args):
        try:
            result = fn(*args)
        except hal_graph.HalEditError as exc:
            show_warning(self, "HAL", str(exc))
            return None
        self._sync_outputs()
        self._refresh()
        return result

    def _add_halui_pin(self, pin, x, y):
        """A UI button's halui pin on the graph (shown as halui's pin, a
        node of its own), at scene (x, y) when it is new there."""
        if pin not in hal_hints.UI_PINS:
            return
        self._show_pins([pin])
        node = self._doc.graph().pins[pin].node if pin in self._doc.graph().pins else None
        if node is not None and node not in self._canvas.layout()["positions"]:
            self._canvas.place(node, x, y)
            self._canvas.set_graph(self._doc.graph())
            self._save_layout()

    def _sync_outputs(self):
        self._layout()["outputs"] = list(self._doc.outputs)
        self._layout()["extra_pins"] = list(self._doc.extra)

    def _add_component(self, comp, x, y):
        try:
            name = self._doc.add_component(comp)
        except hal_graph.HalEditError as exc:
            show_warning(self, "Add component", str(exc))
            return
        self._canvas.place(name, x, y)
        self._refresh()
        self._canvas.select("node", name)
        self._save_layout()
        return name

    def _add_signal_node(self, kind, hal_type, x, y):
        try:
            name = self._doc.add_signal_node(kind, hal_type)
        except hal_graph.HalEditError as exc:
            show_warning(self, "Add node", str(exc))
            return
        self._canvas.place(name, x, y)
        self._sync_outputs()
        self._refresh()
        self._canvas.select("node", name)
        self._save_layout()
        return name

    def _add_wired(self, pin, kind, what, x, y):
        """A wire from `pin` dropped on empty graph, a node picked in its
        menu: the node at (x, y), wired to `pin` (on the component, the
        first pin of the right direction and type), one Undo for both."""
        if self._doc is None or pin not in self._doc.graph().pins:
            return
        dragged = self._doc.graph().pins[pin]
        want = hal_catalog.IN if dragged.dir != "in" else hal_catalog.OUT
        if kind == "comp":
            short = hal_catalog.landing_pin(what, dragged.type, want)
            if short is None:
                return
            name = self._add_component(what, x, y)
        elif kind in ("input", "output"):
            short = None
            name = self._add_signal_node(kind, what, x, y)
        else:
            return
        node = self._doc.graph().nodes.get(name) if name else None
        if node is None:
            return
        target = node.pins.get(short) if short else next(iter(node.pins.values()), None)
        if target is None:
            return
        before = self._doc.undo_depth()
        if self._edit(self._doc.connect, pin, target.name) and self._doc.undo_depth() > before:
            self._doc.merge_undo()
            self._canvas.select("node", name)

    def _remove_nodes(self, names):
        """Delete on several selected nodes: one question, then each one
        removed (a node the page made) or taken off the graph (one LinuxCNC
        or a driver makes, as Remove node does for it), one Undo for all."""
        if self._doc is None:
            return
        graph = self._doc.graph()
        names = [n for n in names if n in graph.nodes]
        if not names:
            return
        own, made = [], []
        for name in names:
            node = graph.nodes[name]
            mine = node.kind != "comp" or (node.comp is not None and name in graph.instances
                                           and node.comp in graph.loadrt)
            (own if mine else made).append(name)
        shown = ", ".join(self._title(n) for n in names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        text = f"Remove {len(names)} nodes and their wires?\n\n{shown}"
        if made:
            text += (f"\n\n{len(made)} of them are made by LinuxCNC or a driver: they stay in HAL "
                     "and leave the graph (their wires commented out).")
        if not ask_confirm(self, "Remove nodes", text, confirm="Remove", cancel="Cancel", destructive=True):
            return
        # count= instances are numbered: only the last one can go, so the
        # highest numbers first (toggle.1, then toggle.0).
        own.sort(key=hal_graph.natural_key, reverse=True)
        depth = self._doc.undo_depth()
        failed = []
        for name in own + made:
            if name not in self._doc.graph().nodes:
                continue                 # went with another one (a container's port...)
            try:
                (self._doc.remove_node if name in own else self._doc.remove_from_graph)(name)
            except hal_graph.HalEditError as exc:
                failed.append(f"{self._title(name)}: {exc}")
        self._doc.merge_undo(depth)
        self._sync_outputs()
        self._canvas.select(None, None)
        self._refresh()
        if failed:
            show_warning(self, "Remove nodes", "Not removed:\n" + "\n".join(failed[:10]))

    def _monitor_pin(self, pin, index, x, y):
        """A Monitor on `pin`'s value (a new one at scene x, y, or Monitor
        `index` a wire was dropped on): its signal, or a new signal with
        only the pin on it for an unwired output (one Undo)."""
        if self._doc is None or pin not in self._doc.graph().pins:
            return
        sig = self._edit(self._doc.signal_for, pin)
        if not sig:
            return
        if index >= 0:
            self._canvas.attach_monitor(index, sig)
        else:
            self._canvas.add_monitor(sig, QPointF(x, y))

    def _make_port(self, pin):
        """Pin `pin` of a node in the open container becomes one of its
        ports (a wire dropped on its Inputs / Outputs panel), wired to the
        panel: a pin on no signal gets one with only that pin on it, which
        the container's card then wires to outside (one Undo)."""
        if self._doc is None or pin not in self._doc.graph().pins:
            return
        if self._canvas.port_key(pin)[0] is None:
            return               # not in a container
        if self._doc.graph().pins[pin].signal is None:
            if not self._edit(self._doc.signal_for, pin, True):
                return
        self._canvas.add_container_port(pin)
        self._canvas.select("pin", pin)

    def _connect(self, a, b):
        signal = self._edit(self._doc.connect, a, b)
        if signal:
            self._canvas.select("signal", signal)

    def _join(self, pin, sig):
        if self._edit(self._doc.join_signal, pin, sig):
            self._canvas.select("signal", sig)

    def _action(self, action, name):
        if action in ("disconnect", "remove_wire"):
            self._edit(self._doc.disconnect, name)
        elif action == "remove_signal":
            if ask_confirm(self, "Remove signal", f"Remove signal {name} and all its wires?",
                           confirm="Remove", cancel="Cancel", destructive=True):
                self._edit(self._doc.remove_signal, name)
        elif action == "remove_node":
            graph = self._doc.graph()
            node = graph.nodes.get(name)
            if node is None:
                return
            own = node.kind != "comp" or (node.comp is not None and name in graph.instances
                                          and node.comp in graph.loadrt)
            if own:
                if ask_confirm(self, "Remove node", f"Remove {self._title(name)} and its wires?",
                               confirm="Remove", cancel="Cancel", destructive=True):
                    self._edit(self._doc.remove_node, name)
                return
            # LinuxCNC or a driver makes it: it can only leave the graph.
            wired = sum(1 for p in node.pins.values() if p.signal is not None or p.value is not None)
            text = (f"{name} is made by LinuxCNC or a driver: it stays in HAL, and leaves the graph."
                    + (f"\n\nIts {wired} wired pins are disconnected (their lines commented out)."
                       if wired else ""))
            if ask_confirm(self, "Remove from graph", text, confirm="Remove", cancel="Cancel",
                           destructive=bool(wired)):
                self._edit(self._doc.remove_from_graph, name)
        elif action == "rename_signal":
            self._rename_signal(name)
        elif action == "choose_pins":
            self._choose_pins(name)
        elif action == "container_ports":
            self._container_ports(int(name))
        elif action == "hide_pin":
            self._hide_pin(name)
        elif action in ("unhide_pin", "unhide_pins"):
            self._unhide_pins(name, every=action == "unhide_pins")
        elif action == "clear_value":
            self._edit(self._doc.clear_value, name)
        elif action == "set_value":
            pin = self._doc.graph().pins.get(name)
            if pin is None:
                return
            kind = pin.type or "float"
            text = ask_text(self, "Value", f"{name} ({kind})", pin.value or "",
                            validator=lambda t: hal_graph.check_value(kind, t))
            if text is not None:
                self._edit(self._doc.set_value, name, text)

    def _title(self, name):
        node = self._doc.graph().nodes.get(name)
        return node.title if node else name

    # -- selection and problems ------------------------------------------------

    def _clear_buttons(self):
        self.selection_panel.clear()

    def _clear_selection(self):
        if self._canvas is not None:
            self._canvas.select(None, None)

    def _show_selection(self, kind, name):
        """The selection in the floating panel (what it is, its values and
        buttons) and its lines in the HAL text."""
        self._fill_text()
        if (kind, name) == self._panel_for and self.selection_panel.editing():
            # A refresh (the running HAL's values, each second) while a
            # value is being typed: keep the field and what is in it.
            return
        self._panel_for = (kind, name)
        self._clear_buttons()
        self._fill_selection(kind, name)
        if self._doc is not None and kind in ("node", "pin"):
            self._fill_values(kind, name)
        panel = self.selection_panel
        panel.setVisible(self._doc is not None and bool(kind) and panel.title.text() != "Nothing selected")
        if panel.isVisible():
            panel.relayout()

    def _fill_values(self, kind, name):
        """VALUES: a node's pins (or the one pin): an input not on a signal
        gets a field (Enter sets it, as a double tap on the pin would), a
        wired one shows its signal, an output its signal or nothing."""
        graph = self._doc.graph()
        if kind == "node" and name in graph.nodes:
            pins = list(graph.nodes[name].pins.values())
        elif kind == "pin" and name in graph.pins:
            pins = [graph.pins[name]]
        else:
            return
        live = self._canvas.live_value if self._canvas is not None else (lambda _s: None)
        for pin in pins:
            label = (pin.type or "value") if pin.node.startswith(hal_graph.SIG_PREFIX) else pin.short
            editable = pin.dir != "out" or pin.name.startswith(hal_graph.SIG_PREFIX)
            now = live(pin.signal) if pin.signal else None
            if pin.name.startswith(hal_graph.SIG_PREFIX):
                # An Input / Output node: its signal's value (sets).
                shown = now if self._sim is not None and now is not None else pin.value
                self.selection_panel.add_value(pin.name, label, shown, True, self._value_from_panel,
                                               self._command_hint("set_value", pin.name) or "")
            elif pin.signal:
                arrow = "→" if pin.dir == "out" else "←"
                text = f"{arrow} {pin.signal}" + (f" = {now}" if now is not None else "")
                self.selection_panel.add_value(pin.name, label, text, False, None,
                                               f"On signal {pin.signal}: disconnect it to set a value")
            elif editable:
                self.selection_panel.add_value(pin.name, label, pin.value, True, self._value_from_panel,
                                               self._command_hint("set_value", pin.name) or "")
            else:
                self.selection_panel.add_value(pin.name, label, pin.value, False, None, f"{pin.type or ''} output")

    def _value_from_panel(self, pin, text):
        """Enter in a VALUES field: the same as the pin's own field on the
        graph (checked against its type; in Run, the run's value only)."""
        if self._doc is None or pin not in self._doc.graph().pins:
            return
        p = self._doc.graph().pins[pin]
        if not text or (text == (p.value or "") and self._sim is None):
            return              # nothing typed (Clear value is in the pin's menu)
        try:
            hal_graph.check_value(p.type or "float", text)
        except hal_graph.HalEditError as exc:
            self.selection_panel.mark_bad(pin, str(exc))
            return
        self._panel_for = (None, None)       # rebuilt with the new value
        self._value_edited(pin, text)
        if self._sim is not None:
            # In Run the files don't change (no refresh): show the run's value.
            self._show_selection(*self._canvas.selected())

    def _fill_selection(self, kind, name):
        if self._doc is None:
            return
        graph = self._doc.graph()
        files = self._doc.files
        if kind == "node" and name in graph.nodes:
            node = graph.nodes[name]
            lines = []
            if node.comp:
                entry = hal_catalog.COMPONENTS[node.comp]
                lines.append(f"{node.comp}: {entry[1]}")
            elif node.kind == "comp":
                lines.append("Made by LinuxCNC, a driver or a program (loadusr).")
            else:
                lines.append("Input: a signal with a value." if node.kind == "input"
                             else "Output: a signal; its live value shows on the node.")
            if node.thread:
                lines.append(f"Runs in {node.thread}")
            if node.file is not None:
                lines.append(f"In {files[node.file].label}")
            lines.append(f"{len(node.pins)} pins, {sum(1 for p in node.pins.values() if p.signal)} connected")
            self._sel_title.setText(node.title)
            self._sel_text.setText("\n".join(lines))
            if self._sim is not None and node.kind == "input":
                pin = next(iter(node.pins), None)
                full = node.pins[pin].name if pin is not None else None
                if full is not None and node.pins[pin].type == "bit":
                    self.selection_panel.add_button(_button("Press", lambda: self.press_input(full)))
                    self.selection_panel.add_button(_button("Set 1", lambda: self._run_input(full, "1")))
                    self.selection_panel.add_button(_button("Set 0", lambda: self._run_input(full, "0")))
                    lines.append("Run: Press holds it at 1 for a moment (a button); Set 1 / Set 0 keep it.")
                    self._sel_text.setText("\n".join(lines))
            elif node.kind == "input" and self._live_signal(node) is not None:
                # Loaded in the running HAL: the same buttons set the real
                # signal (halcmd sets, through the HAL tree, which asks once
                # before the running HAL is changed). A test board's LED
                # lights from here.
                sig = self._live_signal(node)
                self.selection_panel.add_button(_button("Press", partial(self._press_live, sig)))
                self.selection_panel.add_button(_button("Set 1", partial(self._set_live, sig, "1")))
                self.selection_panel.add_button(_button("Set 0", partial(self._set_live, sig, "0")))
                lines.append("Live: Press, Set 1 and Set 0 change it in the running HAL (not saved).")
                self._sel_text.setText("\n".join(lines))
            self.selection_panel.add_button(self._command_tip(
                _button("Remove node", lambda: self._action("remove_node", name)), "remove_node", name))
        elif kind == "pin" and name in graph.pins:
            pin = graph.pins[name]
            how = "from LinuxCNC" if pin.sure else "guessed from the files"
            lines = [f"Type {pin.type or 'unknown'}, {pin.dir} ({how})",
                     f"Signal: {pin.signal}" if pin.signal else "Not connected"]
            if pin.value is not None:
                lines.append(f"Value: {pin.value} (set in the file)")
            if pin.live is not None:
                lines.append(f"Live: {pin.live}")
            self._sel_title.setText(name if not name.startswith(hal_graph.SIG_PREFIX) else self._title(name))
            self._sel_text.setText("\n".join(lines))
            if pin.signal:
                self.selection_panel.add_button(self._command_tip(
                    _button("Disconnect", lambda: self._action("disconnect", name)), "disconnect", name))
            if pin.dir != "out" or name.startswith(hal_graph.SIG_PREFIX):
                self.selection_panel.add_button(self._command_tip(
                    _button("Set value…", lambda: self._action("set_value", name)), "set_value", name))
        elif kind == "signal" and name in graph.signals:
            sig = graph.signals[name]
            writers = sig.writers(graph)
            readers = sig.readers(graph)
            lines = [f"Type {sig.type or 'unknown'}" + (f", value {sig.value}" if sig.value is not None else ""),
                     "Written by " + (", ".join(writers) if writers else "nothing"),
                     "Read by " + (", ".join(readers) if readers else "nothing")]
            if sig.live_only:
                lines.append("From the running HAL only (a file not read here).")
            self._sel_title.setText(f"Signal {name}")
            self._sel_text.setText("\n".join(lines))
            self.selection_panel.add_button(self._command_tip(
                _button("Monitor", lambda: self._canvas.add_monitor(name)), "monitor", name))
            if sig.type == "bit":
                self.selection_panel.add_button(
                    _button("Lamp", lambda: self._canvas.add_monitor(name, lamp="yellow")))
            if not sig.live_only:
                self.selection_panel.add_button(self._command_tip(
                    _button("Remove signal", lambda: self._action("remove_signal", name)), "remove_signal", name))
        elif kind == "reroute":
            self._sel_title.setText("Rerouter")
            self._sel_text.setText(f"On signal {name.rpartition('#')[0]}. Drag it to steer the wire; "
                                   "drop a new wire on it to join this signal. Delete removes it.")
        elif kind == "monitor" and name.isdigit():
            monitors = self._canvas.layout().get("monitors", [])
            sig = monitors[int(name)]["signal"] if int(name) < len(monitors) else ""
            self._sel_title.setText(f"Monitor · {sig}" if sig else "Monitor")
            self._sel_text.setText("Shows the signal's live value and its last 15 s as a line (a lamp "
                                   "and steps for a bit); its wire moves while the value changes. "
                                   "Drop a wire from a pin on it to watch that pin (an unwired output "
                                   "goes on a signal of its own). Drag it to move it; Delete removes it.")
            index = int(name)
            lamp = monitors[index].get("lamp") if index < len(monitors) else None
            if lamp:
                self._sel_title.setText(f"Lamp · {sig}" if sig else "Lamp")
                self._sel_text.setText("A light in its colour, lit while the signal is on (not 0). "
                                       "Pick another colour below, or Value to see the number and "
                                       "its line again. Drag it to move it; Delete removes it.")
            for color in (None,) + hal_graph.LAMP_COLORS:
                if color != lamp:
                    self.selection_panel.add_button(_button(
                        "Value" if color is None else f"{color.title()} lamp",
                        partial(self._canvas.set_monitor_lamp, index, color)))
            self.selection_panel.add_button(_button("Remove monitor", lambda: self._canvas.remove_monitor(index)))
        elif kind in ("note", "group"):
            self._sel_title.setText(kind.title())
            self._sel_text.setText("Double-tap to edit its text; drag the corner to resize. "
                                   "Notes and groups are saved with the layout, not in HAL.")
        else:
            self._sel_title.setText("Nothing selected")
            self._sel_text.setText("Drag from a pin to another pin to connect them. Tap a node, "
                                   "a pin or a wire to see it here.")

    def _fill_problems(self, graph):
        self._problems.clear()
        errors = sum(1 for p in graph.problems if p.level == "error")
        self._problems_title.setText(f"Problems ({errors} errors, {len(graph.problems) - errors} warnings)")
        for problem in graph.problems:
            item = QListWidgetItem(("⛔ " if problem.level == "error" else "⚠ ") + problem.text)
            item.setData(Qt.UserRole, (problem.kind, problem.target))
            self._problems.addItem(item)
        self._problems_title.setStyleSheet(
            f"color: {STATUS_HIGH if errors else TEXT_COLOR}; font-size: 14px; font-weight: 700;")

    def _select_problem(self, item):
        kind, target = item.data(Qt.UserRole)
        self._canvas.go_to(kind, target)
