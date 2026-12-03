"""Start the installer from a repository checkout."""
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    source = Path(__file__).resolve().parent / "agent"
    sys.path.insert(0, str(source))
    runpy.run_path(str(source / "setup_agent.py"), run_name="__main__")
