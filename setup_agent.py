"""Start the installer from a repository checkout."""
from pathlib import Path
import runpy
import sys
import subprocess

if __name__ == "__main__":
    source = Path(__file__).resolve().parent / "agent"
    sys.path.insert(0, str(source))
    try:
        runpy.run_path(str(source / "setup_agent.py"), run_name="__main__")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Установка остановлена. {error}", file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        sys.exit("Установка прервана.")
