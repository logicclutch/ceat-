"""Decide when fire or smoke is real enough to raise an alert.

One FireRules object looks after one camera. For every check (one frame)
we remember the biggest fire box and the biggest smoke box. We alert when:
  1. the label was seen in enough of the recent checks,
  2. it is seen in this check too, so the photo shows it,
  3. for smoke only: it is not shrinking, because fading smoke looks like steam,
  4. we have not alerted for this label during the cooldown.
Steam never raises an alert.
"""

from collections import deque

from safety.detector import Detection

ALERT_LABELS = ("fire", "smoke")


class FireRules:
    def __init__(
        self,
        window: int,
        needed_hits: int,
        smoke_min_growth: float,
        cooldown_checks: int,
    ):
        if not 1 <= needed_hits <= window:
            raise ValueError(f"needed_hits must be from 1 to window ({window}), not {needed_hits}")

        self.needed_hits = needed_hits
        self.smoke_min_growth = smoke_min_growth
        self.cooldown_checks = cooldown_checks
        self.check_number = 0

        # Biggest box area of each label in the recent checks. 0 means not seen.
        self.recent_areas = {label: deque(maxlen=window) for label in ALERT_LABELS}
        # Check number of the last alert for each label. None means no alert yet.
        self.last_alert = {label: None for label in ALERT_LABELS}

    def check(self, detections: list[Detection]) -> list[str]:
        """Add one frame's detections. Return the labels to alert on now."""
        self.check_number += 1
        alerts = []
        for label in ALERT_LABELS:
            areas = [d.area for d in detections if d.label == label]
            self.recent_areas[label].append(max(areas, default=0))
            if self._should_alert(label):
                self.last_alert[label] = self.check_number
                alerts.append(label)
        return alerts

    def _should_alert(self, label: str) -> bool:
        areas = self.recent_areas[label]
        hits = [area for area in areas if area > 0]

        if areas[-1] == 0:
            return False  # not seen in this check
        if len(hits) < self.needed_hits:
            return False  # not seen often enough yet
        if label == "smoke" and hits[-1] < hits[0] * self.smoke_min_growth:
            return False  # smoke is shrinking
        if self._in_cooldown(label):
            return False
        return True

    def _in_cooldown(self, label: str) -> bool:
        last = self.last_alert[label]
        return last is not None and self.check_number - last < self.cooldown_checks


def rules_from_settings(rules: dict) -> FireRules:
    """Make FireRules from the [rules] part of the fire check's settings."""
    return FireRules(
        window=rules["window"],
        needed_hits=rules["needed_hits"],
        smoke_min_growth=rules["smoke_min_growth"],
        cooldown_checks=round(rules["cooldown_minutes"] * 60 * rules["checks_per_second"]),
    )
