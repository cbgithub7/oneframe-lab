"""The one name SAM 2 imports from `iopath.common.file_io`: `g_pathmgr`, importable, never usable."""

from __future__ import annotations

from typing import NoReturn


class _PathManager:
    def __getattr__(self, name: str) -> NoReturn:
        raise RuntimeError(
            f"g_pathmgr.{name} is iopath's, which this runtime does not have: SAM 2 here reads its "
            "checkpoint whole, and no config it builds names a pretrained trunk (weights_path)."
        )


g_pathmgr = _PathManager()
