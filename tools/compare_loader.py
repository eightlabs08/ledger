"""Import the repo-root compare.py from a module under tools/."""
from importlib import util
from pathlib import Path

_spec = util.spec_from_file_location("compare", Path(__file__).resolve().parent.parent / "compare.py")
compare = util.module_from_spec(_spec)
_spec.loader.exec_module(compare)
