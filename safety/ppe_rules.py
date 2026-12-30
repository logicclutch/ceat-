"""Rules for Check 2: missing PPE and people in restricted areas.

A "problem" is a short text such as "no helmet" or "in restricted area: Mixer 1 rollers".
The same text is used as the alert label in the event store.
"""

from collections import deque

from safety.detector import Detection

PPE_PREFIX = "no "
ZONE_PREFIX = "in restricted area: "

# Where on the body each item must be, from the top of the head (0) to the
# feet (1). The centre of the item's box must fall in this range. This is
# how a helmet carried in the hand is told apart from one that is worn.
WORN_AT = {
    "helmet": (0.0, 0.25),
    "vest": (0.15, 0.75),
    "gloves": (0.0, 1.0),  # hands can be anywhere
    "shoes": (0.75, 1.0),
}

# Model labels that mean an item above. Our PPE model says "safety-vest".
SAME_AS = {"safety-vest": "vest"}

# A head, bare or with a helmet, must be in the top part of the person. The part is
# bigger than the helmet's, because a person cut off at the waist has a big head.
HEAD_AT = (0.0, 0.35)


def item_name(label: str) -> str:
    """The rules' name for a model label, e.g. "safety-vest" becomes "vest"."""
    return SAME_AS.get(label, label)


def worn_items(person_height: int, items: list[Detection]) -> set[str]:
    """Return the PPE one person wears, e.g. {"helmet", "vest"}.

    `items` are the PPE boxes on this person. A box's top and bottom are
    measured from the top of the person.
    """
    worn = set()
    for item in items:
        name = item_name(item.label)
        if name in WORN_AT and is_at(item, person_height, WORN_AT[name]):
            worn.add(name)
    return worn


def head_seen(person_height: int, items: list[Detection]) -> bool:
    """True when a head or a helmet is at the top of this person.

    Without a head we cannot tell if a helmet is missing: the head is outside
    the picture or hidden, or it is not a person at all. The model once took
    a column of fire for a person.
    """
    return any(
        item.label in ("head", "helmet") and is_at(item, person_height, HEAD_AT)
        for item in items
    )


def is_at(item: Detection, person_height: int, place: tuple[float, float]) -> bool:
    """True when the centre of the item's box is in `place`, a part of the person's height."""
    top, bottom = place
    centre = (item.box[1] + item.box[3]) / 2 / person_height
    return top <= centre <= bottom


def missing_ppe(worn: set[str], required: list[str]) -> set[str]:
    """Return the problems, e.g. {"no vest"}, for the items the area needs and are not worn."""
    return {PPE_PREFIX + name for name in required if name not in worn}


class WornMemory:
    """Remembers the PPE each person was seen wearing, for as long as they are tracked.

    A helmet is easy to see when someone is near the camera. As they walk away
    their head gets small and the model can miss it. Remembering it stops a
    false "no helmet" alert. The cost: someone who takes their helmet off in
    view is caught only once they leave the picture and come back.
    """

    def __init__(self):
        self.worn: dict[int, set[str]] = {}  # person ID -> items seen on them

    def add(self, person_id: int, worn_now: set[str]) -> set[str]:
        """Add what the person wears now. Return everything they were seen wearing."""
        worn = self.worn.setdefault(person_id, set())
        worn.update(worn_now)
        return set(worn)

    def forget(self, person_ids: list[int]) -> None:
        """Drop people the tracker has forgotten."""
        for person_id in person_ids:
            self.worn.pop(person_id, None)


class PersonRules:
    """Decides when a person's problem has lasted long enough to alert.

    We alert when the same person has the problem in `needed_hits` of the
    last `window` checks they were seen in. Each person gets only one alert
    per problem, for as long as the tracker keeps their ID.
    """

    def __init__(self, window: int, needed_hits: int):
        if not 1 <= needed_hits <= window:
            raise ValueError(f"needed_hits must be from 1 to window ({window}), not {needed_hits}")
        self.window = window
        self.needed_hits = needed_hits
        self.history: dict[int, deque[set[str]]] = {}  # person ID -> problems in recent checks
        self.alerted: dict[int, set[str]] = {}  # person ID -> problems already alerted

    def check(self, problems_by_person: dict[int, set[str]]) -> list[tuple[int, str]]:
        """Add one check's problems. Return (person ID, problem) pairs to alert on now."""
        alerts = []
        for person_id, problems in problems_by_person.items():
            history = self.history.setdefault(person_id, deque(maxlen=self.window))
            history.append(problems)
            alerted = self.alerted.setdefault(person_id, set())

            for problem in sorted(problems - alerted):
                hits = sum(1 for past in history if problem in past)
                if hits >= self.needed_hits:
                    alerted.add(problem)
                    alerts.append((person_id, problem))
        return alerts

    def forget(self, person_ids: list[int]) -> None:
        """Drop people the tracker has forgotten."""
        for person_id in person_ids:
            self.history.pop(person_id, None)
            self.alerted.pop(person_id, None)
