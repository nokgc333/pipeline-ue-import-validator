"""Allow ``python -m pipeline_ue_import_validator``."""

import sys

from .cli import main

if __name__ == "__main__":  # pragma: no branch
    sys.exit(main())
