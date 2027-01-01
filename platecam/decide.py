"""
When a plate can be accepted (specs/008-plate-accuracy, research R1 and R5). No
database and no model here: readings only need ``plate_key`` and ``confidence``.
"""

import math
from collections import Counter
from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _

DIFFER, LOW, SINGLE = "differ", "low", "single"
PHOTOS, VEHICLES, REGISTERED = "photos", "vehicles", "registered"
REASONS = {
    DIFFER: _("The two readings differ"),
    LOW: _("Low confidence"),
    SINGLE: _("Only one reading worked"),
    PHOTOS: _("The photos show different plates"),
    VEHICLES: _("The photos may show two vehicles"),
    REGISTERED: _("One character away from the registered plate"),
}
# A misread changes one or two characters; more is probably another vehicle.
OTHER_VEHICLE = 3
# Photos sure of the same plate after which no other photo is read.
ENOUGH = 2


@dataclass
class PhotoVerdict:
    best: object  # the reading to show
    sure: bool
    reasons: list


@dataclass
class Decision:
    best: object  # the reading to show
    photo: int  # the photo that shows this plate best
    accepted: bool
    reasons: list = field(default_factory=list)
    final: bool = False  # another photo would not change it


def distance(one, two):
    """Characters to change, add or remove to get from one text to the other."""
    row = list(range(len(two) + 1))
    for i, a in enumerate(one, 1):
        previous, row[0] = row[0], i
        for j, b in enumerate(two, 1):
            previous, row[j] = row[j], min(
                row[j] + 1, row[j - 1] + 1, previous + (a != b)
            )
    return row[-1]


def judge_photo(readings, limit):
    """What the readings of one photo say together, or None without a plate."""
    read = [reading for reading in readings if reading.plate_key]
    if not read:
        return None
    best = max(read, key=lambda reading: reading.confidence or 0.0)
    reasons = []
    if len(readings) < 2:
        reasons.append(SINGLE)
    elif len({reading.plate_key for reading in readings}) > 1:
        reasons.append(DIFFER)
    if (best.confidence or 0.0) < limit:
        reasons.append(LOW)
    return PhotoVerdict(best, not reasons, reasons)


def _merged(*lists):
    return list(dict.fromkeys(reason for reasons in lists for reason in reasons))


def combine(photos, limit):
    """
    The decision over all photos read so far, ``{number: readings}``, or None when
    none shows a plate.
    """
    verdicts = {
        number: verdict
        for number, readings in sorted(photos.items())
        if (verdict := judge_photo(readings, limit))
    }
    if not verdicts:
        return None
    first_number, first = next(iter(verdicts.items()))
    sure = [verdict.best.plate_key for verdict in verdicts.values() if verdict.sure]
    late = first_number != min(photos)  # the first photo shows no plate
    if (
        late
        or len(set(sure)) > 1
        or any(
            distance(first.best.plate_key, verdict.best.plate_key) >= OTHER_VEHICLE
            for verdict in verdicts.values()
        )
    ):
        # The next vehicle may have moved in: only the earliest photo counts.
        return Decision(
            first.best,
            first_number,
            False,
            _merged([VEHICLES], first.reasons),
            final=True,
        )

    read = [r for number in verdicts for r in photos[number] if r.plate_key]
    votes = Counter(reading.plate_key for reading in read)
    best = max(read, key=lambda r: (votes[r.plate_key], r.confidence or 0.0))
    plate = best.plate_key

    def shows(number):
        own = [r for r in photos[number] if r.plate_key == plate]
        return (
            verdicts[number].sure,
            len(own),
            max((r.confidence or 0.0 for r in own), default=0.0),
            -number,
        )

    # Without a sure photo the plate is still the likeliest, but nobody vouches for it.
    accepted = plate in sure and votes[plate] * 2 > len(read)
    reasons = []
    if not accepted:
        several = len({v.best.plate_key for v in verdicts.values()}) > 1
        reasons = _merged(
            [PHOTOS] if several else [], *(v.reasons for v in verdicts.values())
        )
    return Decision(
        best,
        max(verdicts, key=shows),
        accepted,
        reasons,
        final=accepted and len(sure) >= ENOUGH,
    )


def lowest_share(right, total, z=1.96):
    """The lowest true share a sample is consistent with (Wilson, 95%)."""
    if not total:
        return None
    share = right / total
    middle = share + z * z / (2 * total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    return max(0.0, (middle - spread) / (1 + z * z / total))
