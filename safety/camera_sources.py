"""Camera sources: video files and RTSP addresses.

Checks a source typed on the Cameras page, and hides the password in an
address before the page shows it.
"""

import re
from pathlib import Path

from safety.camera_list import RTSP_PREFIXES

FILE_TYPES = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm")
HIDDEN = "****"
# "scheme://user:" and then everything up to the last @ is the password.
# Up to the last @, so a password with @ or / in it is still hidden completely.
PASSWORD = re.compile(r"^([a-z][a-z0-9+.-]*://[^:/@]*):.*@", re.IGNORECASE | re.DOTALL)


def hide_password(source: str) -> str:
    """rtsp://admin:secret@10.0.0.5/live becomes rtsp://admin:****@10.0.0.5/live."""
    return PASSWORD.sub(rf"\1:{HIDDEN}@", source)


def source_type(source: str) -> str:
    return "rtsp" if source.startswith(RTSP_PREFIXES) else "file"


def camera_for_page(camera: dict) -> dict:
    """A camera as the page shows it: with its type, and the password hidden."""
    return {
        "name": camera["name"],
        "area": camera["area"],
        "type": source_type(camera["source"]),
        "source": hide_password(camera["source"]),
        "checks": camera["checks"],
    }


def clean_source(kind: str, source: str) -> str:
    """The source as it will be saved, or ValueError if it cannot be right.

    `kind` is "rtsp" or "file". A message never shows an RTSP address,
    because it can hold a password.
    """
    source = source.strip()
    if kind == "rtsp":
        if not source.startswith(RTSP_PREFIXES) or any(char.isspace() for char in source):
            raise ValueError(
                "An RTSP address starts with rtsp:// and has no spaces, "
                "e.g. rtsp://user:password@192.168.1.64:554/stream1"
            )
        return source

    if "://" in source:
        raise ValueError("That looks like a camera address. Pick RTSP camera as the type.")
    # Finder's "Copy as Pathname" can add quotes. ~ means the home folder.
    path = Path(source.strip("'\"")).expanduser().resolve()
    if path.suffix.lower() not in FILE_TYPES:
        raise ValueError("That is not a video file. Use MP4, MOV, AVI, MKV, M4V or WEBM.")
    if not path.is_file():
        raise ValueError(f"No video file at {path}. Check the path.")
    return str(path)
