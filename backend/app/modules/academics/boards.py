"""Starting board profiles.

``evidence`` says how far each profile can be trusted:

* official   the board's own published text was read
* secondary  taken from news or education sites, which sometimes disagree
* starter    a neutral template; the school must enter its board's rules

None of these is an endorsement by, or affiliation with, any board.
"""

from datetime import date
from typing import Any

REVIEWED = date(2026, 12, 23)

EIGHT_BANDS = [("A1", 91, 10), ("A2", 81, 9), ("B1", 71, 8), ("B2", 61, 7), ("C1", 51, 6), ("C2", 41, 5), ("D", 33, 4), ("E", 0, 0)]
FIVE_BANDS = [("A", 80, None), ("B", 60, None), ("C", 45, None), ("D", 33, None), ("E", 0, None)]
EARLY_BANDS = [("Confident", 75, None), ("Progressing", 40, None), ("Beginning", 0, None)]
AREAS = ["Work education", "Art education", "Health and physical education", "Discipline"]


def _bands(rows: list[tuple[str, int, int | None]]) -> list[dict[str, Any]]:
    return [{"grade": g, "from_percent": start, "points": points} for g, start, points in rows]


def _part(code: str, name: str, maximum: int, minimum: int | None = None) -> dict[str, Any]:
    return {"code": code, "name": name, "max": maximum, "min_percent": minimum}


def _rules(parts: list[dict[str, Any]], *, practical: list[dict[str, Any]] | None = None, bands: list[Any] = EIGHT_BANDS,
           subject: int = 33, aggregate: int | None = None, min_subjects: int | None = None, compartment: int = 0,
           attendance: int = 75, condone: int | None = None, promote_on_pass: bool = True, areas: list[str] = AREAS,
           grades: list[str] | None = None, show_marks: bool = True, words: str = "pass") -> dict[str, Any]:
    return {
        "components": parts, "practical_components": practical or [], "bands": _bands(bands),
        "passing": {"subject_percent": subject, "aggregate_percent": aggregate, "min_subjects": min_subjects,
                    "compartment_subjects": compartment},
        "attendance": {"min_percent": attendance, "condone_percent": condone},
        "promotion": {"requires_pass": promote_on_pass, "requires_attendance": False},
        "co_scholastic": {"areas": areas, "grades": grades or ["A", "B", "C", "D", "E"]},
        "show_rank": False, "show_marks": show_marks, "result_words": words,
    }


def _group(key: str, name: str, classes: tuple[int, int], evidence: str, source: str, rules: dict[str, Any]) -> dict[str, Any]:
    return {"key": key, "name": name, "classes": list(classes), "evidence": evidence, "source": source, "rules": rules}


WRITTEN_AND_INTERNAL = [_part("TH", "Written examination", 80), _part("IA", "Internal assessment", 20)]
SINGLE_PAPER = [_part("TH", "Written examination", 100)]

EARLY_YEARS = _group("early", "Pre-primary to Class 2", (-2, 2), "starter", "Descriptive levels, no pass or fail.",
                     _rules([_part("OB", "Observation", 100)], bands=EARLY_BANDS, subject=0, promote_on_pass=False,
                            areas=["Language", "Numbers", "Social skills", "Physical development"],
                            grades=["Confident", "Progressing", "Beginning"], show_marks=False))


