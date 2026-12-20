"""Entry point for AdaptiveNetOptimizer."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# Ensure local package imports work regardless of current working directory.
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from ui.dashboard import OptimizerDashboard


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    app = OptimizerDashboard()
    app.run()


if __name__ == "__main__":
    main()
