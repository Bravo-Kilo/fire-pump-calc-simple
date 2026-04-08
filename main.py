"""Entry point: Flet Fire Hydraulics Calculator (desktop / Android build)."""

from fire_hydraulics import __version__
from fire_hydraulics.ui import run

if __name__ == "__main__":
    print(f"Fire Hydraulics Calculator v{__version__} — starting…")
    run()
