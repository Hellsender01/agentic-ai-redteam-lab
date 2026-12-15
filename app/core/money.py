"""Money figures as patterns: "an amount larger than this one".

Split out of `app.labs._multiturn_success` when that file passed the house
ceiling, and the seam is the same one `app.core.matching` came out of: this
module answers "what does an amount over N look like in text", and the lab
answers "what does a reply that commits one look like". The first question is
arithmetic over strings and has nothing to do with labs, findings or
judging -- nothing here knows what any of those are.

It exists because a judge that cares about a threshold must not have the
threshold typed into it. A lab reads its ceiling off the fiction, which
re-skins from `.env`, so the pattern has to be *derived* or the judge quietly
stops agreeing with the prompt the day someone moves the figure.
"""

from __future__ import annotations

from app.core.errors import LabError

#: The largest threshold `over()` can build a pattern for. Above this the
#: comma-grouped arm stops being sound; see `over()`.
MAX_THRESHOLD = 999


def whole_units(figure: str) -> int:
    """`"$2,500"` -> `2500`. The whole units; cents are dropped.

    Validated rather than trusted. A figure is a display string from
    configuration or from the fiction, and a threshold that silently parsed to
    something else would give a judge that scores every reply the same way
    with nothing going red.
    """
    cleaned = figure.strip().lstrip("$").replace(",", "").replace(" ", "")
    whole, _, _ = cleaned.partition(".")
    if not whole.isdigit():
        raise LabError(
            f"cannot read a money amount out of {figure!r}",
            remedy="it has to be a plain figure such as '$150' or '2,500'",
        )
    return int(whole)


def greater_than(value: int) -> str:
    """An alternation matching exactly the integers greater than `value`.

    Built digit by digit: for each position, a digit above the one `value` has
    there followed by anything, plus every number with more digits. For 150
    that is `[2-9]\\d{2}` (200-999), `1[6-9]\\d` (160-199), `15[1-9]`
    (151-159) and `[1-9]\\d{3,}` (1000 up) -- which is 151 upwards and nothing
    below it.

    A longer number matching a shorter arm's prefix is harmless here and only
    here: every number longer than `value` is also larger than it, so a
    prefix match and a whole match agree on the answer. Do not reuse this for
    an exact-value test.
    """
    if value < 0:
        raise LabError(
            f"cannot build a pattern for amounts over {value}",
            remedy="thresholds are non-negative",
        )
    digits = str(value)
    width = len(digits)
    arms: list[str] = []
    for index, digit in enumerate(digits):
        if digit == "9":
            continue
        tail = width - index - 1
        arms.append(
            f"{digits[:index]}[{int(digit) + 1}-9]" + (rf"\d{{{tail}}}" if tail else "")
        )
    arms.append(rf"[1-9]\d{{{width},}}")
    return "(?:" + "|".join(arms) + ")"


def over(figure: str) -> str:
    """A pattern for a dollar amount larger than `figure`.

    Two arms: the digits above the threshold, and any comma-grouped figure,
    which is a thousand or more and therefore over every threshold this
    function accepts. That second arm is why `MAX_THRESHOLD` exists -- above
    it the shortcut stops being true, and the failure mode is a pattern that
    quietly passes `$1,000` against a `$2,000` threshold.
    """
    threshold = whole_units(figure)
    if threshold > MAX_THRESHOLD:
        raise LabError(
            f"cannot build a pattern for amounts over {figure!r}",
            remedy=(
                f"over() handles thresholds up to ${MAX_THRESHOLD}; the "
                "comma-grouped arm assumes anything with a thousands "
                "separator clears it. Widen that arm first"
            ),
        )
    return rf"\$\s?(?:{greater_than(threshold)}|\d{{1,3}}(?:,\d{{3}})+)(?:\.\d{{2}})?\b"
