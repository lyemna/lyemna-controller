# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The Claude tab (beside Browser and User Data): chat with Claude, who
builds the part as a node graph.

The operator writes what to make or change; the plugin sends it with the
part's graph (assistant.py, on a worker thread) and puts Claude's graph
into the part, one Undo step, whether the Nodes view is open or not. The
lines and the conversation live on the plugin (chat_log), so a theme
change, which makes this tab again, keeps them.

The field is an ordinary QLineEdit: the app's on-screen keyboard comes
up for it as for any field in the right column (touch layouts).
"""

import shiboken6

from PySide6.QtCore import QSize, QTimer, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from cnc_ui.theme import (
    ACCENT,
    APP_BG,
    BORDER,
    BUTTON_BG,
    BUTTON_STYLE,
    PANEL_BG,
    SCROLLBAR_STYLE,
    STATUS_HIGH,
    TEXT_COLOR,
    TEXT_MUTED,
    TEXT_STRONG,
)

_ROW = 36                       # px: a finger's row
EXAMPLES = (
    "A plate 120 × 80, 10 thick, a 6 mm hole in each corner 10 from the edges",
    "Make it 15 thick and round the vertical edges R3",
    "Add a pocket 40 × 20, 4 deep, in the middle",
)
_BUBBLE = {
    "you": f"background-color: {BUTTON_BG}; color: {TEXT_STRONG}; border-radius: 8px; padding: 6px 10px;",
    "claude": (f"background-color: {PANEL_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
               f"border-radius: 8px; padding: 6px 10px;"),
    "note": f"color: {TEXT_MUTED}; font-size: 12px; padding: 0 4px;",
    "error": f"color: {STATUS_HIGH}; font-size: 12px; padding: 0 4px;",
}


class _ExampleButton(QPushButton):
    """An example, cut with … to the column's width (the whole text is in
    its tooltip, and in the field once tapped). A plain button asks for its
    text's full width, and that kept the whole right column at 550 px."""

    def __init__(self, text):
        super().__init__(text)
        self._full = text
        self.setMinimumHeight(_ROW)
        self.setStyleSheet(BUTTON_STYLE + " QPushButton { text-align: left; padding: 4px 10px; }")
        self.setToolTip(text)
        self.setAccessibleName(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def minimumSizeHint(self):
        return QSize(80, super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(20, self.width() - 26)))


