# Database schema

This file is written by `scripts/generate-docs`. Change the code, then run it again.

PostgreSQL 18. 169 tables, 160 of them owned by one school.

Rules that hold everywhere:

- Primary keys are UUIDv7, so they sort by creation time and can't be guessed.
- A table with `tenant_id` has row-level security. Its foreign keys to other school-owned tables include `tenant_id`, so a row can't point into another school.
- Every table has `created_at` and `updated_at`. They are left out below, with `id` and `tenant_id`.
- Money is stored in paise, as whole numbers, in columns ending in `_paise`.
- `fee_ledger`, `receipts` and `audit_logs` can only be added to. The application's database role has no right to change or delete their rows.


## Academics

### academic_policies

The school's own copy of the rules for a group of classes.

| Column | Type | Notes |
|---|---|---|
| name | varchar(120) | required |
| board_code | varchar(40) | required |
| group_key | varchar(40) | required |
| rules | jsonb | required |
| is_customised | boolean | required |

Unique within a school: name.

### academic_years

| Column | Type | Notes |
|---|---|---|
| name | varchar(20) | required |
| starts_on | date | required |
| ends_on | date | required |
| is_current | boolean | required |
| is_closed | boolean | required |

Unique within a school: name.

### boards (shared by the platform)

A board profile offered to every school. Schools copy the rules and may change their copy.

| Column | Type | Notes |
|---|---|---|
| code | varchar(40) | required |
| name | varchar(160) | required |
| kind | varchar(32) | required |
| state | varchar(80) | required |
| session_start_month | integer | required |
| groups | jsonb | required |
| evidence | varchar(32) | required |
| source_note | varchar(500) | required |
| source_url | varchar(300) | required |
| reviewed_on | date |  |
| position | integer | required |

Unique: code.

### calendar_events

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| title | varchar(160) | required |
| kind | varchar(32) | required |
| starts_on | date | required |
| ends_on | date | required |
| class_id | uuid | → classes |
| description | text | required |
| staff_only | boolean | required |

### class_subjects

A subject as taught in one class, with that class's marks split.

| Column | Type | Notes |
|---|---|---|
| class_id | uuid | → classes, required |
| subject_id | uuid | → subjects, required |
| is_optional | boolean | required |
| has_practical | boolean | required |
| is_compulsory_pass | boolean | required |
| components | jsonb | required |
| periods_per_week | integer | required |
| position | integer | required |

Unique within a school: class_id, subject_id.

### classes

| Column | Type | Notes |
|---|---|---|
| name | varchar(60) | required |
| level | integer | required |
| stream | varchar(40) | required |
| policy_id | uuid | → academic_policies |
| next_class_id | uuid | → classes |

Unique within a school: name.

### lesson_plans

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| employee_id | uuid | → employees, required |
| section_id | uuid | → sections, required |
| subject_id | uuid | → subjects, required |
| unit_id | uuid | → syllabus_units |
| week_start | date | required |
| title | varchar(200) | required |
| objectives | text | required |
| activities | text | required |
| resources | text | required |
| assessment | text | required |
| status | varchar(32) | required |
| review_note | varchar(400) | required |
| reviewed_at | timestamp with time zone |  |

### rooms

| Column | Type | Notes |
|---|---|---|
| name | varchar(60) | required |
| kind | varchar(32) | required |
| capacity | integer | required |
| campus_id | uuid | → campuses |

Unique within a school: name.

### sections

| Column | Type | Notes |
|---|---|---|
| class_id | uuid | → classes, required |
| name | varchar(20) | required |
| campus_id | uuid | → campuses |
| room_id | uuid | → rooms |
| class_teacher_id | uuid | → employees |
| capacity | integer | required |
| position | integer | required |

Unique within a school: class_id, name.

### student_subjects

Optional subjects a student has chosen for a year.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| student_id | uuid | → students, required |
| class_subject_id | uuid | → class_subjects, required |

Unique within a school: academic_year_id, student_id, class_subject_id.

### subjects

| Column | Type | Notes |
|---|---|---|
| code | varchar(20) | required |
| name | varchar(80) | required |
| kind | varchar(32) | required |
| color | varchar(9) | required |

Unique within a school: code.

### syllabus_progress

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| section_id | uuid | → sections, required |
| unit_id | uuid | → syllabus_units, required |
| status | varchar(32) | required |
| completed_on | date |  |
| updated_by | uuid | → employees |

Unique within a school: academic_year_id, section_id, unit_id.

### syllabus_units

| Column | Type | Notes |
|---|---|---|
| class_subject_id | uuid | → class_subjects, required |
| title | varchar(200) | required |
| term | varchar(40) | required |
| position | integer | required |
| planned_periods | integer | required |
| weight | numeric(6, 2) |  |
| outcomes | text | required |

### teaching_assignments

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| section_id | uuid | → sections, required |
| subject_id | uuid | → subjects, required |
| employee_id | uuid | → employees, required |

Unique within a school: academic_year_id, section_id, subject_id, employee_id.


## Admissions

### application_events

| Column | Type | Notes |
|---|---|---|
| application_id | uuid | → applications, required |
| from_status | varchar(32) | required |
| to_status | varchar(32) | required |
| note | varchar(400) | required |
| actor | varchar(160) | required |

### applications

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| academic_year_id | uuid | → academic_years, required |
| class_id | uuid | → classes, required |
| enquiry_id | uuid | → enquiries |
| child_name | varchar(160) | required |
| gender | varchar(32) | required |
| date_of_birth | date | required |
| guardian_name | varchar(160) | required |
| guardian_relation | varchar(32) | required |
| phone | varchar(20) | required |
| email | varchar(254) |  |
| address | varchar(300) | required |
| city | varchar(80) | required |
| previous_school | varchar(200) | required |
| previous_class | varchar(40) | required |
| is_rte | boolean | required |
| status | varchar(32) | required |
| assessment_score | numeric(5, 2) |  |
| fee_paise | bigint | required |
| fee_reference | varchar(80) | required |
| fee_paid | boolean | required |
| decision_note | varchar(400) | required |
| decided_by | uuid | → users |
| decided_at | timestamp with time zone |  |
| student_id | uuid | → students |
| tracking_hash | varchar(64) |  |

Unique within a school: number.

### enquiries

| Column | Type | Notes |
|---|---|---|
| child_name | varchar(160) | required |
| class_id | uuid | → classes |
| guardian_name | varchar(160) | required |
| phone | varchar(20) | required |
| email | varchar(254) |  |
| source | varchar(32) | required |
| stage | varchar(32) | required |
| assigned_to | uuid | → employees |
| follow_up_on | date |  |
| notes | text | required |


## Attendance

### attendance_corrections

| Column | Type | Notes |
|---|---|---|
| record_id | uuid | → attendance_records, required |
| old_status | varchar(32) | required |
| new_status | varchar(32) | required |
| reason | varchar(300) | required |
| status | varchar(32) | required |
| requested_by | uuid | → users |
| decided_by | uuid | → users |
| decided_at | timestamp with time zone |  |

### attendance_records

| Column | Type | Notes |
|---|---|---|
| session_id | uuid | → attendance_sessions, required |
| student_id | uuid | → students, required |
| date | date | required |
| is_daily | boolean | required |
| status | varchar(32) | required |
| minutes_late | integer | required |
| note | varchar(160) | required |

Unique within a school: session_id, student_id.

