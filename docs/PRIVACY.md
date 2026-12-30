# Privacy and the DPDP Act

**This is not legal advice, and Satrika doesn't claim compliance.** It lists what the software does today to help a school with its duties. The Digital Personal Data Protection Act 2023 and its rules must be read by a qualified adviser before real data goes in. We read the government's own explainer, not the Gazette text of the rules. See [RESEARCH_SOURCES.md](RESEARCH_SOURCES.md).

## Who is responsible

The school decides what is collected and why. Satrika keeps and processes it for the school. For the accounts of people who register a school, Satrika decides.

Almost all students are under 18, so the design assumes a parent acts for them.

## What the software does

| Duty | In Satrika |
|---|---|
| Notice | A plain-language privacy notice, marked as a draft |
| Consent, by purpose | Admission and education, photographs, bus tracking, APAAR and outside messages are recorded separately, with date and method. Parents can change them in their portal. Each change is kept, not overwritten. |
| A parent's consent for a child | Student accounts are created by the school, not the child. Consent is given by a guardian on record. |
| Collect less | Few fields are required. Social category, disability and medical notes are optional, and need their own permission to see. Bank accounts keep four digits. |
| Access | A parent can ask to see the data. The school can save everything held about a child as one file. |
| Correction and erasure | Requests come from the parent's portal with a date to answer by. Erasing removes contact, medical and identity details of a student who has left. Marks and fee records stay, because the school must be able to account for them. |
| Withdrawing consent | Same place. It takes effect at once. |
| No tracking or advertising to children | There is none. No analytics or outside scripts. |
| Security | [SECURITY_MODEL.md](SECURITY_MODEL.md) |

## Retention

Nothing is deleted by itself yet. Each school has to set how long it keeps each kind of record, with advice. These are starting points for that talk, **not legal periods**:

| Record | To consider |
|---|---|
| Admission register, transfer certificates, results | Usually kept for good |
| Fees, receipts, payroll | The period tax and company law require |
| Attendance | Several years after the student leaves |
| Applications that weren't accepted | One year |
| Counselling notes | Shorter than academic records, with a counsellor's view |
| Messages and visitor logs | One to two years |

## If something goes wrong

1. **Contain it.** Suspend the account or school from the console. Change the secrets in `.env`. Keep the logs.
2. **Understand it.** The audit log shows who did what. Find out whose data, what kind and since when.
3. **Tell people.** Affected schools at once. The Data Protection Board and the people affected as the rules require. An adviser confirms the wording and the deadline.
4. **Repair it**, then test the repair.
5. **Write it down**, and change what allowed it.

A named person must own this plan before launch. None is named yet.

## Before real data goes in

- A lawyer reviews the notice, the terms, consent wording and retention.
- Verifiable parental consent as the final rules describe it. Today the school confirms the guardian.
- Automatic deletion by the school's retention periods. **Not built yet.**
- Agreements with every provider that receives data, such as SMS, email, payment and hosting companies.
