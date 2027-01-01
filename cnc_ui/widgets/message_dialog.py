# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Themed, frameless replacement for QMessageBox: the native box ignores
the app's dark theme (light title bar, tiny Yes/No), which reads badly on
the touchscreen. Use the module helpers - show_info / show_warning /
show_error / ask_confirm / ask_choice / ask_text - rather than the
classes directly."""

import ctypes
import ctypes.util
from functools import partial

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from .. import interface_config
from ..theme import (
    ACCENT,
    ACCENT_HOVER,
    APP_BG,
    BORDER,
    BUTTON_STYLE,
    PANEL_BG,
    START_LINE_ORANGE,
    STATUS_HIGH,
    STOP_BUTTON_STYLE,
    STOP_RED,
    TEXT_COLOR,
    WIDE_BUTTON_PADDING,
    ACCENT_TEXT,
)
from .keyboard import OnScreenKeyboardWidget

INFO, WARNING, ERROR, QUESTION = "info", "warning", "error", "question"

# Badge glyph and color per kind.
_KINDS = {
    INFO: ("i", ACCENT),
    QUESTION: ("?", ACCENT),
    WARNING: ("!", START_LINE_ORANGE),
    ERROR: ("✕", STOP_RED),
}

_RADIUS = 8
_BADGE_SIZE = 36
_TEXT_WIDTH = 420
_BUTTON_MIN_WIDTH = 96
_BUTTON_MIN_HEIGHT = 36
# Darkness of the backdrop behind an open dialog or the Settings window
# (0 clear .. 255 black).
BACKDROP_ALPHA = 150

_PRIMARY_BUTTON_STYLE = (
    "QPushButton {"
    f"background-color: {ACCENT}; color: {ACCENT_TEXT}; "
    f"border: 1px solid {ACCENT_HOVER}; border-radius: 4px; padding: 4px;"
    "}"
    f"QPushButton:hover {{ background-color: {ACCENT_HOVER}; }}"
)

# Button roles: the accepting button is highlighted, a destructive accept
# is red, and the rejecting one stays plain.
_ROLE_STYLES = {
    "accept": _PRIMARY_BUTTON_STYLE,
    "destructive": STOP_BUTTON_STYLE,
    "reject": BUTTON_STYLE,
}


def dialog_button(label, role):
    """A dialog-row button styled for `role` ("accept", "destructive" or
    "reject"), sized for a finger."""
    btn = QPushButton(label)
    btn.setStyleSheet(_ROLE_STYLES.get(role, BUTTON_STYLE) + WIDE_BUTTON_PADDING)
    btn.setMinimumSize(_BUTTON_MIN_WIDTH, _BUTTON_MIN_HEIGHT)
    return btn


def _x11_compositor_running():
    """True when an X11 compositing manager runs (it owns the
    _NET_WM_CM_S<screen> selection, as xfwm4 does on the Pi): only then can
    a window be see-through. Asked of libX11 directly (always there under
    X11; Qt doesn't expose it); any failure counts as no compositor."""
    try:
        x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XGetSelectionOwner.restype = ctypes.c_ulong
        x11.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        display = x11.XOpenDisplay(None)
        if not display:
            return False
        try:
            name = b"_NET_WM_CM_S%d" % x11.XDefaultScreen(display)
            atom = x11.XInternAtom(display, name, 1)  # only_if_exists
            return bool(atom) and x11.XGetSelectionOwner(display, atom) != 0
        finally:
            x11.XCloseDisplay(display)
    except (OSError, AttributeError, ValueError):
        return False


def can_be_see_through():
    """Whether a top-level window can be see-through here (a compositor
    on X11, or Wayland, Windows, macOS)."""
    platform = QGuiApplication.platformName()
    if platform == "xcb":
        return _x11_compositor_running()
    return platform not in ("offscreen", "minimal")


class FramelessDialog(QDialog):
    """Modal, frameless, rounded panel centered over the parent's window -
    the base of every popup dialog in the app. Subclasses fill
    self.panel_layout (the panel is self.panel).

    While open, the window behind is dimmed by the dialog itself: its
    window covers the parent's window, painted a dark see-through colour,
    with the panel in the middle. (A separate backdrop window was tried
    first: the window manager stacked it under the main window, so the
    dim never showed. A modal dialog always stays on top.) A child overlay
    can't do it either: the 3D viewport is a native GL window, which a
    child widget can't paint over. True translucency needs a compositor;
    X11 may run without one (the window would come out solid black), so
    there it shows a darkened snapshot of the window behind instead - the
    dialog is modal, so nothing behind it can be used anyway. With a
    compositor the window is really see-through, so the 3D view and the
    DRO behind keep moving (and a dialog opened while the main window is
    still being shown can't catch another window in a snapshot)."""

    # False for a dialog holding a 3D view (the setup wizard): in a
    # translucent window, VTK's picture comes out see-through (its pixels'
    # alpha is kept; a native VTK window isn't drawn at all on Windows), so
    # the window behind showed where the 3D view should be. Such a dialog
    # is opaque and shows the darkened snapshot instead.
    SEE_THROUGH = True

    def __init__(self, parent, title):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.setWindowTitle(title)
        self._snapshot = None
        self._covering = False  # the window covers the host (set at show)
        # Before the window exists: Qt can't make it translucent later.
        # Without a compositor the snapshot is painted instead (class doc).
        self._see_through = self.SEE_THROUGH and can_be_see_through()
        if self._see_through:
            self.setAttribute(Qt.WA_TranslucentBackground)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        panel = QFrame()
        panel.setObjectName("messagePanel")
        panel.setStyleSheet(
            f"QFrame#messagePanel {{ background-color: {PANEL_BG}; "
            f"border: 1px solid {BORDER}; border-radius: {_RADIUS}px; }}"
        )
        root.addWidget(panel, alignment=Qt.AlignCenter)
        self.panel = panel

        self.panel_layout = QVBoxLayout(panel)
        self.panel_layout.setContentsMargins(20, 18, 20, 16)
        self.panel_layout.setSpacing(16)

    def _host(self):
        host = self.parentWidget().window() if self.parentWidget() is not None else None
        return host if host is not None and host.isVisible() else None

    def setVisible(self, visible):
        # exec(), open() and show() all pass here, before the window is
        # mapped: the snapshot must not catch the dialog itself.
        if visible and not self.isVisible():
            self._cover_host()
        super().setVisible(visible)

    def _cover_host(self):
        host = self._host()
        self._covering = host is not None
        if not self._covering:
            return
        geometry = host.frameGeometry()
        self._snapshot = None
        # A screen grab works on X11 and Windows (not on Wayland: plain dark).
        if not self._see_through and QGuiApplication.platformName() in ("xcb", "windows"):
            screen = host.screen()
            origin = geometry.topLeft() - screen.geometry().topLeft()
            shot = screen.grabWindow(0, origin.x(), origin.y(), geometry.width(), geometry.height())
            if not shot.isNull():
                self._snapshot = shot
        self.setGeometry(geometry)

    def showEvent(self, event):
        super().showEvent(event)
        if self._covering:
            self.clearMask()
        else:
            # No window behind: only the panel shows. Round the window
            # itself, so no square corners show behind the panel's border.
            self.adjustSize()
            path = QPainterPath()
            path.addRoundedRect(self.rect(), _RADIUS, _RADIUS)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        self.center_on_host()

    def paintEvent(self, event):
        if not self._covering:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        if self._snapshot is not None:
            painter.drawPixmap(self.rect(), self._snapshot)
        elif not self.testAttribute(Qt.WA_TranslucentBackground):
            painter.fillRect(self.rect(), QColor(0, 0, 0))  # no snapshot: plain dark
        painter.fillRect(self.rect(), QColor(0, 0, 0, BACKDROP_ALPHA))

    def center_on_host(self):
        host = self._host()
        if host is None:
            return
        if self._covering:
            # The window behind may have changed size (a turned screen):
            # cover it again; the old snapshot no longer fits.
            geometry = host.frameGeometry()
            if geometry != self.geometry():
                if self._snapshot is not None and self._snapshot.size() != geometry.size():
                    self._snapshot = None
                self.setGeometry(geometry)
                self.update()
            return
        center = host.frameGeometry().center()
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)


