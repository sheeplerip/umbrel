#!/usr/local/bin/python
"""Prepare the persistent data mount, then run the service without root."""

import os
import sys
from pathlib import Path

OFFICE_UID = 10001
OFFICE_GID = 10001


def prepare_data_directory() -> Path:
    data_dir = Path(os.environ.get("OFFICE_DATA_DIR", "/data")).absolute()
    data_dir.mkdir(parents=True, exist_ok=True)

    if os.geteuid() == 0:
        # Umbrel may create bind-mounted app-data directories as root. Correct
        # ownership only; never remove, replace, or rewrite the stored files.
        for current, directories, files in os.walk(
            data_dir, topdown=True, followlinks=False
        ):
            paths = [Path(current)]
            paths.extend(Path(current) / name for name in directories)
            paths.extend(Path(current) / name for name in files)

            for path in paths:
                details = path.stat(follow_symlinks=False)
                if (details.st_uid, details.st_gid) != (OFFICE_UID, OFFICE_GID):
                    path.chown(OFFICE_UID, OFFICE_GID, follow_symlinks=False)

        # Drop all root privileges before starting the web application.
        os.setgroups([])
        os.setgid(OFFICE_GID)
        os.setuid(OFFICE_UID)

    if os.geteuid() != OFFICE_UID or os.getegid() != OFFICE_GID:
        raise RuntimeError(
            "Knetterman's Office must run as UID/GID 10001 after data setup."
        )

    if not os.access(data_dir, os.W_OK | os.X_OK):
        raise PermissionError(
            f"Office data directory is not writable by UID {OFFICE_UID}: {data_dir}"
        )

    return data_dir


def main() -> None:
    prepare_data_directory()
    command = sys.argv[1:] or [
        "uvicorn",
        "office.web:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
    ]
    os.execvp(command[0], command)


if __name__ == "__main__":
    main()
