# Program page text zoom

`widgets/gcode_editor.py`: `GcodeEditor.set_zoom(percent)` and
`GcodeZoomBar(editor, view)`; wired in `widgets/stackside.py` for the
Load File viewer (`"viewer"`) and the Editor (`"editor"`).

- The zoom scales the editor settings' font size
  (`gcode_editor_config.load_editor_settings`, QSettings
  `gcode_editor/font_size`) with a fractional point size, so a later
  font change in settings keeps the zoom. Floor 4 pt.
- Saved per view in QSettings `gcode_editor/zoom_viewer` /
  `zoom_editor` (`load_zoom` / `save_zoom`). Read back through
  `clamp_zoom`: a hand-edited or broken value falls back to 100 %; an
  unknown view name raises, so no other key can be written through it.
  `reset_editor_settings` clears them with the rest of the group.
- Kept in QSettings, not in the widget module, because a theme change
  rebuilds (and reloads) the page.
- `GcodeZoomBar` is a slider (130 × 38 px) and the percentage, put in
  each tab's header row before the buttons (`header.insertWidget` at the
  slot after the stretch) instead of a row of its own. The − / + buttons
  were dropped to make it fit; `zoom_in` / `zoom_out` remain (whole 10 %
  steps) for keys or a pinch later.
- "Start from line N" is as wide as its text (`_fit_start_from_line`,
  at each new N): text, 8 px padding each side, border. The size hint
  doesn't count the stylesheet padding, so Qt squeezed its label; the old
  fix, a minimum width for a 5-digit N, left empty room around a short
  N that the operator didn't want.

## Find a line

`GcodeEditor.search(query)`: digits go to that line; anything else finds
the next line containing it (case-insensitive) from the line after the
cursor, wrapping to the top, so repeating walks through the matches.
Returns False when nothing matches, and the cursor stays. The query is
stripped and capped at `SEARCH_MAX_LENGTH` (64), also the line edit's
max length.

`stackside._build_program_search()` puts a line edit and **Find** in the
program tab bar's top-right corner (`setCornerWidget`); it searches the
open tab (in Macros, the open macro's code).
- The fields are 28 px (`_SEARCH_HEIGHT`), with 2 px above and 6 px
  below (`_SEARCH_BOTTOM_GAP`), and the box has that fixed height
  (36 px). With 30 px fields the box was taller than the tab bar, and Qt
  dropped the bottom margin, so the fields sat on the line under the
  tabs. A miss turns the field's border `START_LINE_ORANGE` until the
text changes (no dialog to dismiss on a touch screen). In Load File the
found line becomes the cursor line, so Start from line follows it.

Tests: `tests/test_program_page.py`.
- Tests: `tests/test_gcode_zoom.py` (settings are patched, the user's
  QSettings aren't touched).