### attendance_sessions

One roll call: a section on a date, for the whole day or for one period.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| section_id | uuid | → sections, required |
| date | date | required |
| period_id | uuid | → periods |
| subject_id | uuid | → subjects |
| marked_by | uuid | → users |
| marked_at | timestamp with time zone | required |
| is_locked | boolean | required |

### staff_attendance

| Column | Type | Notes |
|---|---|---|
| employee_id | uuid | → employees, required |
| date | date | required |
| status | varchar(32) | required |
| check_in | time without time zone |  |
| check_out | time without time zone |  |
| source | varchar(32) | required |
| note | varchar(160) | required |

Unique within a school: employee_id, date.

### student_leaves

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| from_date | date | required |
| to_date | date | required |
| reason | varchar(400) | required |
| status | varchar(32) | required |
| requested_by | uuid | → users |
| decided_by | uuid | → users |
| decided_at | timestamp with time zone |  |
| decision_note | varchar(300) | required |


## Canteen

### canteen_items

| Column | Type | Notes |
|---|---|---|
| name | varchar(100) | required |
| kind | varchar(32) | required |
| price_paise | bigint | required |
| is_vegetarian | boolean | required |
| allergens | varchar(160) | required |
| stock_item_id | uuid | → items |
| stock_per_sale | numeric(8, 2) | required |
| is_available | boolean | required |

Unique within a school: name.

### canteen_menus

| Column | Type | Notes |
|---|---|---|
| weekday | integer | required |
| meal | varchar(32) | required |
| items | varchar(300) | required |

Unique within a school: weekday, meal.

### canteen_sales

Prepaid balance movements. A top-up is positive, a purchase negative.

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students |
| item_id | uuid | → canteen_items |
| kind | varchar(32) | required |
| quantity | integer | required |
| amount_paise | bigint | required |
| paid_by | varchar(32) | required |
| sold_on | date | required |
| recorded_by | uuid | → users |

### meal_plans

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |
| description | varchar(240) | required |
| monthly_paise | bigint | required |
| is_active | boolean | required |

Unique within a school: name.

### meal_subscriptions

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| plan_id | uuid | → meal_plans, required |
| starts_on | date | required |
| ends_on | date |  |
| dietary_note | varchar(200) | required |


## Communication

### announcements

| Column | Type | Notes |
|---|---|---|
| title | varchar(200) | required |
| body | text | required |
| category | varchar(32) | required |
| audience | jsonb | required |
| channels | jsonb | required |
| status | varchar(32) | required |
| publish_at | timestamp with time zone |  |
| published_at | timestamp with time zone |  |
| author_id | uuid | → users |
| approved_by | uuid | → users |
| review_note | varchar(300) | required |
| recipients | integer | required |

### complaint_updates

| Column | Type | Notes |
|---|---|---|
| complaint_id | uuid | → complaints, required |
| author_name | varchar(160) | required |
| body | text | required |
| is_internal | boolean | required |

### complaints

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| category | varchar(32) | required |
| subject | varchar(200) | required |
| body | text | required |
| raised_by | uuid | → users |
| raised_by_name | varchar(160) | required |
| student_id | uuid | → students |
| assigned_to | uuid | → employees |
| due_on | date |  |
| status | varchar(32) | required |
| resolution | text | required |
| escalated_at | timestamp with time zone |  |

Unique within a school: number.

### conversations

A thread between a family and a member of staff about one child.

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| guardian_id | uuid | → guardians, required |
| employee_id | uuid | → employees, required |
| subject | varchar(160) | required |
| last_message_at | timestamp with time zone |  |
| guardian_read_at | timestamp with time zone |  |
| employee_read_at | timestamp with time zone |  |

Unique within a school: student_id, guardian_id, employee_id.

### deliveries

One message on one channel. Written in the same transaction as the event that caused it.

| Column | Type | Notes |
|---|---|---|
| notification_id | uuid | → notifications |
| channel | varchar(32) | required |
| recipient | varchar(254) | required |
| subject | varchar(200) | required |
| body | text | required |
| status | varchar(32) | required |
| provider | varchar(30) | required |
| attempts | integer | required |
| next_attempt_at | timestamp with time zone |  |
| sent_at | timestamp with time zone |  |
| error | varchar(300) | required |

### meeting_days

A parent-teacher meeting. Slots are created for each teacher and booked by families.

| Column | Type | Notes |
|---|---|---|
| title | varchar(160) | required |
| held_on | date | required |
| venue | varchar(160) | required |
| class_ids | jsonb | required |
| is_open | boolean | required |

### meeting_slots

| Column | Type | Notes |
|---|---|---|
| meeting_id | uuid | → meeting_days, required |
| employee_id | uuid | → employees, required |
| starts_at | timestamp with time zone | required |
| minutes | integer | required |
| student_id | uuid | → students |
| guardian_id | uuid | → guardians |
| booked_at | timestamp with time zone |  |
| summary | varchar(600) | required |

Unique within a school: employee_id, starts_at.

### messages

| Column | Type | Notes |
|---|---|---|
| conversation_id | uuid | → conversations, required |
| author_id | uuid | → users |
| author_name | varchar(160) | required |
| from_staff | boolean | required |
| body | text | required |

### notification_preferences

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | → users, required |
| kind | varchar(40) | required |
| channels | jsonb | required |

Unique within a school: user_id, kind.

### notifications

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | → users, required |
| student_id | uuid | → students |
| kind | varchar(40) | required |
| title | varchar(200) | required |
| body | varchar(1000) | required |
| link | varchar(200) | required |
| announcement_id | uuid | → announcements |
| read_at | timestamp with time zone |  |


## Documents

### certificates

An issued certificate. The data is frozen at issue; corrections revoke it and issue a new one.

| Column | Type | Notes |
|---|---|---|
| kind | varchar(32) | required |
| number | varchar(30) | required |
| student_id | uuid | → students |
| employee_id | uuid | → employees |
| issued_on | date | required |
| data | jsonb | required |
| verify_code | varchar(24) | required |
| status | varchar(32) | required |
| revoke_reason | varchar(240) | required |
| issued_by | uuid | → users |

Unique within a school: number; verify_code.


## Events

### achievements

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| title | varchar(200) | required |
| category | varchar(32) | required |
| level | varchar(32) | required |
| awarded_on | date | required |
| event_id | uuid | → school_events |
| details | varchar(300) | required |

### event_registrations

| Column | Type | Notes |
|---|---|---|
| event_id | uuid | → school_events, required |
| student_id | uuid | → students, required |
| status | varchar(32) | required |
| consent_by | uuid | → guardians |
| position | varchar(60) | required |

Unique within a school: event_id, student_id.

### school_events

| Column | Type | Notes |
|---|---|---|
| title | varchar(160) | required |
| kind | varchar(32) | required |
| description | text | required |
| venue | varchar(160) | required |
| starts_at | timestamp with time zone | required |
| ends_at | timestamp with time zone | required |
| coordinator_id | uuid | → employees |
| capacity | integer |  |
| needs_consent | boolean | required |
| registration_open | boolean | required |
| status | varchar(32) | required |


## Exams

### co_scholastic_grades

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| term | varchar(40) | required |
| student_id | uuid | → students, required |
| area | varchar(80) | required |
| grade | varchar(6) | required |
| entered_by | uuid | → users |

Unique within a school: academic_year_id, term, student_id, area.

