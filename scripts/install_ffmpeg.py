"""Install the pinned FFmpeg archive into machine-local state."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.infrastructure.media.ffmpeg_install import SHA256 as SHA256
from backend.infrastructure.media.ffmpeg_install import URL as URL
from backend.infrastructure.media.ffmpeg_install import install_archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument("--local-state-root", type=Path, required=True)
    parser.add_argument("--replace", action="store_true")
    arguments = parser.parse_args()
    target = install_archive(arguments.zip, arguments.local_state_root, replace=arguments.replace)
    print(f"installed FFmpeg into {target}")


if __name__ == "__main__":
    main()
