"""No control characters in the repository's texts: a path's "\\a" once became
the bell character, and the README named a folder that does not exist."""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXTS = [name for name in sorted(os.listdir(ROOT)) if name.endswith(".md")]
TEXTS += [os.path.join("docs", name) for name in sorted(os.listdir(os.path.join(ROOT, "docs")))
          if name.endswith((".html", ".md"))]
TEXTS.append(os.path.join("adbcentral", "README.md"))


@pytest.mark.parametrize("name", TEXTS)
def test_it_has_no_control_characters(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    assert [line for line in lines if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", line)] == []
