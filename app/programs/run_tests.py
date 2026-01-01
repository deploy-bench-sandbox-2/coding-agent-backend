import importlib
import json
import os
import sys
import tempfile


def main(data):
    root = tempfile.mkdtemp()
    for path, content in data["files"].items():
        target = os.path.join(root, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w") as handle:
            handle.write(content)
    sys.path.insert(0, root)
    results = []
    for test in data["tests"]:
        path, _, name = test.partition("::")
        try:
            module = importlib.import_module(path.removesuffix(".py").replace("/", "."))
            getattr(module, name)()
            results.append({"test": test, "outcome": "passed"})
        except Exception as error:
            results.append({"test": test, "outcome": "failed", "error": f"{type(error).__name__}: {error}"})
    print("RESULTS " + json.dumps(results))
