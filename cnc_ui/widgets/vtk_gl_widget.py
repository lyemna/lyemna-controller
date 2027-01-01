# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A VTK view drawn inside Qt's own window picture (a QOpenGLWidget), not
as a native window of its own.

VTK's Python QVTKRenderWindowInteractor is a native window (winId, paint
on screen): Qt can't draw over it, so every panel over the 3D view had to
be a native window too (33 of them). Native windows keep their old pixels
and size when the window changes, which left copies of old panels on the
screen and made every resize slow. Here VTK renders into its own
framebuffer (vtkGenericOpenGLRenderWindow, the window C++'s
QVTKOpenGLNativeWidget uses) and the picture is copied into the widget's
framebuffer at each paint: the panels over it are ordinary widgets again.

Rendering happens only in paintGL. VTK's own render requests (the
interactor styles while orbiting, Render() from the app) become a Qt
update: vtkRenderWindowInteractor::Render() fires RenderEvent for exactly
this, with its own rendering switched off (EnableRenderOff).

Mouse and keys reach VTK through VTK's own QVTKRenderWindowInteractor
methods, reused as they are.

make_vtk_widget gives VTK's native widget instead at a fractional scale
(Desktop's 0.8: Qt 6.8 draws a window holding a QOpenGLWidget wrongly
there, see native_wanted) or with LYEMNA_VTK_NATIVE=1;
LYEMNA_VTK_NATIVE=0 forces this one. Without Qt's OpenGL widgets module
(Debian splits PySide6 by module: python3-pyside6.qtopenglwidgets), it
gives the native widget too, with a warning in the log, rather than the
controller failing to start.
"""

import logging
import os
import weakref

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QGuiApplication, QSurfaceFormat
from PySide6.QtWidgets import QSizePolicy, QWidget

try:
    from PySide6.QtOpenGLWidgets import QOpenGLWidget
except ImportError:  # its Debian package isn't installed: native widget only
    QOpenGLWidget = None
from vtkmodules.qt import QVTKRenderWindowInteractor as _qvtk
from vtkmodules.vtkRenderingOpenGL2 import vtkGenericOpenGLRenderWindow
from vtkmodules.vtkRenderingUI import vtkGenericRenderWindowInteractor

log = logging.getLogger(__name__)
_NATIVE_ENV = "LYEMNA_VTK_NATIVE"
_MISSING_GL_PACKAGE = "python3-pyside6.qtopenglwidgets"
_GL_LEQUAL = 0x0203
_GL_DRAW_FRAMEBUFFER = 0x8CA9
_Base = _qvtk.QVTKRenderWindowInteractor
# The VtkGLWidgets alive (repaint_window_if_fractional acts only then).
_composited = weakref.WeakSet()


def surface_format():
    """OpenGL 3.2 core: what VTK 9 needs (the Pi's V3D reports 3.2 with
    main.py's Mesa override); depth and stencil for VTK's passes."""
    fmt = QSurfaceFormat()
    fmt.setRenderableType(QSurfaceFormat.OpenGL)
    fmt.setVersion(3, 2)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setAlphaBufferSize(8)
    return fmt


def is_fractional(ratio):
    return abs(ratio - round(ratio)) > 1e-6


def screen_ratio(widget=None):
    """The device pixel ratio `widget` (or the primary screen) draws at:
    Qt's scale (QT_SCALE_FACTOR, Desktop's 0.8) times the screen's."""
    if widget is not None:
        return widget.devicePixelRatioF()
    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen is not None else 1.0


def native_wanted(environ=None, ratio=1.0):
    """VTK's native widget: LYEMNA_VTK_NATIVE=1, or a fractional scale
    unless LYEMNA_VTK_NATIVE=0.

    At a fractional scale (Desktop's 0.8, a 125 % Windows screen) Qt 6.8
    draws a window that holds a QOpenGLWidget wrongly: each small repaint
    lands short, so a text field kept showing its old text while being
    typed in, a hover colour stayed on a button, pieces of the old page
    stayed after a page change. Checked on the Pi with a plain window (a
    QOpenGLWidget and line edits at QT_SCALE_FACTOR 0.8: wrong; the same
    without the QOpenGLWidget, or at 1: right). The native widget doesn't
    put the window in that mode; Qt makes the panels over it native."""
    value = (environ if environ is not None else os.environ).get(_NATIVE_ENV)
    if value == "1":
        return True
    if value == "0":
        return False
    return is_fractional(ratio)


def make_vtk_widget(parent=None):
    """The app's VTK view: VtkGLWidget, or VTK's own native widget at a
    fractional scale or with LYEMNA_VTK_NATIVE=1 (native_wanted)."""
    if QOpenGLWidget is None:
        _warn_missing_gl_widgets()
        return _Base(parent)
    if native_wanted(ratio=screen_ratio(parent)):
        return _Base(parent)
    return VtkGLWidget(parent)


_warned = []


