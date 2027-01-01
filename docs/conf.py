# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The documentation website: Sphinx builds it from the Markdown pages here.

Published by .github/workflows/docs.yml. To see it on your computer:
    sudo apt install python3-sphinx python3-myst-parser python3-sphinx-rtd-theme
    python3 -m sphinx -W --keep-going docs /tmp/lyemna-docs
"""

import re
from pathlib import Path

# Read as text: importing the app would need its packages.
_version = (Path(__file__).resolve().parent.parent / "cnc_ui" / "version.py").read_text(encoding="utf-8")

project = "Lyemna CNC Control"
author = "Lyemna"
copyright = "2025-2026 Lyemna"  # noqa: A001  # the name Sphinx reads
release = version = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', _version).group(1)

extensions = ["myst_parser"]
myst_heading_anchors = 4      # links to headings, named as on GitHub
# Not on the website: a spec for another project, and the maintainer's notes.
exclude_patterns = ["_build", "web-simulator.md", "dev/publishing.md"]
# G-code and HAL examples have no highlighter of their own.
highlight_language = "none"

html_theme = "sphinx_rtd_theme"
html_title = "Lyemna CNC Control"
html_logo = "../cnc_ui/icons/logo_01.png"
html_favicon = "../cnc_ui/icons/logo_01.png"
html_static_path = ["_static"]
html_css_files = ["site.css"]
html_theme_options = {"collapse_navigation": False, "navigation_depth": 3, "version_selector": False}
html_context = {
    "display_github": True, "github_user": "lyemna", "github_repo": "lyemna-controller",
    "github_version": "main", "conf_py_path": "/docs/",
}