### exam_papers

One subject for one class. The marks split is copied in, so later policy changes don't alter it.

| Column | Type | Notes |
|---|---|---|
| exam_id | uuid | → exams, required |
| class_id | uuid | → classes, required |
| subject_id | uuid | → subjects, required |
| components | jsonb | required |
| max_marks | numeric(7, 2) | required |
| date | date |  |
| starts_at | time without time zone |  |
| minutes | integer | required |
| room_id | uuid | → rooms |

Unique within a school: exam_id, class_id, subject_id.

### exam_results

| Column | Type | Notes |
|---|---|---|
| exam_id | uuid | → exams, required |
| student_id | uuid | → students, required |
| class_id | uuid | → classes, required |
| section_id | uuid | → sections, required |
| total | numeric(7, 2) | required |
| max_marks | numeric(7, 2) | required |
| percent | numeric(6, 2) | required |
| grade | varchar(12) | required |
| outcome | varchar(32) | required |
| section_rank | integer |  |
| subjects | jsonb | required |
| remarks | varchar(400) | required |

Unique within a school: exam_id, student_id.

### exams

draft -> scheduled -> marks_entry -> review -> approved -> published. See exams/service.py.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| name | varchar(120) | required |
| kind | varchar(32) | required |
| weight | numeric(6, 2) | required |
| starts_on | date |  |
| ends_on | date |  |
| status | varchar(32) | required |
| instructions | varchar(1000) | required |
| approved_by | uuid | → users |
| approved_at | timestamp with time zone |  |
| published_at | timestamp with time zone |  |

Unique within a school: academic_year_id, name.

### mark_entries

| Column | Type | Notes |
|---|---|---|
| paper_id | uuid | → exam_papers, required |
| student_id | uuid | → students, required |
| section_id | uuid | → sections, required |
| marks | jsonb | required |
| total | numeric(7, 2) |  |
| state | varchar(32) | required |
| entered_by | uuid | → users |

Unique within a school: paper_id, student_id.

### paper_sections

Marks-entry progress for one section's copy of a paper.

| Column | Type | Notes |
|---|---|---|
| paper_id | uuid | → exam_papers, required |
| section_id | uuid | → sections, required |
| evaluator_id | uuid | → employees |
| status | varchar(32) | required |
| submitted_at | timestamp with time zone |  |
| verified_by | uuid | → users |
| remarks | varchar(300) | required |

Unique within a school: paper_id, section_id.

### report_cards

The year's combined result as published to the family.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| student_id | uuid | → students, required |
| section_id | uuid | → sections, required |
| data | jsonb | required |
| percent | numeric(6, 2) | required |
| grade | varchar(12) | required |
| outcome | varchar(32) | required |
| teacher_remark | varchar(400) | required |
| is_published | boolean | required |
| published_at | timestamp with time zone |  |

Unique within a school: academic_year_id, student_id.

### revaluations

| Column | Type | Notes |
|---|---|---|
| paper_id | uuid | → exam_papers, required |
| student_id | uuid | → students, required |
| reason | varchar(400) | required |
| status | varchar(32) | required |
| old_total | numeric(7, 2) |  |
| new_total | numeric(7, 2) |  |
| response | varchar(400) | required |
| requested_by | uuid | → users |
| handled_by | uuid | → users |


## Fees

### bank_lines

A line from an uploaded bank statement, matched to a payment during reconciliation.

| Column | Type | Notes |
|---|---|---|
| posted_on | date | required |
| description | varchar(300) | required |
| reference | varchar(80) | required |
| amount_paise | bigint | required |
| payment_id | uuid | → payments |
| status | varchar(32) | required |
| fingerprint | varchar(64) | required |

Unique within a school: fingerprint.

### concession_types

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |
| kind | varchar(32) | required |
| method | varchar(32) | required |
| percent | integer | required |
| amount_paise | bigint | required |
| head_ids | jsonb | required |
| is_active | boolean | required |

Unique within a school: name.

### expense_categories

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |

Unique within a school: name.

### expenses

| Column | Type | Notes |
|---|---|---|
| spent_on | date | required |
| category_id | uuid | → expense_categories, required |
| payee | varchar(160) | required |
| description | varchar(300) | required |
| amount_paise | bigint | required |
| mode | varchar(32) | required |
| reference | varchar(80) | required |
| status | varchar(32) | required |
| recorded_by | uuid | → users |
| approved_by | uuid | → users |

### fee_heads

| Column | Type | Notes |
|---|---|---|
| code | varchar(20) | required |
| name | varchar(80) | required |
| category | varchar(32) | required |
| is_refundable | boolean | required |
| is_active | boolean | required |

Unique within a school: code.

### fee_instalments

| Column | Type | Notes |
|---|---|---|
| structure_id | uuid | → fee_structures, required |
| name | varchar(60) | required |
| due_on | date | required |
| position | integer | required |

Unique within a school: structure_id, name.

### fee_invoice_lines

| Column | Type | Notes |
|---|---|---|
| invoice_id | uuid | → fee_invoices, required |
| head_id | uuid | → fee_heads, required |
| description | varchar(120) | required |
| amount_paise | bigint | required |
| concession_paise | bigint | required |

### fee_invoices

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| academic_year_id | uuid | → academic_years, required |
| student_id | uuid | → students, required |
| instalment_id | uuid | → fee_instalments |
| title | varchar(120) | required |
| issued_on | date | required |
| due_on | date | required |
| gross_paise | bigint | required |
| concession_paise | bigint | required |
| late_fee_paise | bigint | required |
| total_paise | bigint | required |
| paid_paise | bigint | required |
| status | varchar(32) | required |
| cancel_reason | varchar(240) | required |

Unique within a school: number.

Checked: `paid_paise >= 0 AND paid_paise <= total_paise`.

### fee_ledger

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| academic_year_id | uuid | → academic_years, required |
| kind | varchar(32) | required |
| debit_paise | bigint | required |
| credit_paise | bigint | required |
| entry_on | date | required |
| description | varchar(200) | required |
| source_id | uuid |  |
| created_by | uuid | → users |

Checked: `debit_paise >= 0 AND credit_paise >= 0`.

### fee_structure_items

| Column | Type | Notes |
|---|---|---|
| instalment_id | uuid | → fee_instalments, required |
| head_id | uuid | → fee_heads, required |
| amount_paise | bigint | required |

Unique within a school: instalment_id, head_id.

### fee_structures

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| name | varchar(120) | required |
| class_ids | jsonb | required |
| status | varchar(32) | required |

Unique within a school: academic_year_id, name.

### payment_allocations

| Column | Type | Notes |
|---|---|---|
| payment_id | uuid | → payments, required |
| invoice_id | uuid | → fee_invoices, required |
| amount_paise | bigint | required |

### payment_events

Provider callbacks, stored once each so a repeated webhook cannot credit a student twice.

| Column | Type | Notes |
|---|---|---|
| provider | varchar(30) | required |
| event_id | varchar(120) | required |
| order_id | uuid | → payment_orders |
| kind | varchar(60) | required |
| payload | jsonb | required |

Unique within a school: provider, event_id.

### payment_orders

An online payment attempt. It only becomes a payment after the provider's signature is verified.