def _warn_missing_gl_widgets():
    """Once per run: the 3D views work, but as native windows (slower
    resizes, panels over them made native)."""
    if not _warned:
        _warned.append(True)
        log.warning("PySide6.QtOpenGLWidgets is missing: the 3D views use VTK's native widget. "
                    "Install it with: sudo apt install %s", _MISSING_GL_PACKAGE)


def repaint_window_if_fractional(widget):
    """Repaint `widget`'s whole window once, at a fractional scale only.

    With a QOpenGLWidget in it, Qt (6.8) draws the whole window through
    OpenGL; at a fractional scale (Desktop's 0.8, a 125 % Windows screen)
    the area it redraws when part of the window changes is rounded short,
    and a band of the old picture stayed on the screen: the 3D view's DRO
    and buttons, or the Zones map's caption, above the Design drawing after
    a page change. Seen on the Pi at 0.8; not at 1, nor with VTK's native
    widget. Called when a view is hidden, shown, moved or resized and when
    a column changes page: rare events, never while orbiting. Only while a
    VtkGLWidget exists (at a fractional scale the native widget is the
    default, native_wanted; this is for LYEMNA_VTK_NATIVE=0). Returns
    whether it repainted."""
    if not _composited or not is_fractional(widget.devicePixelRatioF()):
        return False
    window = widget.window()
    if window is not None and window is not widget:
        window.update()
    return True


class FractionalRepaint(QObject):
    """repaint_window_if_fractional when a watched widget is resized,
    moved, shown or hidden (the main window's columns, whose parts move
    after a page change: the Design section's own column width, Spindle /
    Feed / Main hidden), and again SETTLE_MS after the last of them: the
    Zones map and the Design drawing still redrew part of themselves
    after that and left the band (seen on the Pi; a repaint 150 ms later
    cleared it). On the widgets it watches only, never on the application."""

    SETTLE_MS = 150
    _EVENTS = (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide)

    def __init__(self, parent):
        super().__init__(parent)
        self._window_of = parent
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(self.SETTLE_MS)
        self._settle.timeout.connect(self._repaint_now)

    def watch(self, widget):
        widget.installEventFilter(self)

    def poke(self, *_args):
        """A change now (a page shown): repaint now and once it settles."""
        if repaint_window_if_fractional(self._window_of):
            self._settle.start()

    def _repaint_now(self):
        repaint_window_if_fractional(self._window_of)

    def eventFilter(self, watched, event):
        if event.type() in self._EVENTS:
            self.poke()
        return False


