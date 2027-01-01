# Help page

`cnc_ui/widgets/help_page.py` (`HelpPage`, a `QTabWidget`), built by
`stackside.py` for the Help section and bound by the main window
(`help_page.bind(bridge, startup_gcode_store)`).

| Tab | Code | Data |
|---|---|---|
| Manual | `DocBrowser(manual_chapters())` | `docs/user/*.md`, in `README.md` link order |
| G-code | `DocBrowser([gcode-reference.md])` | `docs/user/gcode-reference.md` |
| Drawings | `drawing_viewer.DrawingViewer` | `drawings/` next to the ini, or USB |
| Startup G-code | `StartupGcodePanel` | `startup_gcode_settings.json` (generated, gitignored) |
| About | `AboutPanel` | versions, ini path |

## Tab bar corner: text size and Fullscreen

`HelpPage._build_corner()` puts a `GcodeZoomBar` (30 px tall) and a
checkable Fullscreen `QToolButton` in the tab bar's top-right corner.
The one slider has two targets, switched by `_on_tab` with
`GcodeZoomBar.retarget(target, view, min, max, step, value)`:

- Manual / G-code: both `DocBrowser`s (`_DocsZoom`), 50-250 %, saved as
  zoom view `"help"` (QSettings `gcode_editor/zoom_help`). `set_zoom`
  rewrites the browser's stylesheet font size (14 px at 100 %); headings
  and code scale with it, images don't.
- Drawings: `DrawingViewer.set_zoom(percent)`, 25-800 % of Fit in steps
  of 25 (`drawing_viewer.ZOOM_SLIDER_STEP`), view `None` so nothing is
  saved (a drawing opens at Fit). When the viewer changes the zoom itself
  (a new drawing, Fit) it emits `zoomChanged(percent)` and the bar
  follows with `show_value`, which doesn't send the value back.

The slider is hidden on Startup G-code and About. One slider rather than
one per tab keeps the tab bars of all five tabs identical and leaves the
drawing's row for the page buttons and Fit.

Fullscreen emits `fullscreenToggled(bool)`; the main window
(`_set_help_fullscreen`) hides the top bar, the sidebar and the left
column (3D view and bottom panel) and lifts the right column's fixed
850 px width, so the page fills the window. The keyboard stays (search).
Exiting restores the fixed width. Unlike the 3D view's fullscreen, the
sidebar is hidden too, so no other section can open while the column is
wide; the button is the way back. A theme rebuild starts unfullscreened
(new widgets, new layout).

## The manual: one source for the app, the repository and the website

The customer manual is plain GitHub-flavoured Markdown in `docs/user/`
(no HTML, no front matter, relative links and `images/…` paths). The
same files are:

- rendered in the app by `QTextBrowser.setSource(..., MarkdownResource)`,
  which resolves relative images and links from the file's own URL;
- read on GitLab as they are;
- copied into the website (lyemna-web-app) as they are; see
  `docs/web-simulator.md` › Help page.

`README.md` is the front page and the table of contents: the chapter list
(`manual_chapters`) is the README followed by every `*.md` it links, in
order, once, if the file exists. A new chapter only needs a line in the
README.

Links: `DocBrowser` handles every click itself (`setOpenLinks(False)`).
`http(s)`/`mailto` go to `QDesktopServices`; a relative link opens only a
`.md` file in `docs/user/` itself, so a link can't make the viewer open
other files (`../../cnc_ui/...`, `../dev/...` are ignored).

