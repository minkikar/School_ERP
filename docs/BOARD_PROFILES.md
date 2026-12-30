# Board profiles

A profile is a starting point for a school's own rules: how marks are divided, grades, pass marks, attendance, promotion and areas graded without marks. The school's copy can be changed in full. **No board has approved or checked these.**

The rules are data, not code. `backend/app/modules/academics/rules.py` holds the arithmetic and names no board. `boards.py` holds the profiles.

## How far each was checked

| Level | Meaning | Which |
|---|---|---|
| `official` | Read in the board's own document | CBSE Classes 11 and 12, NIOS |
| `secondary` | Taken from other published sources, because the board's own document couldn't be read | CBSE Classes 9 and 10, CISCE, Maharashtra, Karnataka, Telangana |
| `starter` | Common values, not the board's rules | Every other state, and the lower classes |

The level appears beside the rules in the app, in the setup guide and on the public site. Sources are in [RESEARCH_SOURCES.md](RESEARCH_SOURCES.md).

## What a school must check each year

- Marks for theory, practical and internal parts, and any separate pass mark.
- Grade bands. CBSE Class 12 grades are given by position, by the board, so a school's own tests can only approximate them.
- How many subjects may be failed before a compartment becomes a fail.
- Attendance needed, and how far it can be excused.

## Adding or correcting a profile

Edit `boards.py`, set `evidence`, `source_note` and `source_url` honestly, and restart. `python -m app.cli prepare` validates every profile and loads it. Schools that already copied the old rules keep theirs.