| Column | Type | Notes |
|---|---|---|
| provider | varchar(30) | required |
| provider_order_id | varchar(80) | required |
| student_id | uuid | → students, required |
| invoice_ids | jsonb | required |
| amount_paise | bigint | required |
| status | varchar(32) | required |
| is_simulated | boolean | required |
| created_by | uuid | → users |

Unique within a school: provider_order_id.

### payments

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| academic_year_id | uuid | → academic_years, required |
| amount_paise | bigint | required |
| refunded_paise | bigint | required |
| mode | varchar(32) | required |
| reference | varchar(80) | required |
| received_on | date | required |
| received_by | uuid | → users |
| status | varchar(32) | required |
| is_simulated | boolean | required |
| order_id | uuid | → payment_orders |
| idempotency_key | varchar(80) |  |
| note | varchar(240) | required |

Unique within a school: idempotency_key.

Checked: `amount_paise > 0`; `refunded_paise >= 0 AND refunded_paise <= amount_paise`.

### receipts

The receipt as issued. The snapshot is never edited, even if the invoice later changes.

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| payment_id | uuid | → payments, required |
| student_id | uuid | → students, required |
| snapshot | jsonb | required |

Unique within a school: number; payment_id.

### refunds

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| payment_id | uuid | → payments, required |
| student_id | uuid | → students, required |
| amount_paise | bigint | required |
| reason | varchar(300) | required |
| status | varchar(32) | required |
| mode | varchar(32) | required |
| reference | varchar(80) | required |
| requested_by | uuid | → users |
| decided_by | uuid | → users |
| decided_at | timestamp with time zone |  |

Unique within a school: number.

Checked: `amount_paise > 0`.

### student_concessions

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| student_id | uuid | → students, required |
| concession_type_id | uuid | → concession_types, required |
| reason | varchar(300) | required |
| status | varchar(32) | required |
| requested_by | uuid | → users |
| decided_by | uuid | → users |
| decided_at | timestamp with time zone |  |

Unique within a school: academic_year_id, student_id, concession_type_id.


## Front office

### appointments

| Column | Type | Notes |
|---|---|---|
| visitor_name | varchar(160) | required |
| phone | varchar(20) | required |
| employee_id | uuid | → employees |
| purpose | varchar(240) | required |
| starts_at | timestamp with time zone | required |
| status | varchar(32) | required |

### call_logs

| Column | Type | Notes |
|---|---|---|
| caller | varchar(160) | required |
| phone | varchar(20) | required |
| direction | varchar(32) | required |
| subject | varchar(200) | required |
| notes | text | required |
| called_at | timestamp with time zone | required |
| follow_up_at | timestamp with time zone |  |
| is_closed | boolean | required |

### gate_passes

Permission for a student to leave early. The person collecting must be an approved guardian or be named explicitly.

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| student_id | uuid | → students, required |
| reason | varchar(240) | required |
| collected_by | varchar(160) | required |
| relation | varchar(60) | required |
| phone | varchar(20) | required |
| status | varchar(32) | required |
| issued_by | uuid | → users |
| left_at | timestamp with time zone |  |

Unique within a school: number.

### parcels

| Column | Type | Notes |
|---|---|---|
| direction | varchar(32) | required |
| party | varchar(160) | required |
| courier | varchar(80) | required |
| tracking_no | varchar(60) | required |
| recipient | varchar(160) | required |
| handled_at | timestamp with time zone | required |
| collected_at | timestamp with time zone |  |

### visitors

| Column | Type | Notes |
|---|---|---|
| full_name | varchar(160) | required |
| phone | varchar(20) | required |
| purpose | varchar(32) | required |
| meeting | varchar(160) | required |
| student_id | uuid | → students |
| badge_no | varchar(20) | required |
| vehicle_no | varchar(20) | required |
| arrived_at | timestamp with time zone | required |
| left_at | timestamp with time zone |  |


## Hostel

### hostel_allocations

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| bed_id | uuid | → hostel_beds, required |
| started_on | date | required |
| ended_on | date |  |
| note | varchar(200) | required |

### hostel_attendance

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| hostel_id | uuid | → hostels, required |
| date | date | required |
| status | varchar(32) | required |
| marked_by | uuid | → users |

Unique within a school: student_id, date.

### hostel_beds

| Column | Type | Notes |
|---|---|---|
| room_id | uuid | → hostel_rooms, required |
| name | varchar(20) | required |
| is_usable | boolean | required |

Unique within a school: room_id, name.

### hostel_leaves

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| leaves_at | timestamp with time zone | required |
| returns_at | timestamp with time zone | required |
| destination | varchar(200) | required |
| escort | varchar(160) | required |
| status | varchar(32) | required |
| decided_by | uuid | → users |

### hostel_rooms

| Column | Type | Notes |
|---|---|---|
| hostel_id | uuid | → hostels, required |
| name | varchar(30) | required |
| floor | integer | required |

Unique within a school: hostel_id, name.

### hostel_visitors

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| visitor_name | varchar(160) | required |
| relation | varchar(60) | required |
| phone | varchar(20) | required |
| arrived_at | timestamp with time zone | required |
| left_at | timestamp with time zone |  |

### hostels

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |
| kind | varchar(32) | required |
| warden_id | uuid | → employees |
| monthly_fee_paise | bigint | required |

Unique within a school: name.

### mess_menus

| Column | Type | Notes |
|---|---|---|
| hostel_id | uuid | → hostels, required |
| weekday | integer | required |
| meal | varchar(32) | required |
| items | varchar(300) | required |

Unique within a school: hostel_id, weekday, meal.


## Hr

### leave_requests

| Column | Type | Notes |
|---|---|---|
| employee_id | uuid | → employees, required |
| leave_type_id | uuid | → leave_types, required |
| from_date | date | required |
| to_date | date | required |
| is_half_day | boolean | required |
| days | numeric(5, 1) | required |
| reason | varchar(400) | required |
| status | varchar(32) | required |
| decided_by | uuid | → users |
| decided_at | timestamp with time zone |  |
| decision_note | varchar(300) | required |

### leave_types

| Column | Type | Notes |
|---|---|---|
| code | varchar(10) | required |
| name | varchar(60) | required |
| days_per_year | numeric(5, 1) | required |
| is_paid | boolean | required |
| is_active | boolean | required |

Unique within a school: code.

### payroll_runs

| Column | Type | Notes |
|---|---|---|
| month | date | required |
| status | varchar(32) | required |
| gross_paise | bigint | required |
| deduction_paise | bigint | required |
| net_paise | bigint | required |
| processed_by | uuid | → users |
| approved_by | uuid | → users |
| approved_at | timestamp with time zone |  |
| paid_on | date |  |

Unique within a school: month.

### payslip_lines

| Column | Type | Notes |
|---|---|---|
| payslip_id | uuid | → payslips, required |
| name | varchar(80) | required |
| kind | varchar(32) | required |
| amount_paise | bigint | required |
| position | integer | required |

### payslips

| Column | Type | Notes |
|---|---|---|
| run_id | uuid | → payroll_runs, required |
| employee_id | uuid | → employees, required |
| days_in_month | integer | required |
| unpaid_days | numeric(5, 1) | required |
| gross_paise | bigint | required |
| deduction_paise | bigint | required |
| net_paise | bigint | required |

Unique within a school: run_id, employee_id.

### salary_components

Statutory deductions are set up by the school with its own rates. Satrika does not claim to know the current PF, ESI or professional-tax rules.

