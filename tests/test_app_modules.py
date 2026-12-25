"""The app is split into modules that CI cannot import (no torch, pygame or window),
so these read the source instead. Standard library only."""
import ast
import builtins
import collections
import os
import symtable
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_MODULES = ["appconfig", "theme", "languages", "prefs", "speech_models", "mic_input",
                "virtual_mic", "api_backend"]
UI_MODULES = sorted("ui." + f[:-3] for f in os.listdir(os.path.join(ROOT, "ui"))
                    if f.endswith(".py") and f != "__init__.py")
MODULES = ROOT_MODULES + UI_MODULES
ENTRY = "main"
SPECS = ["audiovane.spec", "audiovane_linux.spec", "audiovane_macos.spec"]


def source(module):
    with open(os.path.join(ROOT, *module.split(".")) + ".py", encoding="utf-8") as f:
        return f.read()


class AppModules(unittest.TestCase):
    def test_every_spec_bundles_every_module(self):
        for spec in SPECS:
            with open(os.path.join(ROOT, spec), encoding="utf-8") as f:
                text = f.read()
            missing = [m for m in ["ui"] + MODULES if f"'{m}'" not in text]
            self.assertEqual(missing, [], f"{spec} is missing hidden imports")

    def test_no_module_imports_the_entry_point(self):
        # it runs as __main__: importing it by name would start the app a second time
        for module in MODULES:
            for node in ast.walk(ast.parse(source(module))):
                names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                         else [node.module] if isinstance(node, ast.ImportFrom) else [])
                self.assertNotIn(ENTRY, names, module)

    def test_no_two_panels_define_the_same_name(self):
        # AIApp is assembled from mixins: a repeated method would silently hide the other
        owners = collections.defaultdict(list)
        for module in MODULES + [ENTRY]:
            for cls in ast.parse(source(module)).body:
                if isinstance(cls, ast.ClassDef) and (cls.name.endswith("Mixin") or cls.name == "AIApp"):
                    for node in cls.body:
                        if isinstance(node, ast.FunctionDef):
                            owners[node.name].append(cls.name)
                        elif isinstance(node, ast.Assign):
                            for t in node.targets:
                                owners[ast.unparse(t)].append(cls.name)
        self.assertEqual({k: v for k, v in owners.items() if len(v) > 1}, {})

    def test_no_missing_imports(self):
        # a forgotten import would only show when somebody presses that button
        for module in MODULES + [ENTRY]:
            table = symtable.symtable(source(module), module, "exec")
            defined = {s.get_name() for s in table.get_symbols()
                       if s.is_assigned() or s.is_imported() or s.is_namespace()}
            tables, used = [table], set()
            while tables:
                t = tables.pop()
                tables.extend(t.get_children())
                for s in t.get_symbols():
                    if s.is_declared_global() and s.is_assigned():
                        defined.add(s.get_name())
                    if s.is_referenced() and (s.is_global() or t.get_type() == "module"):
                        used.add(s.get_name())
            unknown = sorted(n for n in used - defined
                             if not hasattr(builtins, n) and n not in ("__file__", "__name__"))
            self.assertEqual(unknown, [], module)


if __name__ == "__main__":
    unittest.main()
