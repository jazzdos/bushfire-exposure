"""Filesystem layout for data and logs.

Under the data root:

- raw: append-only, irreplaceable landing of NRT downloads, one directory per
  dataset and fetch stamp.
- interim: scratch space, safe to delete.
- curated: database dumps and curated tables.

Both roots come from environment variables and fall back to directories under
the home directory, computed when `Paths.from_env` is called. A host with a
dedicated data volume overrides the data root, for example
FIRE_EXPOSURE_DATA_ROOT=/mnt/data/fire-exposure.
"""

# Adapted from accu-tracker/src/accu_tracker/config.py at e4ab580

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

DATA_ROOT_ENV: Final = "FIRE_EXPOSURE_DATA_ROOT"
LOG_ROOT_ENV: Final = "FIRE_EXPOSURE_LOG_ROOT"


@dataclass(frozen=True, slots=True)
class Paths:
    """Resolved data and log roots.

    Args:
        data_root: Directory holding the raw, interim and curated trees.
        log_root: Directory for log files.
    """

    data_root: Path
    log_root: Path

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "Paths":
        """Build paths from the environment, or from `environ` when given.

        An unset or empty variable selects the default under the home directory.
        """
        env = os.environ if environ is None else environ
        home = Path.home()
        data_root = env.get(DATA_ROOT_ENV) or home / "data" / "fire-exposure"
        log_root = env.get(LOG_ROOT_ENV) or home / "logs" / "fire-exposure"
        return cls(
            data_root=Path(data_root).expanduser(),
            log_root=Path(log_root).expanduser(),
        )

    @property
    def raw(self) -> Path:
        """Append-only NRT landing tree."""
        return self.data_root / "raw"

    @property
    def interim(self) -> Path:
        """Scratch tree."""
        return self.data_root / "interim"

    @property
    def curated(self) -> Path:
        """Dumps and curated tables."""
        return self.data_root / "curated"
