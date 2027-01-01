# SPDX-License-Identifier: GPL-2.0-or-later WITH LicenseRef-Lyemna-Plugin-Exception
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""Switch the interface theme while the controller runs.

Widgets read theme.py's constants when their module is imported (and build
module-level stylesheets from them). To change theme without restarting,
theme.py and every module that depends on it are re-executed in place with
importlib.reload, dependencies first; the main window then rebuilds its UI
(see CncMainWindow.apply_ui_theme). Modules that don't depend on theme.py
(the LinuxCNC bridge, settings stores, ATC/probe/TLS logic, plugins) are
never reloaded, so the machine connection and their state are kept.

This module itself doesn't import theme.py, so it is never reloaded.
"""

import ast
import importlib
import json
import logging
import os
import sys
from pathlib import Path

from . import app_log

_PACKAGE = "cnc_ui"
_ROOT = Path(__file__).resolve().parent
_THEME = f"{_PACKAGE}.theme"
_ENV_OVERRIDE = "LYEMNA_UI_THEME"  # theme.py's one-run override
_CACHE_FILE = "theme-imports.json"   # in app_log.state_dir()
_log = logging.getLogger(__name__)


def _module_name(path):
    parts = list(path.relative_to(_ROOT.parent).with_suffix("").parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts = parts[:-1]
    return ".".join(parts), is_package


def _module_level(tree):
    """Every node outside function bodies: an import inside a function runs
    at call time, so it already sees the reloaded module."""
    pending = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


# The last graph and the files' (path, mtime, size) it was read from, in
# memory and in the state folder: parsing ~140 files took 1.4 s of a theme
# change on the Pi.
_graph_cache = (None, None)


def dependency_graph(cache_dir=None):
    """{module: set of cnc_ui modules it imports at module level}, from the
    source files (relative and absolute `from` imports, `import cnc_ui...`).
    Read again only when a file was added, removed or changed."""
    global _graph_cache
    files = {}
    stamps = []
    for path in sorted(_ROOT.rglob("*.py")):
        name, is_package = _module_name(path)
        files[name] = (path, is_package)
        stat = path.stat()
        stamps.append([path.relative_to(_ROOT).as_posix(), stat.st_mtime_ns, stat.st_size])
    cached_stamps, graph = _graph_cache
    if cached_stamps != stamps:
        cache_path = _cache_path(cache_dir)
        graph = _load_cache(cache_path, stamps, files)
        if graph is None:
            graph = _read_graph(files)
            _save_cache(cache_path, stamps, graph)
        _graph_cache = (stamps, graph)
    return {name: set(deps) for name, deps in graph.items()}


def _cache_path(cache_dir):
    try:
        return Path(cache_dir or app_log.state_dir()) / _CACHE_FILE
    except OSError:
        return None


def _load_cache(path, stamps, files):
    """The saved graph when it was read from these very files, else None.
    Checked as any file read back: names and imports are known modules."""
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("stamps") != stamps:
        return None
    raw = data.get("graph")
    if not isinstance(raw, dict) or set(raw) != set(files):
        return None
    graph = {}
    for name, deps in raw.items():
        if not isinstance(deps, list) or not all(isinstance(d, str) and d in files for d in deps):
            return None
        graph[name] = set(deps)
    return graph


def _save_cache(path, stamps, graph):
    if path is None:
        return
    data = {"stamps": stamps, "graph": {name: sorted(deps) for name, deps in graph.items()}}
    try:
        app_log.write_private(path, json.dumps(data))
    except OSError as exc:        # only slower next time
        _log.info("Theme import cache not saved: %s", exc)


def _read_graph(files):
    graph = {}
    for name, (path, is_package) in files.items():
        package = name if is_package else name.rpartition(".")[0]
        deps = set()
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in _module_level(tree):
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                    target = ".".join(base + ([node.module] if node.module else []))
                else:
                    target = node.module or ""
                for alias in node.names:
                    # `from . import atc` imports the submodule, not the
                    # package (whose __init__ pulls in the whole UI).
                    submodule = f"{target}.{alias.name}"
                    deps.add(submodule if submodule in files else target)
            elif isinstance(node, ast.Import):
                deps.update(alias.name for alias in node.names)
        graph[name] = {d for d in deps if d in files and d != name}
    return graph


def theme_dependents(graph):
    """Modules that import theme.py directly or through another module,
    theme.py included, in an order where each comes after its imports.
    The package root is left out: it only re-exports the main window."""
    dependents = {_THEME}
    grew = True
    while grew:
        grew = False
        for name, deps in graph.items():
            if name not in dependents and name != _PACKAGE and deps & dependents:
                dependents.add(name)
                grew = True
    order, done = [], set()

    def visit(name, path=()):
        if name in done or name in path:
            return
        for dep in sorted(graph[name] & dependents):
            visit(dep, path + (name,))
        done.add(name)
        order.append(name)

    for name in sorted(dependents):
        visit(name)
    return order


def reload_theme_modules():
    """Re-import theme.py (reading the saved theme) and everything that
    depends on it. Returns the reloaded module names."""
    # A newly saved choice wins over the screenshot override.
    os.environ.pop(_ENV_OVERRIDE, None)
    reloaded = []
    for name in theme_dependents(dependency_graph()):
        module = sys.modules.get(name)
        if module is not None:
            importlib.reload(module)
            reloaded.append(name)
    return reloaded