def title_label(text):
    label = QLabel(text)
    label.setStyleSheet(
        f"color: {TEXT_COLOR}; font-size: 16px; font-weight: 700; background: transparent;"
    )
    return label


class MessageDialog(FramelessDialog):
    """Message with a kind badge and a row of buttons. `buttons` is a
    sequence of (label, role) with role in "accept", "destructive" or
    "reject"; exec() returns Accepted for accept/destructive and Rejected
    for reject, Esc, or closing. `clicked_label` tells apart several
    accept buttons; `default` names the one Enter picks (else the first
    that isn't reject)."""

    def __init__(self, parent, title, text, kind=INFO, buttons=(("OK", "accept"),), default=None):
        super().__init__(parent, title)
        self.clicked_label = None
        layout = self.panel_layout

        glyph, color = _KINDS.get(kind, _KINDS[INFO])
        badge = QLabel(glyph)
        badge.setFixedSize(_BADGE_SIZE, _BADGE_SIZE)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {color}; color: {ACCENT_TEXT}; border-radius: {_BADGE_SIZE // 2}px; "
            "font-size: 18px; font-weight: 700;"
        )

        body_label = QLabel(text)
        body_label.setWordWrap(True)
        body_label.setTextFormat(Qt.PlainText)  # never render file names etc. as rich text
        body_label.setFixedWidth(_TEXT_WIDTH)
        body_label.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")

        text_column = QVBoxLayout()
        text_column.setSpacing(6)
        text_column.addWidget(title_label(title))
        text_column.addWidget(body_label)
        self.body_label = body_label

        content = QHBoxLayout()
        content.setSpacing(14)
        content.addWidget(badge, alignment=Qt.AlignTop)
        content.addLayout(text_column, stretch=1)
        layout.addLayout(content)

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        button_row.addStretch(1)
        default_btn = None
        for label, role in buttons:
            btn = dialog_button(label, role)
            btn.clicked.connect(partial(self._on_button, label, role))
            button_row.addWidget(btn)
            if label == default or (default is None and role != "reject" and default_btn is None):
                default_btn = btn
        layout.addLayout(button_row)

        if default_btn is not None:
            default_btn.setDefault(True)
            default_btn.setFocus()

    def _on_button(self, label, role):
        self.clicked_label = label
        if role == "reject":
            self.reject()
        else:
            self.accept()


