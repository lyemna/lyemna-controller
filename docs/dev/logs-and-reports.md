# Logs, problem explanations and bug reports

When something goes wrong the controller says **what happened, why, and how
to fix it**, points at **where** (a file and line), shows the log with those
lines marked, links to the manual, and lets the operator send a bug report.
Operator side: `docs/user/troubleshooting.md` ("When something goes wrong",
"Logs and bug reports").

## Pieces

| File | Qt | What |
|---|---|---|
| `cnc_ui/app_log.py` | no | The log: private rotating file, in-memory recent lines, faulthandler, uncaught-exception hooks, session and "UI started" markers. |
| `cnc_ui/diagnosis.py` | no | The known problems (`RULES`), plugin rules and reported problems, `diagnose(lines)`, native crashes, the last session. |
| `cnc_ui/support.py` | QSettings only | The contact address, the report text and file, the `mailto:` link. |
| `cnc_ui/launcher.py` | no | `python3 main.py`: runs `linuxcnc ini` on a pty and keeps its output. |
| `cnc_ui/problem_samples.py` | no | Sample problems for Settings › Logs › Simulate and the tests. |
| `widgets/problem_dialog.py` | yes | `ProblemDialog`: the problem window. |
| `widgets/logs_settings_page.py` | yes | Settings › Logs. |
| `main.py`, `main_window.py` | yes | Wiring (below). |

## Files

All in the state folder, made `0700`; every file `0600`:
`$LYEMNA_STATE_DIR` (tests), else `%LOCALAPPDATA%\Lyemna` on Windows, else
`$XDG_STATE_HOME/lyemna` (`~/.local/state/lyemna`).

| File | What |
|---|---|
| `logs/lyemna.log` (+ `.1`..`.4`) | Every log record at INFO and above, 1 MB each. |
| `logs/crash-native.log` | faulthandler's dumps (segfaults, aborts). Each session writes a `=== session <pid> <time> ===` mark, so `last_native_crash()` reads only the last session's dump. |
| `logs/startup.log` | What `linuxcnc` printed at the last start through the launcher (2 MB at most). |
| `session.json` | `{"pid", "started", "version"}` while the UI runs; removed on a clean exit. |
| `ui-started` | Written once the window shows: tells the launcher a later LinuxCNC exit is not a failed start. |
| `reports/lyemna-report-*.txt` | Saved bug reports, the newest 20. |
| `theme-imports.json` | Not a log: theme_reload's import graph of the UI modules, kept so a theme change doesn't parse them again (`docs/dev/screen-layout.md`). |

Logs may hold file names and G-code lines; they never leave the computer
unless the operator sends a report themselves.

## Flows

**At start (`main.py`).** `app_log.setup()`, then `_previous_crash()`:
when `session.json` names a process that is gone, `diagnosis.previous_session`
reads the native dump and the last session's log (after its
`Controller started` line). This runs **before** `begin_session()`, which
writes the new marks. The result goes to `window.set_previous_crash()`. Four
seconds after the window shows, `_check_start` opens the problem window for
it, then for any ERROR logged while starting.

**The controller's own code fails at start.** `main.py` imports only
`app_log`, `diagnosis` and `version` at the top; `_load_ui()` then imports
the UI inside a `try`, and `CncMainWindow(...)` is built inside one too. An
error there (a typo in any module, a broken update) is logged with its
traceback and shown in the problem window as "A file of the controller has
an error" (`code_load_error`: the error is in a file's top level, the
`<module>` frame), with the file and line; then the app quits. For this,
`cnc_ui/__init__.py` and `cnc_ui/widgets/__init__.py` import nothing at the
top (their names load on first use), or a broken page would break the
problem window's own import. Import widgets from their own modules
(`from .widgets.topbar import TopBarWidget`): theme_reload orders its
reloads by those imports. If the problem window itself can't load, a plain
Qt message box shows the same text. The UI process writes `start-explained`,
so the launcher doesn't show the same failure twice.

