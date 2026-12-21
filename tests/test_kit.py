# SPDX-License-Identifier: GPL-2.0-only
"""The shared kit (sbae9kit) is exactly the copy SbAe9-Kit shipped, and
AudioMon stays listen-only: it never imports the kit's mixer (ALSA writes).

Change the kit in ~/Projects/SbAe9-Kit and copy it here with its
tools/sync_kit.py, never by editing sbae9kit/ in this repo.
"""

import ast
import glob
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

support.setup()

import sbae9kit  # noqa: E402
from sbae9kit import vendor  # noqa: E402


def _imports(path, package):
    """The sbae9kit modules a source file imports (absolute or relative)."""
    with open(path) as f:
        tree = ast.parse(f.read())
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names if a.name.startswith("sbae9kit")}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[: len(package.split(".")) - node.level + 1]
                base = ".".join(parts + ([base] if base else []))
            if base.startswith("sbae9kit"):
                out.add(base)
                out |= {f"{base}.{a.name}" for a in node.names}
    return out


def _source(module):
    """The kit module's file, or None if the name isn't a module (a function)."""
    rel = os.path.join(support.ROOT, *module.split("."))
    for path in (rel + ".py", os.path.join(rel, "__init__.py")):
        if os.path.exists(path):
            return path
    return None


def kit_modules_reached():
    """Every sbae9kit module the app's own modules import, directly or not."""
    todo = set()
    for path in glob.glob(os.path.join(support.ROOT, "audiomon", "**", "*.py"), recursive=True):
        rel = os.path.relpath(os.path.dirname(path), support.ROOT)
        todo |= _imports(path, rel.replace(os.sep, "."))
    seen = set()
    while todo:
        m = todo.pop()
        path = _source(m)
        if m in seen or path is None:
            continue
        seen.add(m)
        package = m if path.endswith("__init__.py") else m.rpartition(".")[0]
        todo |= _imports(path, package)
        if "." in m:
            todo.add(m.rpartition(".")[0])          # a submodule runs its package's __init__
    return seen


class KitTest(unittest.TestCase):
    def test_vendored_kit_is_unchanged(self):
        self.assertEqual(vendor.verify(), [])

    def test_manifest_matches_the_kit_version(self):
        self.assertEqual(vendor.read_manifest()["kit"], sbae9kit.KIT_VERSION)


class ListenOnly(unittest.TestCase):
    def test_the_app_never_imports_the_mixer(self):
        """Every kit module the app reaches, following imports through the
        kit's source (tests may load the kit's mixer fakes in this process,
        so sys.modules can't tell)."""
        reached = kit_modules_reached()
        self.assertIn("sbae9kit.ae9", reached)                  # the walk works
        bad = sorted(m for m in reached if "mixer" in m or m.startswith("sbae9kit.testing"))
        self.assertEqual(bad, [], "AudioMon is listen-only: it must not load the ALSA mixer")
        self.assertNotIn("sbae9kit.updates", reached, "AudioMon makes no network requests")

    def test_no_module_mentions_it(self):
        for path in glob.glob(os.path.join(support.ROOT, "audiomon", "**", "*.py"), recursive=True):
            with open(path) as f:
                src = f.read()
            self.assertIsNone(re.search(r"import\s+.*\bmixer\b|from\s+\S*mixer\b", src), path)
            # a dynamic import the walker can't follow
            self.assertIsNone(re.search(r"(import_module|__import__)\s*\(\s*[\"']sbae9kit", src), path)


if __name__ == "__main__":
    unittest.main()