class TextPromptDialog(FramelessDialog):
    """Asks for one line of text, with its own on-screen keyboard (the
    main window's keyboard can't type into a modal dialog), none in the
    Desktop layout (a real keyboard). `validator`
    maps the text to the value to return, or raises ValueError whose
    message is shown under the field - the dialog stays open until the
    text is valid or the operator cancels."""

    def __init__(self, parent, title, label, text="", confirm="OK", validator=None, secret=False):
        super().__init__(parent, title)
        self._validator = validator
        self.value = None
        layout = self.panel_layout
        layout.addWidget(title_label(title))

        prompt = QLabel(label)
        prompt.setStyleSheet(f"color: {TEXT_COLOR}; background: transparent;")
        layout.addWidget(prompt)

        self._edit = QLineEdit(text)
        if secret:
            # A password or key: dots on the screen, no copy out of the field.
            self._edit.setEchoMode(QLineEdit.Password)
        self._edit.setMinimumHeight(_BUTTON_MIN_HEIGHT)
        self._edit.setStyleSheet(
            f"QLineEdit {{ background-color: {APP_BG}; color: {TEXT_COLOR}; "
            f"border: 1px solid {BORDER}; border-radius: 4px; padding: 4px 8px; font-size: 15px; }}"
            f"QLineEdit:focus {{ border: 1px solid {ACCENT}; }}"
        )
        self._edit.returnPressed.connect(self._on_confirm)
        self._edit.textChanged.connect(lambda _text: self._error.setText(""))
        layout.addWidget(self._edit)

        self._error = QLabel("")
        self._error.setStyleSheet(f"color: {STATUS_HIGH}; background: transparent;")
        layout.addWidget(self._error)

        # Desktop layout: typed on the real keyboard, as everywhere in it
        # (no on-screen keyboard); a smaller dialog over the page.
        if not interface_config.is_desktop():
            keyboard = OnScreenKeyboardWidget()
            keyboard.hideRequested.connect(keyboard.hide)
            layout.addWidget(keyboard)

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        button_row.addStretch(1)
        cancel_btn = dialog_button("Cancel", "reject")
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)
        confirm_btn = dialog_button(confirm, "accept")
        confirm_btn.clicked.connect(self._on_confirm)
        button_row.addWidget(confirm_btn)
        layout.addLayout(button_row)

        # Select the base name (not the extension) so typing replaces it.
        stem_length = text.rfind(".") if "." in text[1:] else len(text)
        self._edit.setSelection(0, stem_length)
        self._edit.setFocus()

    def _on_confirm(self):
        text = self._edit.text()
        try:
            self.value = self._validator(text) if self._validator else text
        except ValueError as exc:
            self._error.setText(str(exc))
            return
        self.accept()


