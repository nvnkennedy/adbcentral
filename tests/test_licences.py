"""What the app ships is named, with its licence, and the licence texts travel with it.

ADB Central is under the GPL v3, and the Windows app contains PySide6, Shiboken6 and Qt 6
(LGPL v3). The exe, the wheel and the source package all carry those texts.
"""
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LICENSES = os.path.join(ROOT, "adbcentral", "licenses")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


@pytest.mark.parametrize("name, heading", [
    ("GPL-3.0.txt", "GNU GENERAL PUBLIC LICENSE"),
    ("LGPL-3.0.txt", "GNU LESSER GENERAL PUBLIC LICENSE"),
])
def test_the_licence_texts_are_there_in_full(name, heading):
    with open(os.path.join(LICENSES, name), encoding="utf-8") as fh:
        text = fh.read()
    assert heading in text[:200] and "Version 3, 29 June 2007" in text[:300]
    assert len(text) > 7000


def test_the_notices_name_the_copyleft_parts():
    notices = _read("adbcentral", "licenses", "THIRD-PARTY-NOTICES.md")
    assert re.search(r"PySide6.*\| LGPL v3", notices)
    assert re.search(r"Shiboken6.*\| LGPL v3", notices)
    assert re.search(r"Qt 6.*\| LGPL v3", notices)
    assert "distributed under the GPL v3" in notices


@pytest.mark.parametrize("package", [
    "pywinrm", "requests", "requests_ntlm", "pyspnego", "xmltodict", "keyring", "cryptography",
])
def test_the_notices_list_what_the_app_is_built_with(package):
    assert package in _read("adbcentral", "licenses", "THIRD-PARTY-NOTICES.md")


def test_the_notices_do_not_claim_adb_or_scrcpy_are_shipped():
    notices = _read("adbcentral", "licenses", "THIRD-PARTY-NOTICES.md")
    assert "does not include adb or scrcpy" in notices


@pytest.mark.parametrize("parts, needle", [
    (("adbcentral-gui.spec",), "adbcentral/licenses"),
    (("pyproject.toml",), '"licenses/*"'),
    (("MANIFEST.in",), "adbcentral/licenses"),
])
def test_every_package_carries_the_licences(parts, needle):
    assert needle in _read(*parts)


def test_the_readme_says_what_the_app_is_licensed_under():
    readme = _read("README.md")
    section = readme[readme.index("## License"):]
    assert "GNU General Public License version 3" in section and "Copyright" in section
    assert "no warranty" in section
    assert not re.search(r"\bMIT\b", readme)  # the GPL v3 alone, nowhere another licence
    assert "includes the official" not in section  # nothing of adb or scrcpy is shipped


def test_the_project_licence_is_the_gpl_word_for_word():
    """GitHub names the licence from this file, so it has to be the exact text."""
    assert _read("LICENSE") == _read("adbcentral", "licenses", "GPL-3.0.txt")


def test_the_package_declares_the_gpl_alone():
    project = _read("pyproject.toml")
    assert 'license = { text = "GPL-3.0-only" }' in project
    assert "GNU General Public License v3 (GPLv3)" in project
    assert "MIT License" not in project


def test_the_readme_and_the_app_file_name_the_developer():
    assert "## Developer" in _read("README.md")
    assert "Created by Naveen Daniel Kennedy" in _read("README.md")
    assert "StringStruct('CompanyName', 'Naveen Daniel Kennedy')" in _read("adbcentral-gui.spec")


def test_the_about_window_gives_the_notices_the_gpl_asks_for():
    """Copyright, no warranty, the licence, and how to read it (GPL v3, section 0)."""
    source = _read("adbcentral", "gui", "main_window.py")
    about = source[source.index("def _about"):source.index("def _build_ribbon")]
    for needed in ("Copyright", "Test Automation Lead &amp; Architect", "pypi.org/user/nvnkennedy",
                   "linkedin.com/in/nvnkennedy", "no warranty", "General Public License version 3", "/LICENSE'"):
        assert needed in about
    assert "MIT" not in about


@pytest.mark.parametrize("parts", [
    ("docs", "index.html"), ("docs", "guide.html"), ("docs", "cli.html"),
    ("adbcentral", "README.md"), ("adbcentral-gui.spec",),
])
def test_nothing_still_calls_the_project_mit(parts):
    assert not re.search(r"\bMIT\b", _read(*parts))


@pytest.mark.parametrize("name", ["q-a.yml", "ideas.yml", "show-and-tell.yml"])
def test_discussion_forms_are_named_after_their_categories(name):
    """GitHub finds a form by the category's slug: any other name is ignored."""
    text = _read(".github", "DISCUSSION_TEMPLATE", name)
    assert text.startswith("body:\n") or text.startswith("body:\r\n")
    assert "required: true" in text


def test_the_issue_chooser_points_to_discussions():
    text = _read(".github", "ISSUE_TEMPLATE", "config.yml")
    assert "discussions/categories/q-a" in text and "discussions/categories/ideas" in text
