from decimal import Decimal, ROUND_FLOOR


def floor_i(x: Decimal) -> int:
    return int(x.quantize(Decimal("1"), rounding=ROUND_FLOOR))


def trial_price(hourly: int | None, trial_min: int) -> int | None:
    if not hourly:
        return None
    return floor_i(Decimal(hourly) * Decimal(trial_min) / Decimal(60))


def packages(hourly: int | None, discounts: tuple[int, int, int] = (7, 10, 20)):
    if not hourly:
        return []
    rows = []
    for lessons, disc in ((5, discounts[0]), (10, discounts[1]), (20, discounts[2])):
        ppl = floor_i(Decimal(hourly) * (Decimal(100 - disc) / Decimal(100)))
        rows.append({
            "lessonsCount": lessons,
            "discountPercent": disc,
            "pricePerLessonUzs": ppl,
            "totalUzs": ppl * lessons,
        })
    return rows