def show_info(parent, title, text):
    MessageDialog(parent, title, text, INFO).exec()


def show_warning(parent, title, text):
    MessageDialog(parent, title, text, WARNING).exec()


def show_error(parent, title, text):
    MessageDialog(parent, title, text, ERROR).exec()


def ask_confirm(parent, title, text, confirm="Yes", cancel="No", destructive=False):
    """True when the user picks `confirm`; Esc and `cancel` give False."""
    dialog = MessageDialog(
        parent, title, text, QUESTION,
        buttons=((cancel, "reject"), (confirm, "destructive" if destructive else "accept")),
    )
    return dialog.exec() == QDialog.Accepted


def ask_choice(parent, title, text, choices, default=None, cancel="Cancel"):
    """The label of the picked button among `choices` (shown after
    `cancel`), or None for `cancel` and Esc."""
    dialog = MessageDialog(
        parent, title, text, QUESTION,
        buttons=((cancel, "reject"), *((label, "accept") for label in choices)),
        default=default,
    )
    if dialog.exec() != QDialog.Accepted:
        return None
    return dialog.clicked_label


class CountdownDialog(MessageDialog):
    """A question that answers itself with `cancel` after `seconds`: for a
    change that may leave the operator unable to answer (a screen turned
    the wrong way, a touch panel that no longer lines up). `text` holds
    "{seconds}", filled in each second."""

    def __init__(self, parent, title, text, seconds, confirm, cancel):
        super().__init__(parent, title, text.format(seconds=seconds), QUESTION,
                         buttons=((cancel, "reject"), (confirm, "accept")))
        self._text = text
        self.seconds_left = seconds
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self):
        self.seconds_left -= 1
        if self.seconds_left <= 0:
            self._timer.stop()
            self.reject()
            return
        self.body_label.setText(self._text.format(seconds=self.seconds_left))
        # The window behind may have just changed size (a turned screen).
        self.center_on_host()


class BusyDialog(MessageDialog):
    """"Please wait" with no buttons, over the window while the UI thread
    is busy (saving settings, rebuilding the UI). It is modal, so taps made
    during the freeze land on it and are dropped, not on a button behind
    that the operator never meant to press. Esc doesn't close it: only the
    code that opened it does (finish)."""

    def __init__(self, parent, title, text):
        super().__init__(parent, title, text, INFO, buttons=())
        self.setWindowModality(Qt.ApplicationModal)

    def show_now(self):
        """Show and paint it before the busy work starts: that work blocks
        the event loop, so a plain show() would only appear after it."""
        self.show()
        self.raise_()
        self.repaint()
        # Map and paint the window, but don't run taps yet.
        for _ in range(3):
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

    def reject(self):
        # Esc / close: ignored, the work isn't done yet.
        pass

    def finish(self):
        self.done(QDialog.Accepted)


def ask_confirm_countdown(parent, title, text, seconds, confirm="Keep", cancel="Undo"):
    """True only when the user picks `confirm` within `seconds`; `cancel`,
    Esc and the time running out give False."""
    return CountdownDialog(parent, title, text, seconds, confirm, cancel).exec() == QDialog.Accepted


def ask_text(parent, title, label, text="", confirm="OK", validator=None, secret=False):
    """The entered text (passed through `validator`), or None on Cancel.
    `secret`: typed as dots (a password, an API key)."""
    dialog = TextPromptDialog(parent, title, label, text, confirm, validator, secret)
    return dialog.value if dialog.exec() == QDialog.Accepted else None