Search: **Find** goes to the next match in the open chapter
(`QTextBrowser.find`), then opens the following chapters in turn (a plain
case-insensitive check of each file's text first), wrapping round. No
match turns the field orange. The query is capped at 64 characters.

`tests/test_help_page.py` also checks that every relative link and image
in `docs/user/*.md` exists.

## Screenshots

`tools/make_doc_screenshots.py` regenerates `docs/user/images/*.png`:

    QT_QPA_PLATFORM=offscreen python3 tools/make_doc_screenshots.py [--theme Blue]

Each page is built alone and grabbed offscreen (the whole main window
can't be: VTK crashes without a screen). `layout.png` is drawn from the
window's real proportions. The top bar is grabbed as its left half over
its right half. Images are at most 720 px wide, which fits the manual pane
without a sideways scroll. Pages are grabbed unbound (no machine): the
DRO reads 0 and buttons that need a machine are disabled. Rerun the script
after a UI change the manual shows. It reads the saved interface settings
(scrollbar width), so run it with the defaults for published images.

## Drawings

`drawing_viewer.open_drawing(path)` returns an object with `page_count`,
`aspect(page)` and `render(page, width) -> QImage`:

- PDF: `QtPdf.QPdfDocument` (imported lazily: Debian ships it as
  `python3-pyside6.qtpdf`, pip's PySide6 has it). Without it, PDFs give a
  message and images still work. Password-protected PDFs are refused.
- SVG: `QSvgRenderer` into a white `QImage`.
- PNG / JPG / BMP: `QImageReader` with `setAutoTransform` (EXIF rotation)
  and `setAllocationLimit(256 MB)`.

Untrusted files (USB): the extension must be in
`file_manager.DRAWING_EXTENSIONS`, the size at most 200 MB, the render
width at most 6000 px. Zoom is relative to the view's width (1 = Fit,
0.25 to 8), set from the tab bar slider (above); a Fit view re-renders
on resize. A drag pans
through `QScroller.grabGesture(..., LeftMouseButtonGesture)`. Pages are
drawn on white (drawings are black lines) in every theme.

The file browser is the usual `FileBrowserDialog` on
`file_manager.default_drawings_root()` (`drawings/`, gitignored).

Sample files: `tests/fixtures/drawings/sample-plate.{pdf,svg,png,jpg,bmp}`
are one made-up A4 sheet (a plate with holes, a pocket, dimensions and a
title block; the PDF has a second page, a hole table, for the page
buttons). `tests/test_help_page.py` opens each one. To try them in the
app:

    QT_QPA_PLATFORM=offscreen python3 tools/make_sample_drawings.py --install

which rewrites the fixtures and copies them to `drawings/samples/`
(Help › Drawings › Open Drawing › samples). The BMP is 1-bit to keep it
small; all five are about 420 KB together.

## Startup G-code

`cnc_ui/startup_gcode.py` (no Qt) checks and stores the lines;
`cnc_ui/startup_gcode_store.py` (`StartupGcodeStore`, machine side, kept
across a theme rebuild) loads them at `bind(bridge)` and sends them.

When: once per machine-on, as soon as the machine is on, every axis homed
(`homedChanged` all true) and the interpreter idle. Not again after a
program or a re-home; again after the next switch-on. LinuxCNC refuses MDI
before homing, hence the wait. Each line is one `bridge.mdi()`; a refused
line (the zone check, `mdiRefused`) stops the rest. The lines sent are
written to the Machine page's Output log.

Why so strict: the lines run without a confirmation. `check_line`
accepts only words that set a mode: the G-codes in `ALLOWED_G` (plane,
units, G40, G43/G49, G54-G59.3, G61/G61.1/G64, G80, distance and feed
modes, G97), M5/M9/M48, and F/P/Q/H (P and Q only with G64, H only with
G43, F > 0). Anything else is refused with a reason: axis words, S, T,
motion, G10/G28/G30/G38/G53/G92, M3/M4/M6/M7/M8/M62-M65, `#`, `[ ]`,
`o<…>`, N-words, control characters. At most 20 lines of 120 characters.

File: `{"enabled": bool, "lines": [str]}`, written atomically (temp file,
fsync, `os.replace`), mode 0644. A missing file is "on, no lines". A file
that fails the check (bad JSON, a refused line, wrong types, over 64 KB)
loads as **off** with a Problems entry, so nothing the operator didn't
check is sent.

**Run now** confirms first and sends the saved lines, not the text being
edited.

## About

Version (`version.APP_VERSION`), author, license (GPL-2.0-or-later
with the plugin exception and "without any warranty": the GPL asks an
interactive program to show this; `docs/dev/licensing.md`), ini path, `linuxcnc.version`, Qt /
PySide6, VTK, Python, OS and the manual's folder. The values are
HTML-escaped into a table.
