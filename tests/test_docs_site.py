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


if __name__ == "__main__":
    unittest.main()