**LinuxCNC fails to start.** `python3 main.py [ini]` on Linux runs
`launcher.run(["linuxcnc", ini])` instead of `exec`. On a pty, LinuxCNC's
script sees a terminal (`tty -s`), so it prints its errors (HAL's included)
instead of hiding them in `/tmp` and opening its own Tk window
(`show_errors.tcl`). The output is passed on to the terminal, saved to
`startup.log`, cleaned of colour codes, and kept for `diagnose`. If the exit
code is not 0 and the UI never started, the problem window opens on its own
(Quit closes it). If the UI started but left its `session.json` behind (a
native crash: LinuxCNC exits with its display), the crash window shows
right away and the session is ended so the next start doesn't repeat it.
`LYEMNA_NO_LAUNCHER=1` gives the old `exec`. `linuxcnc ini` started by hand
is not watched; the next start still finds a crash.

**An uncaught exception.** `app_log.install_excepthook` logs it (CRITICAL,
`lyemna.crash`, with the traceback) and emits `CncMainWindow.unexpectedError`,
a queued signal, so a thread's error reaches the GUI thread. The app goes on:
an error in one button must not take the machine's screen away. One window at
a time, and at most one every 10 s; others are only logged.

**A problem logged.** The Machine page's Problems tab logs each message
(`lyemna.problems`, WARNING), so Settings › Logs lists it with the others.

## diagnose(lines)

`diagnose` reads text lines (`app_log.recent_lines()` splits a record with a
traceback into lines) and returns `Finding`s, in order, one per kind and place:

1. A `Traceback (most recent call last):` block: its last frame in the repo
   or in a plugin is the place (`where`). The frame, its source line and
   the exception line are marked. The exception line is matched against the
   rules too, so a known error keeps its own explanation.
2. Each line against the rules, first match wins (most specific first).
3. With `include_generic`, an `ERROR` / `CRITICAL` line no rule knows
   becomes "An error was logged", but not when a traceback follows it.
4. With `include_reported`, the problems reported while running (`report()`).

A `Finding`'s `lines` are indexes into the `lines` given; the dialog marks
them in its log view. `plugin` routes the bug report to that plugin's
author.

## Add a known problem (a developer)

1. Find the text the problem really prints: run it, or look in
   `startup.log` / `lyemna.log`.
2. Add a rule to `RULES` in `cnc_ui/diagnosis.py`, above any more general
   rule that would also match:

   ```python
   _r("spindle_vfd",                                  # unique key
      r"(?i)vfd(?P<n>\d+)?: no (?:reply|answer)",     # named groups fill {n}
      "The spindle drive does not answer",            # title: short, the operator's words
      "The controller got no answer from spindle drive {n}.",   # what happened
      "Its RS-485 cable is loose, or the drive is off.",        # why
      ["Check the drive's power.",                    # how to fix: steps, in order
       "Check the RS-485 cable at both ends."],
      "The spindle doesn't start"),                   # a "## " heading in troubleshooting.md
   ```

   Texts are plain words for an operator: no code, no stack traces. A step
   that is a command says what it shows. Never suggest something unsafe
   (making a device world-writable, bypassing the E-stop).
3. Add the heading to `docs/user/troubleshooting.md` (`## The spindle
   doesn't start`). `test_every_help_heading_is_in_the_manual` fails
   otherwise.
4. Add a test with the real line in `tests/test_logs_reports.py`. For one
   to try in the app, add a sample to `problem_samples.SAMPLES`, with
   `(SIMULATED)` in its lines: it appears in Settings › Logs › Simulate.
5. A problem the code finds itself (not in a log): call
   `diagnosis.report(title, what, why, fix, where=...)` and also log it.

## Plug in a problem (a plugin)

A plugin does not edit `RULES`; it uses its context (`docs/plugin-api.md`):

- `context.report_problem(text, why, fix)`: a problem the plugin finds
  itself. It goes to the Problems tab and the log, and with `why` / `fix` it
  is a reported Finding (`plugin` = the plugin's id).
- `context.add_problem_rule(pattern, title, what, why, fix)`: a rule of the
  plugin's own, checked (the pattern compiles and is at most 200 characters;
  texts at most 600; at most 20 rules per plugin) and removed when the
  plugin stops (`PluginManager._deactivate` → `diagnosis.remove_plugin`).
  Plugin rules are tried after the controller's.
- `"contact"` in `plugin.json` (validated by `support.valid_email`): Send
  Bug Report for that plugin's problems writes there, with the plugin's name.
  Without it, reports go to the controller's contact.

A traceback through `plugins/<id>/` or a `lyemna.plugins.<id>` log line is
tied to the plugin even without a rule.

## Bug reports

`support.report_text` gives the problems (title, what, where, log line), the
system (controller, Python, OS, LinuxCNC versions), the operator's note and
the last 400 log lines. Send Bug Report saves it (`save_report`, atomic,
`0600`) and opens a `mailto:` in the operator's mail program: the subject names
the problem, the body is short (at most 1800 characters: mail programs cut
long links) and names the report file to attach. **Nothing is sent by the
controller** (privacy, and no mail credentials on a machine). With no mail
program (a kiosk) the address is copied, and the report can go by USB stick.

The contact is `contact.lyemna@gmail.com` by default, changed in Settings ›
Logs (QSettings `support/contact`). Only a plain address is accepted, so a
saved value can't add `?bcc=` or headers to the link.

## Simulate (Developer mode)

Settings › Logs › Simulate a problem (shown with Settings › Interface ›
Developer mode):

- **HAL file error**, **EtherCAT master off**, **EtherCAT permission**,
  **Plugin error**: their sample lines go to the log (marked `SIMULATED`), and
  the window explains them. Nothing touches LinuxCNC.
- **Python error**: a `RuntimeError` raised in a timer, as a broken button
  would: the uncaught-error window.
- **Crash**: a real segfault (`faulthandler._sigsegv()`), to try the next
  start's window. Refused while the machine is on or a program runs
  (`CncMainWindow._crash_allowed`): LinuxCNC goes on without its screen, and
  the screen is how the operator stops a job.

## Tests

`tests/test_logs_reports.py`: each sample explained, HAL file and line,
traceback place, native crash, last session, plugin rules and context calls,
manifest `contact`, e-mail checks, `mailto:` length and encoding, private
files, session markers, the pty launcher, the dialog (marked lines, Help,
Send Bug Report) and the Logs page (address check, crash refused).
