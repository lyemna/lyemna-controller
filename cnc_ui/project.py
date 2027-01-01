# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""A Design section project and its file (.lyp), the recent list and the
samples. No Qt.

A project file holds everything in the scene, so it opens as it was saved:

- the part (nccam/design.Design): the 2D plate and features, and the 3D
  features a plugin added (`model3d`). Both ways of modelling live there:
  classic features (sketches, extrudes, fillets, construction planes, each
  with its sketch, dimensions and constraints) and the node graph (the
  "nodes" entry, its positions and User Data, then the features it
  compiled to). Older .lyd files open as a project too (Import).
- the scene: which view was shown (2D drawing or 3D).
- a preview picture (PNG, `thumbnail`) for the Start page and Recent.
- name, description, when it was made and last saved, the app version.

`kind` is "part" today. Assemblies (parts placed together) and drawings
(sheets of a part's views) get their own kinds with their editors; a file
of a kind this version doesn't know is refused with that reason rather
than opened half-understood.

A project file is untrusted input: `from_dict` checks the format, the
version, every field, the size and the picture (a real PNG within size
limits), and raises ProjectError (a message for the operator) instead of
building anything half-valid. Files are written atomically.
"""

import base64
import binascii
import json
import os
import re
import struct
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import app_log
from .nccam import design as d
from .version import APP_VERSION

FORMAT = "lyemna-project"
FILE_VERSION = 1
EXTENSION = ".lyp"
KINDS = ("part",)
# Shown on the Start page, made when their editors come.
PLANNED_KINDS = ("assembly", "drawing")
VIEWS = ("2d", "3d")
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_THUMBNAIL_BYTES = 512 * 1024
MAX_THUMBNAIL_SIDE = 1024
THUMBNAIL_SIZE = (480, 300)         # the picture saved with a project (at most)
MAX_NAME = d.MAX_NAME
MAX_DESCRIPTION = 300
MAX_RECENT = 12
RECENT_FILE = "recent_projects.json"
MAX_RECENT_BYTES = 64 * 1024
MAX_PATH = 1024
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$")
_VERSION_TEXT = re.compile(r"^[0-9A-Za-z.+-]{1,40}$")


class ProjectError(ValueError):
    """The project can't be used; the message is fit to show the operator."""


@dataclass
class Project:
    name: str = "Untitled"
    kind: str = "part"
    design: d.Design = field(default_factory=d.Design)
    view: str = "3d"                # the view shown when saved: "2d" or "3d"
    description: str = ""
    thumbnail: bytes = b""          # PNG, or empty
    created: str = ""               # ISO 8601, set on the first save
    modified: str = ""
    app_version: str = ""           # the app that saved it

    def copy(self):
        return from_dict(to_dict(self))


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_part(name="Untitled"):
    """An empty part: 3D starts from the origin planes, as in the designer."""
    name = _text(name, "Project name") or "Untitled"
    return Project(name=name, design=d.Design(name=name, base3d="empty"))


def modeling(project):
    """How the part is modelled: "nodes" (a node graph owns it), "classic"
    (3D features drawn with the tools), or "2d" (the plate and its 2D
    features only)."""
    model3d = project.design.model3d or []
    if any(isinstance(f, dict) and f.get("type") == "nodes" for f in model3d):
        return "nodes"
    return "classic" if model3d else "2d"


# -- checks ----------------------------------------------------------------------


def _text(value, what, limit=MAX_NAME):
    if not isinstance(value, str):
        raise ProjectError(f"{what} must be text.")
    value = value.strip()
    if len(value) > limit or any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise ProjectError(f"{what} is too long or has control characters.")
    if limit <= MAX_NAME and any(c in value for c in "\n\t"):
        raise ProjectError(f"{what} must be one line.")
    return value


def _time(value, what):
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or not _TIME.match(value):
        raise ProjectError(f"{what} is not a date and time.")
    return value


def check_png(data):
    """`data` (bytes) if it is a PNG within the limits; ProjectError
    otherwise. Only the header is read here (no decoding): the picture is
    drawn by Qt, which decodes it with its own checks."""
    if not data:
        return b""
    if len(data) > MAX_THUMBNAIL_BYTES:
        raise ProjectError("The preview picture is too large.")
    if len(data) < 33 or not data.startswith(_PNG_SIGNATURE) or data[12:16] != b"IHDR":
        raise ProjectError("The preview picture is not a PNG.")
    width, height = struct.unpack(">II", data[16:24])
    if not (0 < width <= MAX_THUMBNAIL_SIDE and 0 < height <= MAX_THUMBNAIL_SIDE):
        raise ProjectError("The preview picture's size is not valid.")
    return bytes(data)


def _thumbnail(value):
    if value in (None, ""):
        return b""
    if not isinstance(value, str) or len(value) > MAX_THUMBNAIL_BYTES * 4 // 3 + 8:
        raise ProjectError("The preview picture is not valid.")
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise ProjectError("The preview picture is not valid.") from None
    return check_png(data)


def from_dict(data):
    """A Project from its JSON data, fully checked."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ProjectError("This is not a Lyemna project.")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ProjectError("The project's version is missing.")
    if version > FILE_VERSION:
        raise ProjectError(f"This project was saved by a newer version (format {version}): update the "
                           "controller to open it.")
    if version != FILE_VERSION:
        raise ProjectError(f"Project format {version} is not supported.")
    kind = data.get("kind", "part")
    if kind in PLANNED_KINDS:
        raise ProjectError(f"This project is an {kind}, which this version can't open yet.")
    if kind not in KINDS:
        raise ProjectError(f"Unknown project kind {kind!r}.")
    view = data.get("view", "3d")
    if view not in VIEWS:
        raise ProjectError("The saved view must be 2d or 3d.")
    try:
        design = d.from_dict(data.get("design"))
    except d.DesignError as exc:
        raise ProjectError(f"The part: {exc}") from None
    app_version = data.get("app_version", "")
    if app_version and (not isinstance(app_version, str) or not _VERSION_TEXT.match(app_version)):
        raise ProjectError("The app version is not valid.")
    return Project(
        name=_text(data.get("name", "Untitled"), "Project name") or "Untitled",
        kind=kind,
        design=design,
        view=view,
        description=_text(data.get("description", ""), "Description", MAX_DESCRIPTION),
        thumbnail=_thumbnail(data.get("thumbnail")),
        created=_time(data.get("created"), "Created"),
        modified=_time(data.get("modified"), "Modified"),
        app_version=app_version or "",
    )


def to_dict(project):
    out = {
        "format": FORMAT, "version": FILE_VERSION, "kind": project.kind, "name": project.name,
        "description": project.description, "created": project.created, "modified": project.modified,
        "app_version": project.app_version, "view": project.view,
        "modeling": modeling(project),          # for people and tools reading the file; not read back
        "design": d.to_dict(project.design),
    }
    if project.thumbnail:
        out["thumbnail"] = base64.b64encode(project.thumbnail).decode("ascii")
    return out


# -- files -----------------------------------------------------------------------


def _read_json(path, limit, what):
    path = Path(path)
    try:
        if path.stat().st_size > limit:
            raise ProjectError(f"{path.name} is larger than {limit // (1024 * 1024) or 1} MB.")
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProjectError(f"Can't open {path.name}: {exc.strerror or exc}.") from None
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ProjectError(f"{path.name} is not a readable {what}.") from None


def load(path):
    """The project in `path`: a .lyp, or an older design file (.lyd) as a
    new part project of it."""
    path = Path(path)
    if path.suffix.lower() == d.EXTENSION:
        return from_design_file(path)
    return from_dict(_read_json(path, MAX_FILE_BYTES, "project file"))


def from_design_file(path):
    """A design file (.lyd, the part designer's) as a project; ProjectError
    when it can't be read."""
    try:
        design = d.load(path)
    except d.DesignError as exc:
        raise ProjectError(str(exc)) from None
    return Project(name=design.name or Path(path).stem, design=design, view="3d" if design.model3d else "2d")


def _write_atomic(path, text):
    path = Path(path)
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def save(project, path, stamp=True):
    """Write the project atomically, stamped with the time (`stamp`) and
    this app's version; returns the path. Never writes a project that
    wouldn't load."""
    path = Path(path)
    if stamp:
        moment = now()
        project.created = project.created or moment
        project.modified = moment
    project.app_version = APP_VERSION
    data = to_dict(project)
    from_dict(data)
    _write_atomic(path, json.dumps(data, indent=1))
    return path


def default_root():
    """Projects live with the designs: design_files next to the ini."""
    return d.default_design_root()


def file_name(name):
    """A safe file name for a project called `name`."""
    stem = re.sub(r"[^\w\- ]+", "_", name).strip(" ._") or "project"
    return stem[:80] + EXTENSION


# -- recent projects ---------------------------------------------------------------


def _recent_path():
    return app_log.state_dir() / RECENT_FILE


def load_recent():
    """The recently opened or saved projects (Paths), newest first: only
    files that still exist. A damaged list reads as empty."""
    try:
        data = _read_json(_recent_path(), MAX_RECENT_BYTES, "list")
    except ProjectError:
        return []
    if not isinstance(data, dict) or not isinstance(data.get("recent"), list):
        return []
    out = []
    for item in data["recent"][:MAX_RECENT]:
        if not isinstance(item, str) or not 0 < len(item) <= MAX_PATH or any(ord(c) < 32 for c in item):
            continue
        path = Path(item)
        if path.is_absolute() and path.suffix.lower() in (EXTENSION, d.EXTENSION) and path.is_file() \
                and path not in out:
            out.append(path)
    return out


def _save_recent(paths):
    text = json.dumps({"recent": [str(p) for p in paths[:MAX_RECENT]]}, indent=1)
    try:
        _write_atomic(_recent_path(), text)
    except OSError:
        pass        # the list is a convenience: never stop a save or an open for it


def add_recent(path):
    path = Path(path).resolve()
    _save_recent([path] + [p for p in load_recent() if p != path])


def forget_recent(path):
    path = Path(path).resolve()
    _save_recent([p for p in load_recent() if p != path])


# -- samples ---------------------------------------------------------------------


def samples_root():
    """The sample projects shipped with the controller."""
    return Path(__file__).resolve().parent.parent / "examples" / "projects"


def list_samples(root=None):
    """[(path, Project)] of the readable samples, by file name."""
    root = Path(root) if root is not None else samples_root()
    out = []
    try:
        files = sorted(root.glob(f"*{EXTENSION}"))
    except OSError:
        return out
    for path in files:
        try:
            out.append((path, load(path)))
        except ProjectError:
            continue
    return out
