"""The shape of a school's academic rules, and the arithmetic that applies them.

No board is named here. Boards differ only in the data, so a rule change is an edit, not a release.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HUNDRED = Decimal(100)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Component(Strict):
    code: str = Field(min_length=1, max_length=8, pattern=r"^[A-Z0-9]+$")
    name: str = Field(min_length=1, max_length=60)
    max: Decimal = Field(gt=0, le=1000)
    # Null means this part has no separate pass mark.
    min_percent: Decimal | None = Field(default=None, ge=0, le=100)


class Band(Strict):
    grade: str = Field(min_length=1, max_length=12)
    from_percent: Decimal = Field(ge=0, le=100)
    points: Decimal | None = None
    label: str = ""


class PassRule(Strict):
    subject_percent: Decimal = Field(default=Decimal(33), ge=0, le=100)
    aggregate_percent: Decimal | None = Field(default=None, ge=0, le=100)
    min_subjects: int | None = Field(default=None, ge=1, le=12)
    # Failing this many subjects or fewer gives a compartment (another chance) instead of a fail.
    compartment_subjects: int = Field(default=0, ge=0, le=5)


class AttendanceRule(Strict):
    min_percent: Decimal = Field(default=Decimal(75), ge=0, le=100)
    condone_percent: Decimal | None = Field(default=None, ge=0, le=100)


class PromotionRule(Strict):
    requires_pass: bool = True
    requires_attendance: bool = False


class CoScholastic(Strict):
    areas: list[str] = []
    grades: list[str] = ["A", "B", "C", "D", "E"]


class Rules(Strict):
    components: list[Component] = Field(min_length=1)
    practical_components: list[Component] = []
    bands: list[Band] = Field(min_length=1)
    passing: PassRule = PassRule()
    attendance: AttendanceRule = AttendanceRule()
    promotion: PromotionRule = PromotionRule()
    co_scholastic: CoScholastic = CoScholastic()
    show_rank: bool = False
    show_marks: bool = True
    result_words: Literal["pass", "qualified"] = "pass"

    @model_validator(mode="after")
    def _consistent(self) -> "Rules":
        starts = [b.from_percent for b in self.bands]
        if len(set(starts)) != len(starts):
            raise ValueError("Two grades start at the same percentage")
        if min(starts) != 0:
            raise ValueError("The lowest grade must start at 0%")
        for group in (self.components, self.practical_components):
            codes = [c.code for c in group]
            if len(set(codes)) != len(codes):
                raise ValueError("Each part of the marks needs its own code")
        return self


def percent(marks: Decimal, maximum: Decimal) -> Decimal:
    if maximum <= 0:
        return Decimal(0)
    return (marks * HUNDRED / maximum).quantize(Decimal("0.01"), ROUND_HALF_UP)


def grade_for(rules: Rules, value: Decimal) -> str:
    """Bands are given for whole percentages, so 90.5 rounds to 91 before the band is chosen."""
    rounded = value.quantize(Decimal(1), ROUND_HALF_UP)
    return max((b for b in rules.bands if b.from_percent <= rounded), key=lambda b: b.from_percent).grade


def score_subject(rules: Rules, components: list[Component], marks: dict[str, Any], state: str) -> dict[str, Any]:
    """Result of one subject: total, percentage, grade, and whether it was passed."""
    maximum = sum((c.max for c in components), Decimal(0))
    if state == "exempt":
        return {"total": None, "max": Decimal(0), "percent": None, "grade": "EX", "passed": True, "counts": False}
    if state in ("absent", "medical"):
        return {"total": Decimal(0), "max": maximum, "percent": Decimal(0), "grade": "AB" if state == "absent" else "ML",
                "passed": False, "counts": True}
    entered = {c.code: Decimal(str(marks[c.code])) for c in components if marks.get(c.code) is not None}
    if len(entered) < len(components):
        return {"total": sum(entered.values(), Decimal(0)), "max": maximum, "percent": None, "grade": "", "passed": None, "counts": True}
    total = sum(entered.values(), Decimal(0))
    value = percent(total, maximum)
    passed = value >= rules.passing.subject_percent and all(
        c.min_percent is None or percent(entered[c.code], c.max) >= c.min_percent for c in components)
    return {"total": total, "max": maximum, "percent": value, "grade": grade_for(rules, value), "passed": passed, "counts": True}


def decide(rules: Rules, subjects: list[dict[str, Any]], aggregate: Decimal, *, compulsory_failed: bool = False) -> str:
    """pass, compartment, fail or incomplete for a whole examination."""
    counted = [s for s in subjects if s["counts"]]
    if not counted or any(s["passed"] is None for s in counted):
        return "incomplete"
    failed = [s for s in counted if not s["passed"]]
    rule = rules.passing
    aggregate_ok = rule.aggregate_percent is None or aggregate >= rule.aggregate_percent
    if rule.min_subjects is not None:
        needed = min(rule.min_subjects, len(counted))
        short = max(0, needed - (len(counted) - len(failed))) + (1 if compulsory_failed else 0)
    else:
        short = len(failed)
    if short == 0 and aggregate_ok:
        return "pass"
    return "compartment" if 0 < short <= rule.compartment_subjects and aggregate_ok else "fail"