class VtkGLWidget(QOpenGLWidget or QWidget):  # never made without QOpenGLWidget
    """The calls the app uses on QVTKRenderWindowInteractor:
    GetRenderWindow(), Render(), Finalize(), the interactor's methods
    (Initialize, Start...) through attribute lookup, and its mouse / key
    handling."""

    def __init__(self, parent=None):
        super().__init__(parent)
        _composited.add(self)
        self.setFormat(surface_format())
        self._RenderWindow = vtkGenericOpenGLRenderWindow()
        rw = self._RenderWindow
        rw.SetOwnContext(False)
        rw.SetFrameBlitModeToNoBlit()       # paintGL copies it into Qt's framebuffer
        rw.SetReadyForRendering(False)
        self._Iren = vtkGenericRenderWindowInteractor()
        self._Iren.SetRenderWindow(rw)
        # Every render request becomes one Qt repaint (Qt merges them).
        self._Iren.EnableRenderOff()
        self._Iren.AddObserver("RenderEvent", self._on_render_request)
        rw.AddObserver("WindowMakeCurrentEvent", self._on_make_current)
        self._Iren.AddObserver("CreateTimerEvent", self.CreateTimer)
        self._Iren.AddObserver("DestroyTimerEvent", self.DestroyTimer)
        rw.AddObserver("CursorChangedEvent", self.CursorChangedEvent)
        self._Timer = QTimer(self)
        self._Timer.timeout.connect(self.TimerEvent)
        self._gl_ready = False
        self._painting = False
        self._finalized = False
        # What VTK's own mouse / key methods keep between events.
        self._ActiveButton = _qvtk.MouseButton.NoButton
        self._QVTKRenderWindowInteractor__saveX = 0
        self._QVTKRenderWindowInteractor__saveY = 0
        self._QVTKRenderWindowInteractor__saveModifiers = _qvtk.KeyboardModifier.NoModifier
        self._QVTKRenderWindowInteractor__saveButtons = _qvtk.MouseButton.NoButton
        self._QVTKRenderWindowInteractor__wheelDelta = 0
        self.setMouseTracking(True)
        self.setFocusPolicy(_qvtk.FocusPolicy.WheelFocus)
        self.setSizePolicy(QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding))

    # -- the QVTKRenderWindowInteractor calls the app uses -----------------

    def __getattr__(self, attr):
        # As VTK's widget: unknown names are the interactor's (Initialize,
        # Start, GetEventPosition...).
        if attr.startswith("_"):
            raise AttributeError(attr)
        iren = self.__dict__.get("_Iren")
        if iren is not None and hasattr(iren, attr):
            return getattr(iren, attr)
        raise AttributeError(f"{type(self).__name__} has no attribute {attr!r}")

    def GetRenderWindow(self):
        return self._RenderWindow

    def Render(self):
        self.update()

    def Finalize(self):
        """Release VTK's GL resources while the context still exists (the
        app calls it before deleting the widget)."""
        if self._finalized:
            return
        self._finalized = True
        self._Timer.stop()
        if self._gl_ready and self.context() is not None:
            self.makeCurrent()
            self._RenderWindow.ReleaseGraphicsResources(self._RenderWindow)
            self._RenderWindow.Finalize()
            self.doneCurrent()
        self._gl_ready = False

    def sizeHint(self):
        return _Base.sizeHint(self)

    # -- VTK -> Qt ---------------------------------------------------------

    def _on_render_request(self, *_args):
        if not self._painting and not self._finalized:
            self.update()

    def _on_make_current(self, *_args):
        # Inside paintGL the context is current and Qt's framebuffer is
        # bound for VTK's state: making it current again would rebind it in
        # the middle of VTK's frame (a black picture).
        if self._gl_ready and not self._painting and self.context() is not None:
            self.makeCurrent()

    def initializeGL(self):
        # Again after a new context (the widget moved to another window).
        context = self.context()
        context.aboutToBeDestroyed.connect(self._on_context_lost)
        self._RenderWindow.InitializeFromCurrentContext()
        self._RenderWindow.SetMapped(True)
        self._RenderWindow.SetIsDirect(True)
        self._RenderWindow.SetSupportsOpenGL(True)
        self._gl_ready = True

    def _on_context_lost(self):
        if self._gl_ready and not self._finalized:
            self.makeCurrent()
            self._RenderWindow.ReleaseGraphicsResources(self._RenderWindow)
            self.doneCurrent()
        self._gl_ready = False

    # -- a fractional scale (Desktop's 0.8, a 125 % Windows screen) ---------

    def _repaint_window_if_fractional(self):
        repaint_window_if_fractional(self)

    def showEvent(self, event):
        super().showEvent(event)
        self._repaint_window_if_fractional()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._repaint_window_if_fractional()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._repaint_window_if_fractional()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._repaint_window_if_fractional()

    def resizeGL(self, width, height):
        ratio = self.devicePixelRatioF()
        w, h = int(round(width * ratio)), int(round(height * ratio))
        self._RenderWindow.SetDPI(int(round(72 * ratio)))
        self._RenderWindow.SetSize(w, h)
        self._Iren.SetSize(w, h)
        self._Iren.ConfigureEvent()

    def paintGL(self):
        if not self._gl_ready or self._finalized:
            return
        rw = self._RenderWindow
        self._painting = True
        state = rw.GetState()
        try:
            # Qt changed the GL state (and bound its framebuffer) behind
            # VTK's cache: start from what is really set.
            state.Reset()
            state.Push()
            state.vtkglDepthFunc(_GL_LEQUAL)       # Qt leaves GL_LESS
            rw.SetReadyForRendering(True)
            rw.SetIsCurrent(True)
            rw.Render()
            state.PushDrawFramebufferBinding()
            state.vtkglBindFramebuffer(_GL_DRAW_FRAMEBUFFER, self.defaultFramebufferObject())
            rw.BlitDisplayFramebuffer()
            state.PopDrawFramebufferBinding()
        finally:
            rw.SetReadyForRendering(False)
            state.Pop()
            self._painting = False

    # -- VTK's own timer and cursor handling -------------------------------

    CreateTimer = _Base.CreateTimer
    DestroyTimer = _Base.DestroyTimer
    TimerEvent = _Base.TimerEvent
    CursorChangedEvent = _Base.CursorChangedEvent
    ShowCursor = _Base.ShowCursor
    HideCursor = _Base.HideCursor
    _CURSOR_MAP = _Base._CURSOR_MAP

    # -- mouse and keys: VTK's own methods ---------------------------------

    _GetKeyCharAndKeySym = _Base._GetKeyCharAndKeySym
    _GetCtrlShift = _Base._GetCtrlShift
    _getPixelRatio = staticmethod(_Base._getPixelRatio)
    _setEventInformation = _Base._setEventInformation
    enterEvent = _Base.enterEvent
    leaveEvent = _Base.leaveEvent
    mousePressEvent = _Base.mousePressEvent
    mouseReleaseEvent = _Base.mouseReleaseEvent
    mouseMoveEvent = _Base.mouseMoveEvent
    keyPressEvent = _Base.keyPressEvent
    keyReleaseEvent = _Base.keyReleaseEvent
    wheelEvent = _Base.wheelEvent
    mouseDoubleClickEvent = _Base.mousePressEvent