| Column | Type | Notes |
|---|---|---|
| code | varchar(20) | required |
| name | varchar(80) | required |
| kind | varchar(32) | required |
| method | varchar(32) | required |
| is_basic | boolean | required |
| is_prorated | boolean | required |
| position | integer | required |
| is_active | boolean | required |

Unique within a school: code.

### salary_lines

| Column | Type | Notes |
|---|---|---|
| structure_id | uuid | → salary_structures, required |
| component_id | uuid | → salary_components, required |
| amount_paise | bigint | required |
| percent | numeric(6, 3) | required |

Unique within a school: structure_id, component_id.

### salary_structures

| Column | Type | Notes |
|---|---|---|
| employee_id | uuid | → employees, required |
| effective_from | date | required |
| note | varchar(200) | required |


## Identity

### audit_logs

Append-only: the application's database role has no UPDATE or DELETE on this table.

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | → users |
| actor | varchar(160) | required |
| action | varchar(60) | required |
| entity | varchar(60) | required |
| entity_id | uuid |  |
| summary | varchar(300) | required |
| changes | jsonb | required |
| ip | varchar(64) | required |

### auth_sessions (shared by the platform)

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | → users, required |
| membership_id | uuid | → memberships |
| refresh_hash | varchar(64) | required |
| previous_hash | varchar(64) |  |
| rotated_at | timestamp with time zone |  |
| last_used_at | timestamp with time zone |  |
| expires_at | timestamp with time zone | required |
| revoked_at | timestamp with time zone |  |
| revoke_reason | varchar(40) |  |
| user_agent | varchar(300) | required |
| ip | varchar(64) | required |

### auth_tokens (shared by the platform)

Single-use links for email verification, password reset and invitations. Only the hash is stored.

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | → users, required |
| membership_id | uuid | → memberships |
| kind | varchar(32) | required |
| token_hash | varchar(64) | required |
| expires_at | timestamp with time zone | required |
| used_at | timestamp with time zone |  |

Unique: token_hash.

### consent_records

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| guardian_id | uuid | → guardians |
| purpose | varchar(32) | required |
| notice_version | varchar(20) | required |
| given | boolean | required |
| method | varchar(32) | required |
| recorded_on | timestamp with time zone | required |
| withdrawn_at | timestamp with time zone |  |

### data_requests

| Column | Type | Notes |
|---|---|---|
| kind | varchar(32) | required |
| student_id | uuid | → students |
| requested_by | uuid | → users |
| requester_name | varchar(160) | required |
| details | text | required |
| status | varchar(32) | required |
| due_on | timestamp with time zone | required |
| response | text |  |
| closed_at | timestamp with time zone |  |

### membership_roles

| Column | Type | Notes |
|---|---|---|
| membership_id | uuid | → memberships, required |
| role_id | uuid | → roles, required |

Unique within a school: membership_id, role_id.

### memberships

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | → users, required |
| status | varchar(32) | required |

Unique within a school: user_id.

### role_permissions

| Column | Type | Notes |
|---|---|---|
| role_id | uuid | → roles, required |
| permission | varchar(60) | required |

Unique within a school: role_id, permission.

### roles

| Column | Type | Notes |
|---|---|---|
| code | varchar(60) | required |
| name | varchar(80) | required |
| description | varchar(240) | required |
| portal | varchar(30) | required |
| scope | varchar(32) | required |
| is_system | boolean | required |

Unique within a school: code.

### users (shared by the platform)

One person's sign-in. The same person can belong to several schools through memberships.

| Column | Type | Notes |
|---|---|---|
| full_name | varchar(160) | required |
| email | varchar(254) |  |
| username | varchar(120) |  |
| phone | varchar(20) |  |
| password_hash | varchar(200) |  |
| platform_role | varchar(32) |  |
| status | varchar(32) | required |
| email_verified_at | timestamp with time zone |  |
| must_change_password | boolean | required |
| last_login_at | timestamp with time zone |  |
| locale | varchar(10) | required |

Unique: username.


## Inventory

### asset_services

| Column | Type | Notes |
|---|---|---|
| asset_id | uuid | → assets, required |
| serviced_on | date | required |
| details | varchar(300) | required |
| cost_paise | bigint | required |
| next_due_on | date |  |
| completed_at | timestamp with time zone |  |

### assets

| Column | Type | Notes |
|---|---|---|
| tag | varchar(30) | required |
| name | varchar(160) | required |
| category_id | uuid | → item_categories |
| room_id | uuid | → rooms |
| serial_no | varchar(80) | required |
| purchased_on | date |  |
| cost_paise | bigint | required |
| warranty_until | date |  |
| custodian_id | uuid | → employees |
| status | varchar(32) | required |

Unique within a school: tag.

### item_categories

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |

Unique within a school: name.

### items

``on_hand`` changes only through stock movements, never by editing the item.

| Column | Type | Notes |
|---|---|---|
| code | varchar(30) | required |
| name | varchar(160) | required |
| category_id | uuid | → item_categories |
| unit | varchar(32) | required |
| on_hand | numeric(12, 2) | required |
| reorder_level | numeric(12, 2) | required |
| is_active | boolean | required |

Unique within a school: code.

Checked: `on_hand >= 0`.

### purchase_order_lines

| Column | Type | Notes |
|---|---|---|
| order_id | uuid | → purchase_orders, required |
| item_id | uuid | → items, required |
| quantity | numeric(12, 2) | required |
| received | numeric(12, 2) | required |
| unit_paise | bigint | required |

Unique within a school: order_id, item_id.

Checked: `received >= 0 AND received <= quantity`.

### purchase_orders

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| supplier_id | uuid | → suppliers, required |
| ordered_on | date | required |
| expected_on | date |  |
| status | varchar(32) | required |
| total_paise | bigint | required |
| note | varchar(300) | required |

Unique within a school: number.

### purchase_requests

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| item_id | uuid | → items, required |
| quantity | numeric(12, 2) | required |
| needed_by | date |  |
| reason | varchar(300) | required |
| status | varchar(32) | required |
| requested_by | uuid | → users |
| decided_by | uuid | → users |

Unique within a school: number.

### stock_movements

| Column | Type | Notes |
|---|---|---|
| item_id | uuid | → items, required |
| kind | varchar(32) | required |
| quantity | numeric(12, 2) | required |
| balance | numeric(12, 2) | required |
| moved_on | date | required |
| issued_to | varchar(160) | required |
| note | varchar(240) | required |
| order_id | uuid | → purchase_orders |
| created_by | uuid | → users |

### suppliers

| Column | Type | Notes |
|---|---|---|
| name | varchar(160) | required |
| contact_person | varchar(120) | required |
| phone | varchar(20) | required |
| email | varchar(254) |  |
| address | varchar(300) | required |
| gstin | varchar(20) |  |
| is_active | boolean | required |

Unique within a school: name.


## Library

### book_categories

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |

Unique within a school: name.

### book_copies

| Column | Type | Notes |
|---|---|---|
| book_id | uuid | → books, required |
| accession_no | varchar(30) | required |
| status | varchar(32) | required |
| price_paise | bigint | required |
| acquired_on | date |  |

Unique within a school: accession_no.

### books

| Column | Type | Notes |
|---|---|---|
| title | varchar(240) | required |
| author | varchar(200) | required |
| isbn | varchar(20) |  |
| publisher | varchar(160) | required |
| edition | varchar(40) | required |
| language | varchar(40) | required |
| category_id | uuid | → book_categories |
| shelf | varchar(40) | required |
| description | text | required |

