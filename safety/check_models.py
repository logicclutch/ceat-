"""Load each check's model the first time it is needed.

The replays and the live view draw the boxes of three checks: fire (Check 1),
PPE (Check 2) and forklifts (Check 3). A model that cannot be loaded is tried only once, and
the reason is kept so the page can show it. The video still plays.
"""

import logging
import threading

from safety.detector import Detector, load_detector

# The checks whose boxes are drawn on the check pages, in the page's order.
BOX_CHECKS = ("fire", "ppe", "forklift")
NAMES = {"fire": "fire", "ppe": "PPE", "forklift": "forklift", "exit": "people"}

log = logging.getLogger(__name__)


class CheckModels:
    def __init__(self, models: dict[str, dict]):
        self.models = models  # check name -> its settings file's model block
        self.detectors: dict[str, Detector] = {}
        self.failed: dict[str, str] = {}  # check name -> why its model did not load
        self.lock = threading.Lock()

    def detector(self, check: str) -> Detector | None:
        """The check's detector, or None if it has no model or the model did not load."""
        with self.lock:
            if check not in self.models or check in self.failed:
                return None
            if check not in self.detectors:
                try:
                    self.detectors[check] = load_detector(self.models[check])
                except Exception as error:
                    name = NAMES[check]
                    self.failed[check] = (
                        f"No {name} boxes: could not load the {name} model. {error}"
                    )
                    log.error(self.failed[check])
                    return None
            return self.detectors[check]

    def problems(self, checks: list[str]) -> dict[str, str]:
        """Why these checks have no boxes, for the ones whose model did not load."""
        with self.lock:
            return {check: self.failed[check] for check in checks if check in self.failed}