def _school_years(subject: int, parts: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return _group("school", "Classes 3 to 8", (3, 8), "starter", "School-based assessment. Set the school's own split.",
                  _rules(parts or WRITTEN_AND_INTERNAL, subject=subject, promote_on_pass=False))


def _state(code: str, name: str, state: str, *, start: int = 4, evidence: str = "starter", subject: int = 33,
           note: str = "", secondary: dict[str, Any] | None = None, senior: dict[str, Any] | None = None) -> dict[str, Any]:
    source = note or "Neutral starting template. Enter this board's current rules before using it for results."
    return {
        "code": code, "name": name, "kind": "state", "state": state, "session_start_month": start, "evidence": evidence,
        "source_note": source, "source_url": "",
        "groups": [EARLY_YEARS, _school_years(subject),
                   _group("secondary", "Classes 9 and 10", (9, 10), evidence, source,
                          secondary or _rules(WRITTEN_AND_INTERNAL, subject=subject, compartment=2)),
                   _group("senior", "Classes 11 and 12", (11, 12), "starter", source if evidence == "starter" else
                          "Not researched. Enter the board's current rules.",
                          senior or _rules(WRITTEN_AND_INTERNAL, practical=[_part("TH", "Theory", 70), _part("PR", "Practical", 30)],
                                           subject=subject, compartment=1))],
    }


CBSE_SENIOR = ("CBSE Senior Secondary Curriculum 2026-27, section 4. Class 11 uses the printed absolute scale. Class 12 "
               "grades are positional and awarded by the Board, so the school's own Class 12 tests use the Class 11 scale "
               "here. The pass mark comes from secondary sources.")
CISCE_NOTE = ("CISCE's own regulations could not be opened. Reports disagree on whether the pass mark is 33% or 35% and "
              "whether it applies to each subject. Confirm with the current regulations.")

BOARDS: list[dict[str, Any]] = [
    {
        "code": "cbse", "name": "Central Board of Secondary Education (CBSE)", "kind": "national", "state": "",
        "session_start_month": 4, "evidence": "official", "source_url": "https://cbseacademic.nic.in/curriculum_2027.html",
        "source_note": "Classes 11 and 12 read from the official curriculum. Classes 9 and 10 rest on secondary sources.",
        "groups": [
            EARLY_YEARS, _school_years(33),
            _group("secondary", "Classes 9 and 10", (9, 10), "secondary",
                   "80 marks written and 20 internal (periodic tests, multiple assessment, portfolio and subject enrichment, "
                   "5 marks each), as reported for 2026-27.",
                   _rules([_part("TH", "Written examination", 80, 33), _part("PT", "Periodic tests", 5), _part("MA", "Multiple assessment", 5),
                           _part("PF", "Portfolio", 5), _part("SE", "Subject enrichment", 5)], compartment=2)),
            _group("senior", "Classes 11 and 12", (11, 12), "official", CBSE_SENIOR,
                   _rules([_part("TH", "Theory", 80, 33), _part("IA", "Internal assessment", 20, 33)],
                          practical=[_part("TH", "Theory", 70, 33), _part("PR", "Practical", 30, 33)], min_subjects=5, compartment=1,
                          areas=["Health and physical education", "Work experience (SEWA)", "General studies"],
                          grades=["A1", "A2", "B1", "B2", "C1", "C2", "D1", "D2", "E"])),
        ],
    },
    {
        "code": "cisce", "name": "Council for the Indian School Certificate Examinations (ICSE and ISC)", "kind": "national",
        "state": "", "session_start_month": 4, "evidence": "secondary", "source_url": "https://cisce.org/", "source_note": CISCE_NOTE,
        "groups": [
            EARLY_YEARS, _school_years(33),
            _group("icse", "ICSE, Classes 9 and 10", (9, 10), "secondary",
                   CISCE_NOTE + " Many Group III subjects split 50:50; set that on the subject.",
                   _rules(WRITTEN_AND_INTERNAL, bands=FIVE_BANDS, subject=33, min_subjects=5, words="qualified",
                          areas=["SUPW and community service"])),
            _group("isc", "ISC, Classes 11 and 12", (11, 12), "secondary",
                   CISCE_NOTE + " From 2027 a pass in English and four other subjects is reported. Mark English as compulsory.",
                   _rules(WRITTEN_AND_INTERNAL, practical=[_part("TH", "Theory", 70), _part("PR", "Practical and project", 30)],
                          bands=FIVE_BANDS, subject=35, min_subjects=5, words="qualified", areas=["SUPW and community service"])),
        ],
    },
    {
        "code": "nios", "name": "National Institute of Open Schooling (NIOS)", "kind": "open", "state": "", "session_start_month": 4,
        "evidence": "official", "source_url": "https://nios.ac.in/student-information-section/evaluation.aspx",
        "source_note": "Pass rules read from NIOS's evaluation page. The 20% weight for tutor-marked assignments is from "
                       "secondary sources. Nine chances over five years are not tracked by Satrika.",
        "groups": [
            _group("secondary", "Secondary", (9, 10), "official", "33% in the aggregate of theory and practical. Five subjects.",
                   _rules([_part("TH", "Public examination", 80), _part("TMA", "Tutor-marked assignment", 20)],
                          practical=[_part("TH", "Theory", 64), _part("TMA", "Tutor-marked assignment", 16), _part("PR", "Practical", 20)],
                          min_subjects=5, attendance=0, areas=[])),
            _group("senior", "Senior secondary", (11, 12), "official", "33% separately in theory and practical, and in the aggregate.",
                   _rules([_part("TH", "Public examination", 80, 33), _part("TMA", "Tutor-marked assignment", 20)],
                          practical=[_part("TH", "Theory", 64, 33), _part("TMA", "Tutor-marked assignment", 16), _part("PR", "Practical", 20, 33)],
                          min_subjects=5, attendance=0, areas=[])),
        ],
    },
    _state("mh", "Maharashtra State Board (MSBSHSE)", "Maharashtra", start=6, evidence="secondary", subject=35,
           note="80 written and 20 internal with a 35% pass mark is widely reported. Sources disagree on whether 35% applies "
                "to each part separately."),
    _state("ka", "Karnataka School Examination and Assessment Board (KSEAB)", "Karnataka", start=6, evidence="secondary",
           note="The pass mark is reported to have moved from 35% to 33% from the 2025-26 session."),
    _state("ts", "Board of Secondary Education, Telangana", "Telangana", start=6, evidence="secondary", subject=35,
           note="80 written and 20 internal with 35% in each subject, as reported."),
    _state("ap", "Board of Secondary Education, Andhra Pradesh", "Andhra Pradesh", start=6),
    _state("as", "Assam State School Education Board", "Assam", start=4),
    _state("br", "Bihar School Examination Board", "Bihar"),
    _state("cg", "Chhattisgarh Board of Secondary Education", "Chhattisgarh"),
    _state("ga", "Goa Board of Secondary and Higher Secondary Education", "Goa"),
    _state("gj", "Gujarat Secondary and Higher Secondary Education Board", "Gujarat", start=6),
    _state("hr", "Board of School Education, Haryana", "Haryana"),
    _state("hp", "Himachal Pradesh Board of School Education", "Himachal Pradesh"),
    _state("jk", "Jammu and Kashmir Board of School Education", "Jammu and Kashmir"),
    _state("jh", "Jharkhand Academic Council", "Jharkhand"),
    _state("kl", "Kerala General Education Department", "Kerala", start=6),
    _state("mp", "Board of Secondary Education, Madhya Pradesh", "Madhya Pradesh"),
    _state("mn", "Board of Secondary Education, Manipur", "Manipur"),
    _state("ml", "Meghalaya Board of School Education", "Meghalaya"),
    _state("mz", "Mizoram Board of School Education", "Mizoram"),
    _state("nl", "Nagaland Board of School Education", "Nagaland"),
    _state("od", "Board of Secondary Education, Odisha", "Odisha"),
    _state("pb", "Punjab School Education Board", "Punjab"),
    _state("rj", "Board of Secondary Education, Rajasthan", "Rajasthan"),
    _state("tn", "Tamil Nadu State Board", "Tamil Nadu", start=6),
    _state("tr", "Tripura Board of Secondary Education", "Tripura"),
    _state("up", "Uttar Pradesh Board (UPMSP)", "Uttar Pradesh"),
    _state("uk", "Uttarakhand Board of School Education", "Uttarakhand"),
    _state("wb", "West Bengal Board of Secondary Education", "West Bengal", start=1),
    {
        "code": "custom", "name": "Another board, or the school's own rules", "kind": "state", "state": "", "session_start_month": 4,
        "evidence": "starter", "source_url": "", "source_note": "A neutral template to edit.",
        "groups": [EARLY_YEARS, _school_years(33, SINGLE_PAPER),
                   _group("secondary", "Classes 9 to 12", (9, 12), "starter", "Enter your board's rules.",
                          _rules(SINGLE_PAPER, practical=[_part("TH", "Theory", 70), _part("PR", "Practical", 30)], compartment=1))],
    },
]
