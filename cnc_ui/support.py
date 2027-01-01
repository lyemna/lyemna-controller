# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Bug reports: who to write to, and what to send. No Qt widgets (QSettings
only, imported when used), so it is tested on its own.

Nothing is sent by the controller. A report is a text file the operator
can read first (save_report, private to the user), and an e-mail opened
in their own mail program (mailto_url) with a short summary; they attach
the file and press Send themselves. The contact is Lyemna's support
address by default, changed in Settings › Logs; a problem that comes from
a plugin goes to that plugin's author (its plugin.json "contact"), when it
gives one.
"""

import os
import platform
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

DEFAULT_CONTACT = "contact.lyemna@gmail.com"
_KEY = "support/contact"
# A plain address: no spaces, no mailto: options (?subject=...&bcc=...).
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
MAILTO_BODY_MAX = 1800      # mail programs cut long mailto: links
REPORT_LOG_LINES = 400
MAX_REPORTS = 20


def valid_email(text):
    return isinstance(text, str) and len(text) <= 254 and bool(_EMAIL.match(text.strip()))


def _settings(settings):
    if settings is not None:
        return settings
    from PySide6.QtCore import QSettings  # noqa: PLC0415

    from .radial_menu_config import APP, ORG  # noqa: PLC0415

    return QSettings(ORG, APP)


def load_contact(settings=None):
    """The address bug reports go to (Settings › Logs), or the default."""
    value = _settings(settings).value(_KEY, "")
    return value.strip() if isinstance(value, str) and valid_email(value) else DEFAULT_CONTACT


def save_contact(address, settings=None):
    address = (address or "").strip()
    if not valid_email(address):
        raise ValueError("Type an e-mail address, like name@example.com.")
    store = _settings(settings)
    store.setValue(_KEY, address)
    store.sync()
    return address


def contact_for(finding, plugin_contact=None):
    """(address, name) to write to about `finding`: a plugin's author when
    the problem is the plugin's and it gives an address
    (plugin_contact(plugin_id) -> (email or "", name)), else the
    controller's contact."""
    plugin = getattr(finding, "plugin", "") if finding is not None else ""
    if plugin and plugin_contact is not None:
        email, name = plugin_contact(plugin)
        if valid_email(email or ""):
            return email.strip(), name or plugin
    return load_contact(), "Lyemna"


def system_info():
    """A few lines on this computer and the controller, for the report."""
    from .version import APP_VERSION  # noqa: PLC0415

    lines = [f"Controller: Lyemna Controller {APP_VERSION}",
             f"Python: {sys.version.split()[0]}",
             f"System: {platform.platform()}",
             f"Machine: {platform.machine()}"]
    try:
        import linuxcnc  # noqa: PLC0415

        lines.append(f"LinuxCNC: {getattr(linuxcnc, 'version', 'installed')}")
    except ImportError:
        lines.append("LinuxCNC: not installed (simulation)")
    return lines


def report_text(findings, log_lines, info=None, note=""):
    """The whole report, as plain text the operator can read: what went
    wrong (each problem with its place and fix), the system, then the
    last REPORT_LOG_LINES lines of the log."""
    out = ["Lyemna Controller - problem report", f"Made: {time.strftime('%Y-%m-%d %H:%M:%S')}", ""]
    if note:
        out += ["Note from the operator:", note.strip()[:2000], ""]
    out.append("PROBLEMS")
    if not findings:
        out.append("  (none recognised: see the log below)")
    for n, f in enumerate(findings, 1):
        out.append(f"{n}. {f.title}" + (f"  [plugin: {f.plugin}]" if f.plugin else ""))
        out.append(f"   What: {f.what}")
        if f.where:
            out.append(f"   Where: {f.where}")
        if f.detail:
            out.append(f"   Log: {f.detail}")
    out += ["", "SYSTEM"] + [f"  {line}" for line in (info if info is not None else system_info())]
    out += ["", f"LOG (last {REPORT_LOG_LINES} lines)"] + list(log_lines)[-REPORT_LOG_LINES:]
    return "\n".join(out) + "\n"


def reports_dir():
    from .app_log import state_dir  # noqa: PLC0415

    path = state_dir() / "reports"
    path.mkdir(exist_ok=True)
    if os.name != "nt":
        os.chmod(path, 0o700)
    return path


def save_report(text, folder=None):
    """Write the report (atomically, readable by the user only) and keep
    the newest MAX_REPORTS. Returns its path."""
    folder = Path(folder) if folder is not None else reports_dir()
    path = folder / time.strftime("lyemna-report-%Y%m%d-%H%M%S.txt")
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(tmp, path)
    old = sorted(folder.glob("lyemna-report-*.txt"))[:-MAX_REPORTS]
    for stale in old:
        try:
            stale.unlink()
        except OSError:
            pass
    return path


def mailto_url(to, finding, report_path=None):
    """A mailto: link for the operator's mail program: the subject names
    the problem, the body says what, where and how it happened, and where
    the full report file is (to attach: a mailto: link can't attach it)."""
    from .version import APP_VERSION  # noqa: PLC0415

    if not valid_email(to):
        raise ValueError("The contact address is not valid: check Settings › Logs.")
    title = finding.title if finding is not None else "Problem report"
    subject = f"[Lyemna Controller {APP_VERSION}] {title}"[:150]
    body = ["Hello,", "", "the controller reported a problem.", ""]
    if finding is not None:
        body += [f"Problem: {finding.title}", f"What: {finding.what}"]
        if finding.where:
            body.append(f"Where: {finding.where}")
        if finding.detail:
            body.append(f"Log line: {finding.detail}")
    body += ["", "What I was doing:", "", ""]
    if report_path is not None:
        body += [f"The full report is attached: {Path(report_path).name}",
                 f"(saved on the controller in {Path(report_path).parent})"]
    text = "\n".join(body)
    if len(text) > MAILTO_BODY_MAX:
        cut = "\n[...cut: see the report]"
        text = text[:MAILTO_BODY_MAX - len(cut)] + cut
    return f"mailto:{to}?subject={quote(subject)}&body={quote(text)}"
