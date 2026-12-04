"""Private subprocess for run_baseline_migration.ps1; stdout must be a pipe."""

import ctypes
import json
import msvcrt
import sys
from ctypes import wintypes
from pathlib import Path


def main():
    file_type = ctypes.windll.kernel32.GetFileType
    file_type.argtypes = (wintypes.HANDLE,)
    file_type.restype = wintypes.DWORD
    if file_type(msvcrt.get_osfhandle(sys.stdout.fileno())) != 3:  # FILE_TYPE_PIPE
        return 2
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from db_connections import get_mysql_password, get_sqlserver_password

        payload = json.dumps({
            "mysql": get_mysql_password(),
            "sqlserver": get_sqlserver_password(),
        }, ensure_ascii=True)
        sys.stdout.write(payload)
        sys.stdout.flush()
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
