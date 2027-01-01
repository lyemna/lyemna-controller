# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2025-2026 Lyemna (https://lyemna.com), author Mohamed Bakhouche
"""The documentation website (GitHub Pages, built from docs/)."""

import re
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
LINK = re.compile(r"\]\(([^)\s]+)\)")


class DocsSiteTest(unittest.TestCase):
    def test_home_page_links_the_guides(self):
        links = LINK.findall((DOCS / "index.md").read_text(encoding="utf-8"))
        for guide in ("INSTALL.md", "user/README.md", "plugins.md"):
            self.assertIn(guide, links)

    def test_links_exist_inside_docs(self):
        """A link out of docs/ works on GitHub but not on the website."""
        for page in DOCS.rglob("*.md"):
            for link in LINK.findall(page.read_text(encoding="utf-8")):
                if re.match(r"[a-z]+:|#", link):
                    continue
                target = (page.parent / link.split("#")[0]).resolve()
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(target.exists())
                    self.assertIn(DOCS, target.parents)


    def test_every_page_is_in_the_menu(self):
        home = (DOCS / "index.md").read_text(encoding="utf-8")
        menu = "\n".join(re.findall(r"```\{toctree\}\n(.+?)```", home, re.S))
        pages = set(re.findall(r"(?m)^(?:.*<)?([\w/-]+)>?$", menu))
        wanted = {p.relative_to(DOCS).with_suffix("").as_posix()
                  for p in [*DOCS.glob("*.md"), *(DOCS / "user").glob("*.md")]}
        self.assertEqual(wanted - pages, {"index", "web-simulator"})

    def test_manual_install_matches_the_script(self):
        script = (DOCS.parent / "install.sh").read_text(encoding="utf-8")
        guide = (DOCS / "INSTALL.md").read_text(encoding="utf-8")
        manual = guide.split("### Install by hand", 1)[1].split("\n## ", 1)[0]
        packages = re.search(r'PACKAGES="([^"]+)"', script).group(1).split()
        command = re.search(r"--no-install-recommends(.+?)```", manual, re.S).group(1)
        self.assertEqual(command.replace("\\", " ").split(), packages)
        self.assertIn(re.search(r'IMPORTS="([^"]+)"', script).group(1), manual)
        entry = re.search(r"<<DESKTOP\n(.+?)\nDESKTOP", script, re.S).group(1)
        entry = entry.replace("$here", "$HOME/linuxcnc/configs/lyemna-controller")
        self.assertIn(entry, re.sub(r"(?m)^   ", "", manual))


if __name__ == "__main__":
    unittest.main()