### library_loans

| Column | Type | Notes |
|---|---|---|
| copy_id | uuid | → book_copies, required |
| student_id | uuid | → students |
| employee_id | uuid | → employees |
| issued_on | date | required |
| due_on | date | required |
| returned_on | date |  |
| renewals | integer | required |
| fine_paise | bigint | required |
| fine_paid | boolean | required |
| condition_note | varchar(200) | required |
| issued_by | uuid | → users |

### library_reservations

| Column | Type | Notes |
|---|---|---|
| book_id | uuid | → books, required |
| student_id | uuid | → students |
| employee_id | uuid | → employees |
| status | varchar(32) | required |
| copy_id | uuid | → book_copies |
| ready_until | date |  |
| notified_at | timestamp with time zone |  |


## Lms

### assignments

Homework and assignments. Homework may belong to a section without a course.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| kind | varchar(32) | required |
| course_id | uuid | → courses |
| section_ids | jsonb | required |
| subject_id | uuid | → subjects |
| teacher_id | uuid | → employees |
| title | varchar(200) | required |
| instructions | text | required |
| max_marks | numeric(7, 2) | required |
| due_at | timestamp with time zone |  |
| allow_late | boolean | required |
| late_penalty_percent | integer | required |
| allow_resubmission | boolean | required |
| status | varchar(32) | required |
| published_at | timestamp with time zone |  |
| deleted_at | timestamp with time zone |  |

### course_enrolments

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| student_id | uuid | → students, required |
| status | varchar(32) | required |
| completed_at | timestamp with time zone |  |
| last_seen_at | timestamp with time zone |  |

Unique within a school: course_id, student_id.

### course_units

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| title | varchar(160) | required |
| position | integer | required |

### courses

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| title | varchar(160) | required |
| summary | text | required |
| category | varchar(32) | required |
| subject_id | uuid | → subjects |
| class_id | uuid | → classes |
| teacher_id | uuid | → employees |
| status | varchar(32) | required |
| audience | varchar(32) | required |
| section_ids | jsonb | required |
| drop_lowest_note | varchar(200) | required |
| deleted_at | timestamp with time zone |  |

### discussion_posts

| Column | Type | Notes |
|---|---|---|
| discussion_id | uuid | → discussions, required |
| author_id | uuid | → users |
| author_name | varchar(160) | required |
| author_is_staff | boolean | required |
| body | text | required |
| is_answer | boolean | required |
| is_hidden | boolean | required |

### discussions

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| lesson_id | uuid | → lessons |
| kind | varchar(32) | required |
| title | varchar(200) | required |
| body | text | required |
| author_id | uuid | → users |
| author_name | varchar(160) | required |
| author_is_staff | boolean | required |
| status | varchar(32) | required |
| is_pinned | boolean | required |
| is_hidden | boolean | required |
| replies | integer | required |
| last_post_at | timestamp with time zone |  |

### grade_categories

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| name | varchar(80) | required |
| weight | numeric(6, 2) | required |
| drop_lowest | integer | required |
| position | integer | required |

Unique within a school: course_id, name.

### grade_items

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| category_id | uuid | → grade_categories, required |
| title | varchar(200) | required |
| source | varchar(32) | required |
| source_id | uuid |  |
| max_marks | numeric(7, 2) | required |
| never_drop | boolean | required |

### grades

| Column | Type | Notes |
|---|---|---|
| item_id | uuid | → grade_items, required |
| student_id | uuid | → students, required |
| marks | numeric(7, 2) |  |
| is_excused | boolean | required |
| feedback | varchar(600) | required |

Unique within a school: item_id, student_id.

### lesson_progress

| Column | Type | Notes |
|---|---|---|
| lesson_id | uuid | → lessons, required |
| student_id | uuid | → students, required |
| opened_at | timestamp with time zone | required |
| completed_at | timestamp with time zone |  |

Unique within a school: lesson_id, student_id.

### lessons

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| unit_id | uuid | → course_units, required |
| title | varchar(200) | required |
| kind | varchar(32) | required |
| body | text | required |
| url | varchar(500) | required |
| file_id | uuid | → files |
| minutes | integer | required |
| position | integer | required |
| prerequisite_id | uuid | → lessons |
| is_published | boolean | required |

### question_banks

| Column | Type | Notes |
|---|---|---|
| name | varchar(160) | required |
| subject_id | uuid | → subjects |
| class_id | uuid | → classes |
| description | varchar(300) | required |

### questions

``options`` is what students see. ``answer`` never leaves the server while an attempt is open.

| Column | Type | Notes |
|---|---|---|
| bank_id | uuid | → question_banks, required |
| kind | varchar(32) | required |
| prompt | text | required |
| options | jsonb | required |
| answer | jsonb | required |
| marks | numeric(7, 2) | required |
| difficulty | varchar(32) | required |
| topic | varchar(120) | required |
| explanation | text | required |
| deleted_at | timestamp with time zone |  |

### quiz_answers

| Column | Type | Notes |
|---|---|---|
| attempt_id | uuid | → quiz_attempts, required |
| question_id | uuid | → questions, required |
| response | jsonb | required |
| saved_at | timestamp with time zone | required |
| marks | numeric(7, 2) |  |
| is_correct | boolean |  |
| feedback | varchar(600) | required |

Unique within a school: attempt_id, question_id.

### quiz_attempts

| Column | Type | Notes |
|---|---|---|
| quiz_id | uuid | → quizzes, required |
| student_id | uuid | → students, required |
| number | integer | required |
| started_at | timestamp with time zone | required |
| deadline_at | timestamp with time zone |  |
| submitted_at | timestamp with time zone |  |
| status | varchar(32) | required |
| auto_submitted | boolean | required |
| layout | jsonb | required |
| score | numeric(7, 2) |  |
| max_marks | numeric(7, 2) | required |

Unique within a school: quiz_id, student_id, number.

### quiz_questions

| Column | Type | Notes |
|---|---|---|
| quiz_id | uuid | → quizzes, required |
| question_id | uuid | → questions, required |
| marks | numeric(7, 2) | required |
| position | integer | required |

Unique within a school: quiz_id, question_id.

### quizzes

A quiz or an online examination.

| Column | Type | Notes |
|---|---|---|
| course_id | uuid | → courses, required |
| title | varchar(200) | required |
| kind | varchar(32) | required |
| instructions | text | required |
| opens_at | timestamp with time zone |  |
| closes_at | timestamp with time zone |  |
| minutes | integer |  |
| attempts_allowed | integer | required |
| scoring | varchar(32) | required |
| shuffle_questions | boolean | required |
| shuffle_options | boolean | required |
| negative_percent | integer | required |
| pass_percent | integer | required |
| draw_count | integer |  |
| results | varchar(32) | required |
| results_released | boolean | required |
| status | varchar(32) | required |
| deleted_at | timestamp with time zone |  |

### submissions

Each attempt is its own row, so earlier work and feedback are kept.

| Column | Type | Notes |
|---|---|---|
| assignment_id | uuid | → assignments, required |
| student_id | uuid | → students, required |
| attempt | integer | required |
| body | text | required |
| status | varchar(32) | required |
| submitted_at | timestamp with time zone |  |
| is_late | boolean | required |
| marks | numeric(7, 2) |  |
| penalty | numeric(7, 2) | required |
| feedback | text | required |
| graded_by | uuid | → users |
| graded_at | timestamp with time zone |  |