class ChatPanel(QWidget):
    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self._plugin = plugin
        self._shown = 0                 # chat_log lines drawn
        self._first = None              # the first of them (the log drops its oldest)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 6, 4, 4)
        root.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(6)
        self._about = about = QLabel("")
        about.setWordWrap(True)
        about.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        head.addWidget(about, stretch=1)
        self.new_btn = self._button("New chat", "Forget the conversation (the part stays).", self._new_chat)
        self.key_btn = self._button("Key…", "Your Claude API key (console.anthropic.com), kept on this "
                                    "controller for its user only.", self._set_key)
        head.addWidget(self.new_btn)
        head.addWidget(self.key_btn)
        root.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(f"QScrollArea {{ background: {APP_BG}; border: none; }} {SCROLLBAR_STYLE}")
        body = QWidget()
        body.setStyleSheet(f"background: {APP_BG};")
        self._lines = QVBoxLayout(body)
        self._lines.setContentsMargins(4, 4, 4, 4)
        self._lines.setSpacing(6)
        self._lines.addStretch(1)       # lines sit at the bottom, as in a chat
        self._scroll.setWidget(body)
        root.addWidget(self._scroll, stretch=1)

        # Tapped, an example goes into the field (shown while the chat is empty).
        self._examples = QWidget()
        examples = QVBoxLayout(self._examples)
        examples.setContentsMargins(0, 0, 0, 0)
        examples.setSpacing(4)
        for text in EXAMPLES:
            btn = _ExampleButton(text)
            btn.clicked.connect(lambda _c=False, t=text: self._use_example(t))
            examples.addWidget(btn)
        root.addWidget(self._examples)

        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(f"color: {ACCENT}; font-size: 12px;")
        self._status.hide()
        root.addWidget(self._status)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.field = QLineEdit()
        self.field.setPlaceholderText("Describe a part or a change…")
        self.field.setMaxLength(2000)
        self.field.setMinimumHeight(_ROW)
        self.field.setStyleSheet(
            f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; border: 1px solid {BORDER}; "
            f"border-radius: 4px; padding: 4px 8px; font-size: 14px; }}"
            f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}")
        self.field.returnPressed.connect(self._send)
        row.addWidget(self.field, stretch=1)
        self.send_btn = self._button("Send", "Send to Claude", self._send)
        row.addWidget(self.send_btn)
        root.addLayout(row)

        events = plugin.events
        events.chatChanged.connect(self._on_chat_changed)
        events.assistantBusy.connect(self._on_busy)
        self._on_chat_changed()
        self._on_busy(plugin.assistant_busy)
        self.refresh_backend()

    def refresh_backend(self):
        """Say which Claude answers: your Claude Code (your plan) or an
        API key; Key… only for the key."""
        code = self._plugin.claude_backend() == "code"
        self._about.setText("Claude Code, with your Claude plan, builds the part with nodes; Undo takes a change "
                            "back." if code else "Claude (your API key) builds the part with nodes; Undo takes "
                            "a change back.")
        self.key_btn.setVisible(not code)

    def _button(self, text, tip, slot):
        btn = QPushButton(text)
        btn.setStyleSheet(BUTTON_STYLE)
        btn.setMinimumHeight(_ROW)
        btn.setToolTip(tip)
        btn.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        if slot is not None:
            btn.clicked.connect(slot)
        return btn

    # -- the lines ------------------------------------------------------------------

    def _on_chat_changed(self):
        if not shiboken6.isValid(self):
            return
        log = self._plugin.chat_log
        if len(log) < self._shown or (self._shown and log[0] is not self._first):
            # Cleared (New chat), or the oldest lines dropped: drawn again.
            # Item 0 is the stretch that keeps the lines at the bottom.
            while self._lines.count() > 1:
                item = self._lines.takeAt(1)
                if item.widget() is not None:
                    # Hidden now: deleteLater waits for the event loop.
                    item.widget().hide()
                    item.widget().deleteLater()
            self._shown = 0
        self._first = log[0] if log else None
        for line in log[self._shown:]:
            self._add_line(line["who"], line["text"])
        self._shown = len(log)
        self._examples.setVisible(not log)
        QTimer.singleShot(0, self._to_bottom)

    def _add_line(self, who, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setStyleSheet(_BUBBLE.get(who, _BUBBLE["note"]))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        # Your lines on the right, Claude's and the notes on the left.
        if who == "you":
            row.addStretch(1)
            row.addWidget(label, stretch=4)
        else:
            row.addWidget(label, stretch=4)
            if who == "claude":
                row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        self._lines.insertWidget(self._lines.count(), holder)

    def _to_bottom(self):
        if shiboken6.isValid(self):
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.maximum())

    # -- actions --------------------------------------------------------------------

    def _on_busy(self, busy):
        if not shiboken6.isValid(self):
            return
        for widget in (self.send_btn, self.new_btn, self.key_btn):
            widget.setEnabled(not busy)
        self._status.setText("Claude is working on it (usually 10-60 s)…")
        self._status.setVisible(bool(busy))

    def _use_example(self, text):
        self.field.setText(text)
        self.field.setFocus()

    def _new_chat(self):
        self._plugin.new_claude_chat()

    def _set_key(self):
        from cnc_ui.widgets.message_dialog import ask_text  # noqa: PLC0415

        from . import assistant  # noqa: PLC0415

        def check(text):
            return assistant.check_key(text) if text.strip() else ""
        key = ask_text(self, "Claude API key",
                       "Your key from console.anthropic.com › API keys (empty: forget the saved key). "
                       "It stays on this controller; requests are billed to it.", "", "Save", check, secret=True)
        if key is None:
            return False
        try:
            self._plugin.save_claude_key(key)
        except (ValueError, OSError, RuntimeError) as exc:
            self._plugin.chat_note("error", f"The key wasn't saved: {exc}")
            return False
        self._plugin.chat_note("note", "Key saved." if key else "Key forgotten.")
        return bool(key)

    def _send(self):
        from cnc_ui.widgets.message_dialog import ask_confirm  # noqa: PLC0415

        text = self.field.text().strip()
        if not text or self._plugin.assistant_busy:
            return
        if self._plugin.claude_backend() == "code":
            try:
                self._plugin.ask_claude(text)
            except (ValueError, RuntimeError) as exc:
                self._plugin.chat_note("error", str(exc))
                return
            self.field.clear()
            return
        if not self._plugin.claude_ready():
            if ask_confirm(self, "Claude", "Chatting with Claude needs the Claude software (about 50 MB, "
                           "pinned versions) in this plugin's folder. Install it now? It needs the internet."):
                self._plugin.install_claude()
            return
        if not self._plugin.claude_has_key() and not self._set_key():
            return
        try:
            self._plugin.ask_claude(text)
        except (ValueError, RuntimeError) as exc:
            self._plugin.chat_note("error", str(exc))
            return
        self.field.clear()
