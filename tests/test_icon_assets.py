"""The icon files: every ICO holds exactly its sizes, each a PNG of that size,
the PNGs are as big as they should be, and scripts/make_icon.py draws them
headless (with PySide6) from the masters for each size."""
import ast
import importlib.util
import os
import struct
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "make_icon.py")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
APP_SIZES = [16, 24, 32, 48, 64, 128, 256]
ICOS = {
    os.path.join("adbcentral", "assets", "icon.ico"): APP_SIZES,
    os.path.join("adbcentral", "assets", "icon-light.ico"): APP_SIZES,
    os.path.join("docs", "favicon.ico"): [16, 32, 48, 64],
}
PNGS = {
    os.path.join("adbcentral", "assets", "icon.png"): 1024,
    os.path.join("adbcentral", "assets", "icon-light.png"): 1024,
    os.path.join("docs", "icon.png"): 256,
}


def _png_header(data):
    """(width, height, bit depth, colour type) from a PNG's IHDR."""
    assert data[:8] == PNG_SIGNATURE, "not a PNG"
    length, kind = struct.unpack(">I4s", data[8:16])
    assert kind == b"IHDR" and length == 13
    width, height, depth, colour = struct.unpack(">IIBB", data[16:26])
    return width, height, depth, colour


def _ico_entries(path):
    """The directory of an ICO file, each entry with the image it points at."""
    with open(path, "rb") as fh:
        data = fh.read()
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, kind) == (0, 1), "not an icon file"
    assert len(data) >= 6 + 16 * count
    entries = []
    for i in range(count):
        w, h, colours, res, planes, bits, size, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + 16 * i)
        assert 6 + 16 * count <= offset and offset + size <= len(data), "an entry outside the file"
        entries.append({"width": w or 256, "height": h or 256, "colours": colours,
                        "reserved": res, "planes": planes, "bits": bits,
                        "offset": offset, "data": data[offset:offset + size]})
    return entries


def _script():
    spec = importlib.util.spec_from_file_location("adbcentral_make_icon_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", sorted(ICOS))
def test_an_ico_holds_exactly_its_sizes_each_a_png(name):
    entries = _ico_entries(os.path.join(ROOT, name))
    assert sorted(e["width"] for e in entries) == ICOS[name]
    spans = sorted((e["offset"], e["offset"] + len(e["data"])) for e in entries)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "images overlap"
    for e in entries:
        assert e["width"] == e["height"]
        assert (e["colours"], e["reserved"], e["planes"], e["bits"]) == (0, 0, 1, 32)
        # Vista style: the image is a PNG of the size its entry names, with alpha
        assert _png_header(e["data"]) == (e["width"], e["height"], 8, 6), (name, e["width"])


@pytest.mark.parametrize("name", sorted(PNGS))
def test_a_png_has_its_size(name):
    with open(os.path.join(ROOT, name), "rb") as fh:
        head = fh.read(32)
    size = PNGS[name]
    assert _png_header(head) == (size, size, 8, 6)


def test_each_size_is_drawn_from_its_own_master():
    mk = _script()
    assert [mk.master_for(s) for s in APP_SIZES] == [
        "tiny", "tiny", "small", "small", "large", "large", "large"]
    tiny, small, large = mk.svg("dark", 16), mk.svg("dark", 32), mk.svg("dark", 64)
    assert "<rect x=" not in tiny  # no phone at 16 px: a solid green centre
    assert small.count("<rect x=") == 1 and large.count("<rect x=") == 3
    for doc in (tiny, small, large):
        assert mk.GREEN in doc and mk.AMBER in doc
    # the light tile's hairline is a whole pixel at 16 px (32 of the 512 units)
    light = mk.svg("light", 16)
    assert 'stroke="#C4CCD4" stroke-width="32.0000"' in light
    assert "#C4CCD4" not in mk.svg("dark", 16)


def test_the_script_needs_only_pyside6():
    with open(SCRIPT, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {"__future__", "argparse", "math", "os", "struct", "sys", "PySide6"}


def test_the_script_runs_headless_and_draws_the_files_in_the_repo(tmp_path):
    pytest.importorskip("PySide6.QtSvg")
    from PySide6.QtGui import QImage

    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    done = subprocess.run([sys.executable, SCRIPT, "--out", str(tmp_path)], env=env,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr

    def images(root, name):
        path = os.path.join(root, name)
        if name.endswith(".ico"):
            return [(e["width"], e["data"]) for e in _ico_entries(path)]
        with open(path, "rb") as fh:
            return [(PNGS[name], fh.read())]

    def pixels(data):
        img = QImage.fromData(data, "PNG").convertToFormat(QImage.Format.Format_ARGB32)
        return img.width(), bytes(img.constBits())

    for name in sorted(ICOS) + sorted(PNGS):
        drawn, kept = images(str(tmp_path), name), images(ROOT, name)
        assert [s for s, _ in drawn] == [s for s, _ in kept], name
        for (size, new), (_size, old) in zip(drawn, kept):
            (w_new, a), (w_old, b) = pixels(new), pixels(old)
            assert w_new == w_old == size, (name, size)
            if a != b:  # another Qt may antialias an edge a shade differently
                mean = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
                assert mean < 0.5, f"{name} at {size} px is not what the script draws ({mean:.2f})"