Unique within a school: assignment_id, student_id, attempt.


## People

### departments

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |
| head_id | uuid | → employees |

Unique within a school: name.

### designations

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |
| is_teaching | boolean | required |

Unique within a school: name.

### employees

Bank account numbers are kept to the last four digits; salaries are paid outside Satrika.

| Column | Type | Notes |
|---|---|---|
| employee_no | varchar(30) | required |
| full_name | varchar(160) | required |
| gender | varchar(32) | required |
| date_of_birth | date |  |
| phone | varchar(20) | required |
| email | varchar(254) |  |
| address | varchar(300) | required |
| emergency_contact | varchar(160) | required |
| department_id | uuid | → departments |
| designation_id | uuid | → designations |
| is_teaching | boolean | required |
| employment_type | varchar(32) | required |
| joined_on | date | required |
| left_on | date |  |
| status | varchar(32) | required |
| qualification | varchar(160) | required |
| experience_years | numeric(4, 1) | required |
| max_periods_per_week | integer | required |
| bank_name | varchar(80) | required |
| bank_last4 | varchar(4) | required |
| photo_file_id | uuid |  |
| user_id | uuid | → users |
| deleted_at | timestamp with time zone |  |

Unique within a school: employee_no.

### employment_events

| Column | Type | Notes |
|---|---|---|
| employee_id | uuid | → employees, required |
| kind | varchar(32) | required |
| happened_on | date | required |
| details | varchar(300) | required |

### enrolments

A student's class for one year. Past rows are never edited, so history survives promotion.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| student_id | uuid | → students, required |
| class_id | uuid | → classes, required |
| section_id | uuid | → sections, required |
| roll_no | integer |  |
| status | varchar(32) | required |
| started_on | date | required |
| ended_on | date |  |

Unique within a school: academic_year_id, student_id.

### guardians

| Column | Type | Notes |
|---|---|---|
| full_name | varchar(160) | required |
| phone | varchar(20) | required |
| alternate_phone | varchar(20) |  |
| email | varchar(254) |  |
| occupation | varchar(80) | required |
| address | varchar(300) | required |
| language | varchar(30) | required |
| user_id | uuid | → users |
| deleted_at | timestamp with time zone |  |

### student_guardians

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| guardian_id | uuid | → guardians, required |
| relation | varchar(32) | required |
| is_primary | boolean | required |
| can_pick_up | boolean | required |
| is_emergency_contact | boolean | required |

Unique within a school: student_id, guardian_id.

### students

Aadhaar numbers are deliberately not stored. PEN and APAAR cover the official identifiers.

| Column | Type | Notes |
|---|---|---|
| admission_no | varchar(30) | required |
| full_name | varchar(160) | required |
| gender | varchar(32) | required |
| date_of_birth | date | required |
| admitted_on | date | required |
| status | varchar(32) | required |
| photo_file_id | uuid |  |
| blood_group | varchar(32) |  |
| email | varchar(254) |  |
| phone | varchar(20) |  |
| address | varchar(300) | required |
| city | varchar(80) | required |
| state | varchar(80) | required |
| pincode | varchar(10) | required |
| nationality | varchar(60) | required |
| mother_tongue | varchar(60) | required |
| previous_school | varchar(200) | required |
| previous_class | varchar(40) | required |
| house | varchar(40) | required |
| pen | varchar(20) |  |
| apaar_id | varchar(20) |  |
| is_rte | boolean | required |
| social_category | varchar(32) |  |
| disability | varchar(120) |  |
| medical_notes | text |  |
| user_id | uuid | → users |
| left_on | date |  |
| leaving_reason | varchar(240) | required |
| deleted_at | timestamp with time zone |  |

Unique within a school: admission_no.


## Platform

### leads (shared by the platform)

Contact and demo requests from the public website.

| Column | Type | Notes |
|---|---|---|
| kind | varchar(32) | required |
| name | varchar(120) | required |
| email | varchar(254) | required |
| phone | varchar(20) |  |
| school | varchar(160) | required |
| students | varchar(40) | required |
| message | text | required |
| status | varchar(32) | required |

### plans (shared by the platform)

| Column | Type | Notes |
|---|---|---|
| code | varchar(40) | required |
| name | varchar(80) | required |
| tagline | varchar(200) | required |
| monthly_paise | bigint | required |
| annual_paise | bigint | required |
| student_limit | integer |  |
| staff_limit | integer |  |
| storage_mb | integer |  |
| features | jsonb | required |
| trial_days | integer | required |
| is_public | boolean | required |
| is_active | boolean | required |
| position | integer | required |

Unique: code.

### platform_notices (shared by the platform)

A message from Satrika to every school, such as planned maintenance.

| Column | Type | Notes |
|---|---|---|
| title | varchar(160) | required |
| body | text | required |
| level | varchar(32) | required |
| starts_at | timestamp with time zone | required |
| ends_at | timestamp with time zone |  |
| is_published | boolean | required |

### platform_settings (shared by the platform)

| Column | Type | Notes |
|---|---|---|
| key | varchar(60) | required |
| value | jsonb | required |

Unique: key.

### saas_invoices

| Column | Type | Notes |
|---|---|---|
| number | varchar(40) | required |
| description | varchar(200) | required |
| amount_paise | bigint | required |
| status | varchar(32) | required |
| issued_on | date | required |
| due_on | date | required |
| period_start | date | required |
| period_end | date | required |
| paid_at | timestamp with time zone |  |

Unique within a school: number.

### saas_payments

| Column | Type | Notes |
|---|---|---|
| invoice_id | uuid | → saas_invoices, required |
| amount_paise | bigint | required |
| method | varchar(32) | required |
| reference | varchar(80) | required |
| is_simulated | boolean | required |

### subscriptions

| Column | Type | Notes |
|---|---|---|
| plan_id | uuid | → plans, required |
| cycle | varchar(32) | required |
| status | varchar(32) | required |
| price_paise | bigint | required |
| period_start | date | required |
| period_end | date | required |
| grace_until | date |  |
| cancel_at_period_end | boolean | required |
| next_plan_id | uuid | → plans |
| next_cycle | varchar(32) |  |
| cancelled_at | timestamp with time zone |  |
| feature_overrides | jsonb | required |

### support_tickets

| Column | Type | Notes |
|---|---|---|
| number | varchar(30) | required |
| subject | varchar(200) | required |
| category | varchar(32) | required |
| priority | varchar(32) | required |
| status | varchar(32) | required |
| opened_by | uuid | → users |
| assigned_to | uuid | → users |
| last_reply_at | timestamp with time zone |  |

### ticket_messages

| Column | Type | Notes |
|---|---|---|
| ticket_id | uuid | → support_tickets, required |
| author_id | uuid | → users |
| author_name | varchar(160) | required |
| from_platform | boolean | required |
| is_internal | boolean | required |
| body | text | required |

### usage_snapshots

| Column | Type | Notes |
|---|---|---|
| day | date | required |
| students | integer | required |
| staff | integer | required |
| active_users | integer | required |
| storage_bytes | bigint | required |

Unique within a school: day.


## Tenancy

### background_jobs

Progress of work done by the worker, such as generating a class's report cards.

| Column | Type | Notes |
|---|---|---|
| kind | varchar(60) | required |
| status | varchar(32) | required |
| total | integer | required |
| done | integer | required |
| params | jsonb | required |
| message | varchar(300) | required |
| file_id | uuid | → files |
| requested_by | uuid | → users |

### campuses

| Column | Type | Notes |
|---|---|---|
| name | varchar(120) | required |
| code | varchar(20) | required |
| address | varchar(300) | required |
| phone | varchar(20) |  |
| is_main | boolean | required |

Unique within a school: code.

### entity_files

Attaches a stored file to any record: a birth certificate to a student, a worksheet to a lesson.

| Column | Type | Notes |
|---|---|---|
| entity | varchar(40) | required |
| entity_id | uuid | required |
| file_id | uuid | → files, required |
| label | varchar(120) | required |
| status | varchar(32) | required |
| verified_by | uuid | → users |
| remarks | varchar(240) | required |

Unique within a school: entity, entity_id, file_id.

### files

| Column | Type | Notes |
|---|---|---|
| key | varchar(200) | required |
| name | varchar(200) | required |
| mime | varchar(120) | required |
| size | bigint | required |
| sha256 | varchar(64) | required |
| kind | varchar(32) | required |
| uploaded_by | uuid | → users |

Unique within a school: key.

### number_sequences

| Column | Type | Notes |
|---|---|---|
| key | varchar(40) | required |
| prefix | varchar(20) | required |
| digits | integer | required |
| next_value | bigint | required |

Unique within a school: key.

### tenants (shared by the platform)

A school, or a trust running several campuses. The unit of data isolation and of billing.

| Column | Type | Notes |
|---|---|---|
| name | varchar(160) | required |
| slug | varchar(60) | required |
| status | varchar(32) | required |
| board_code | varchar(40) |  |
| email | varchar(254) | required |
| phone | varchar(20) |  |
| website | varchar(200) |  |
| address | varchar(300) | required |
| city | varchar(80) | required |
| state | varchar(80) | required |
| pincode | varchar(10) | required |
| principal_name | varchar(160) | required |
| affiliation_no | varchar(40) |  |
| udise_code | varchar(20) |  |
| logo_file_id | uuid |  |
| brand_color | varchar(9) | required |
| settings | jsonb | required |
| onboarding | jsonb | required |
| notes | text |  |

Unique: slug.


## Timetable

### periods

| Column | Type | Notes |
|---|---|---|
| name | varchar(40) | required |
| position | integer | required |
| starts_at | time without time zone | required |
| ends_at | time without time zone | required |
| is_break | boolean | required |

Unique within a school: name; position.

### substitutions

| Column | Type | Notes |
|---|---|---|
| entry_id | uuid | → timetable_entries, required |
| date | date | required |
| absent_employee_id | uuid | → employees |
| substitute_id | uuid | → employees |
| note | varchar(200) | required |

Unique within a school: entry_id, date.

### timetable_entries

The three unique constraints are the clash rules: a section, a teacher and a room can each be in one place at a time.

| Column | Type | Notes |
|---|---|---|
| timetable_id | uuid | → timetables, required |
| section_id | uuid | → sections, required |
| weekday | integer | required |
| period_id | uuid | → periods, required |
| subject_id | uuid | → subjects, required |
| employee_id | uuid | → employees |
| room_id | uuid | → rooms |

Unique within a school: timetable_id, weekday, period_id, employee_id; timetable_id, weekday, period_id, room_id; timetable_id, weekday, period_id, section_id.

### timetables

A draft or published timetable. Publishing one archives the previous one.

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| name | varchar(80) | required |
| status | varchar(32) | required |
| published_at | timestamp with time zone |  |
| published_by | uuid | → users |


## Transport

### drivers

| Column | Type | Notes |
|---|---|---|
| full_name | varchar(120) | required |
| phone | varchar(20) | required |
| role | varchar(32) | required |
| licence_no | varchar(40) | required |
| licence_expires_on | date |  |
| police_verified_on | date |  |
| employee_id | uuid | → employees |
| is_active | boolean | required |

### route_stops

| Column | Type | Notes |
|---|---|---|
| route_id | uuid | → routes, required |
| name | varchar(120) | required |
| position | integer | required |
| pickup_at | time without time zone |  |
| drop_at | time without time zone |  |
| monthly_fee_paise | bigint | required |

Unique within a school: route_id, name.

### routes

| Column | Type | Notes |
|---|---|---|
| name | varchar(80) | required |
| vehicle_id | uuid | → vehicles |
| driver_id | uuid | → drivers |
| attendant_id | uuid | → drivers |
| is_active | boolean | required |

Unique within a school: name.

### transport_allocations

| Column | Type | Notes |
|---|---|---|
| academic_year_id | uuid | → academic_years, required |
| student_id | uuid | → students, required |
| route_id | uuid | → routes, required |
| stop_id | uuid | → route_stops, required |
| direction | varchar(32) | required |
| starts_on | date | required |
| ends_on | date |  |
| is_active | boolean | required |

Unique within a school: academic_year_id, student_id.

### vehicle_documents

| Column | Type | Notes |
|---|---|---|
| vehicle_id | uuid | → vehicles, required |
| kind | varchar(32) | required |
| number | varchar(60) | required |
| expires_on | date | required |

### vehicle_positions

Latest known position. Filled by a GPS adapter; the local one is a simulator.

| Column | Type | Notes |
|---|---|---|
| vehicle_id | uuid | → vehicles, required |
| latitude | numeric(9, 6) | required |
| longitude | numeric(9, 6) | required |
| speed_kmh | integer | required |
| reported_at | timestamp with time zone | required |
| is_simulated | boolean | required |

Unique within a school: vehicle_id.

### vehicle_services

| Column | Type | Notes |
|---|---|---|
| vehicle_id | uuid | → vehicles, required |
| serviced_on | date | required |
| kind | varchar(32) | required |
| odometer_km | integer | required |
| cost_paise | bigint | required |
| details | varchar(300) | required |
| next_due_on | date |  |

### vehicles

| Column | Type | Notes |
|---|---|---|
| registration_no | varchar(20) | required |
| name | varchar(60) | required |
| kind | varchar(32) | required |
| seats | integer | required |
| model | varchar(80) | required |
| status | varchar(32) | required |
| gps_device_id | varchar(60) |  |

Unique within a school: registration_no.


## Welfare

### counselling_sessions

Confidential. Needs counselling.read, which administrators do not hold by default. Families see the appointment, never the notes.

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| counsellor_id | uuid | → employees |
| scheduled_at | timestamp with time zone | required |
| reason | varchar(240) | required |
| status | varchar(32) | required |
| notes_confidential | text |  |
| follow_up_on | date |  |
| inform_parent | boolean | required |

### disciplinary_actions

| Column | Type | Notes |
|---|---|---|
| incident_id | uuid | → incidents, required |
| kind | varchar(32) | required |
| from_date | date | required |
| to_date | date |  |
| details | varchar(400) | required |
| decided_by | uuid | → users |

### incidents

| Column | Type | Notes |
|---|---|---|
| student_id | uuid | → students, required |
| happened_on | date | required |
| category | varchar(32) | required |
| severity | varchar(32) | required |
| description | text | required |
| reported_by | uuid | → users |
| status | varchar(32) | required |
| parent_informed_at | timestamp with time zone |  |

