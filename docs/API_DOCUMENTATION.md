# API reference

This file is written by `scripts/generate-docs`. Change the code, then run it again.

806 operations under `/api/v1`. While the stack is running, http://localhost:4301/docs shows every field and lets you try requests.

## How to call it

1. `POST /api/v1/auth/login` with `identifier` and `password`, and the header `X-Satrika-Client: web`. The answer holds `access_token`, valid for 15 minutes. A refresh cookie is set as well.
2. Send `Authorization: Bearer <access_token>` with every request.
3. When a request answers 401, `POST /api/v1/auth/refresh` with the same `X-Satrika-Client` header gives a new token.

The school always comes from the session. There is no school id to send, and one sent by mistake is ignored or refused.

Errors have one shape: `{"error": {"code", "message", "fields"}}`. `fields` names each input that needs attention. A record in another school answers 404, exactly like one that doesn't exist.

Lists answer `{items, total, page, page_size, pages}` and take `q`, `sort` (add `-` for descending), `page` and `page_size`. Registers also have `/export?format=xlsx|csv` and, where rows can be created, `/import`, which checks the whole file and saves nothing unless `commit=true` and every row is right.


## Academics

| | Path | |
|---|---|---|
| GET | `/boards` | Boards |
| POST | `/academics/apply-board` | Apply Board |
| GET | `/academics/policies` | Policies |
| PUT | `/academics/policies/{policy_id}` | Update Policy |
| GET | `/academics/structure` | Classes with their sections, for every class picker in the app. Teachers get their own sections. |
| GET | `/academics/classes/{class_id}/subjects` | Class Subjects |
| GET | `/academics/my-teaching` | Section and subject pairs for the signed-in teacher. |
| GET | `/academics/sections/{section_id}/roster` | Roster |
| POST | `/academics/years/{year_id}/make-current` | Make Current |
| GET | `/academics/optional-subjects` | The section's students, each with the optional subjects they chose. |
| PUT | `/academics/optional-subjects` | Set Optional Subjects |
| GET | `/academics/syllabus` | Syllabus |
| PUT | `/academics/syllabus/{unit_id}/progress` | Set Progress |
| POST | `/academics/lesson-plans/{plan_id}/review` | Review Plan |
| GET | `/academics/years` | List Academic Years |
| POST | `/academics/years` | Add Academic Year |
| GET | `/academics/years/export` | Export Academic Years |
| GET | `/academics/years/{record_id}` | Read Academic Year |
| PATCH | `/academics/years/{record_id}` | Change Academic Year |
| DELETE | `/academics/years/{record_id}` | Delete Academic Year |
| POST | `/academics/years/import` | Import Academic Years |
| GET | `/academics/classes` | List Classes |
| POST | `/academics/classes` | Add Class |
| GET | `/academics/classes/export` | Export Classes |
| GET | `/academics/classes/{record_id}` | Read Class |
| PATCH | `/academics/classes/{record_id}` | Change Class |
| DELETE | `/academics/classes/{record_id}` | Delete Class |
| POST | `/academics/classes/import` | Import Classes |
| GET | `/academics/sections` | List Sections |
| POST | `/academics/sections` | Add Section |
| GET | `/academics/sections/export` | Export Sections |
| GET | `/academics/sections/{record_id}` | Read Section |
| PATCH | `/academics/sections/{record_id}` | Change Section |
| DELETE | `/academics/sections/{record_id}` | Delete Section |
| POST | `/academics/sections/import` | Import Sections |
| GET | `/academics/subjects` | List Subjects |
| POST | `/academics/subjects` | Add Subject |
| GET | `/academics/subjects/export` | Export Subjects |
| GET | `/academics/subjects/{record_id}` | Read Subject |
| PATCH | `/academics/subjects/{record_id}` | Change Subject |
| DELETE | `/academics/subjects/{record_id}` | Delete Subject |
| POST | `/academics/subjects/import` | Import Subjects |
| GET | `/academics/class-subjects` | List Class Subjects |
| POST | `/academics/class-subjects` | Add Class Subject |
| GET | `/academics/class-subjects/export` | Export Class Subjects |
| GET | `/academics/class-subjects/{record_id}` | Read Class Subject |
| PATCH | `/academics/class-subjects/{record_id}` | Change Class Subject |
| DELETE | `/academics/class-subjects/{record_id}` | Delete Class Subject |
| POST | `/academics/class-subjects/import` | Import Class Subjects |
| GET | `/academics/rooms` | List Rooms |
| POST | `/academics/rooms` | Add Room |
| GET | `/academics/rooms/export` | Export Rooms |
| GET | `/academics/rooms/{record_id}` | Read Room |
| PATCH | `/academics/rooms/{record_id}` | Change Room |
| DELETE | `/academics/rooms/{record_id}` | Delete Room |
| POST | `/academics/rooms/import` | Import Rooms |
| GET | `/academics/teaching` | List Teaching Assignments |
| POST | `/academics/teaching` | Add Teaching Assignment |
| GET | `/academics/teaching/export` | Export Teaching Assignments |
| GET | `/academics/teaching/{record_id}` | Read Teaching Assignment |
| PATCH | `/academics/teaching/{record_id}` | Change Teaching Assignment |
| DELETE | `/academics/teaching/{record_id}` | Delete Teaching Assignment |
| POST | `/academics/teaching/import` | Import Teaching Assignments |
| GET | `/academics/calendar` | List Calendar Entries |
| POST | `/academics/calendar` | Add Calendar Entry |
| GET | `/academics/calendar/export` | Export Calendar Entries |
| GET | `/academics/calendar/{record_id}` | Read Calendar Entry |
| PATCH | `/academics/calendar/{record_id}` | Change Calendar Entry |
| DELETE | `/academics/calendar/{record_id}` | Delete Calendar Entry |
| POST | `/academics/calendar/import` | Import Calendar Entries |
| GET | `/academics/syllabus-units` | List Syllabus Units |
| POST | `/academics/syllabus-units` | Add Syllabus Unit |
| GET | `/academics/syllabus-units/export` | Export Syllabus Units |
| GET | `/academics/syllabus-units/{record_id}` | Read Syllabus Unit |
| PATCH | `/academics/syllabus-units/{record_id}` | Change Syllabus Unit |
| DELETE | `/academics/syllabus-units/{record_id}` | Delete Syllabus Unit |
| POST | `/academics/syllabus-units/import` | Import Syllabus Units |
| GET | `/academics/lesson-plans` | List Lesson Plans |
| POST | `/academics/lesson-plans` | Add Lesson Plan |
| GET | `/academics/lesson-plans/export` | Export Lesson Plans |
| GET | `/academics/lesson-plans/{record_id}` | Read Lesson Plan |
| PATCH | `/academics/lesson-plans/{record_id}` | Change Lesson Plan |
| DELETE | `/academics/lesson-plans/{record_id}` | Delete Lesson Plan |

## Achievements

| | Path | |
|---|---|---|
| GET | `/achievements` | List Achievements |
| POST | `/achievements` | Add Achievement |
| GET | `/achievements/export` | Export Achievements |
| GET | `/achievements/{record_id}` | Read Achievement |
| PATCH | `/achievements/{record_id}` | Change Achievement |
| DELETE | `/achievements/{record_id}` | Delete Achievement |
| POST | `/achievements/import` | Import Achievements |

## Admissions

| | Path | |
|---|---|---|
| GET | `/applications` | Applications |
| POST | `/applications` | Create |
| GET | `/applications/summary` | Summary |
| GET | `/applications/{application_id}` | Read |
| POST | `/applications/{application_id}/move` | Move |
| POST | `/applications/{application_id}/fee` | Record Fee |
| POST | `/applications/{application_id}/enrol` | Turns an approved application into a student record, with the guardian and the section. |

## Attendance

| | Path | |
|---|---|---|
| GET | `/attendance/day` | Day |
| GET | `/attendance/sheet` | Sheet |
| POST | `/attendance/sheet` | Mark |
| GET | `/attendance/register` | Month Register |
| GET | `/attendance/register/export` | Export Register |
| GET | `/attendance/trend` | Trend |
| GET | `/attendance/shortage` | Students under a percentage for the year so far. |
| GET | `/attendance/corrections` | Corrections |
| POST | `/attendance/corrections` | Ask Correction |
| POST | `/attendance/corrections/{correction_id}/decide` | Decide |
| GET | `/attendance/leave` | Leave Requests |
| POST | `/attendance/leave/{leave_id}/decide` | Decide Leave |

## Authentication

| | Path | |
|---|---|---|
| POST | `/auth/register` | Register |
| POST | `/auth/login` | Login |
| POST | `/auth/refresh` | Refresh |
| POST | `/auth/logout` | Logout |
| POST | `/auth/verify-email` | Verify Email |
| POST | `/auth/resend-verification` | Resend |
| POST | `/auth/forgot-password` | Forgot |
| POST | `/auth/reset-password` | Reset |
| GET | `/auth/invite` | Read Invite |
| POST | `/auth/accept-invite` | Accept Invite |
| POST | `/auth/change-password` | Change Password |
| GET | `/auth/sessions` | Sessions |
| DELETE | `/auth/sessions/{session_id}` | End Session |
| POST | `/auth/switch/{membership_id}` | Move this session to another school the person belongs to. |
| GET | `/auth/me` | Me |

## Campuses

| | Path | |
|---|---|---|
| GET | `/campuses` | List Campuses |
| POST | `/campuses` | Add Campus |
| GET | `/campuses/export` | Export Campuses |
| GET | `/campuses/{record_id}` | Read Campus |
| PATCH | `/campuses/{record_id}` | Change Campus |
| DELETE | `/campuses/{record_id}` | Delete Campus |

## Canteen

| | Path | |
|---|---|---|
| GET | `/canteen/summary` | Summary |
| GET | `/canteen/students/{student_id}` | Student Card |
| POST | `/canteen/sales` | Sell |
| POST | `/canteen/top-up` | Top Up |
| POST | `/canteen/bill` | Invoices one month of each active meal plan. |
| GET | `/canteen/items` | List Canteen Items |
| POST | `/canteen/items` | Add Canteen Item |
| GET | `/canteen/items/export` | Export Canteen Items |
| GET | `/canteen/items/{record_id}` | Read Canteen Item |
| PATCH | `/canteen/items/{record_id}` | Change Canteen Item |
| DELETE | `/canteen/items/{record_id}` | Delete Canteen Item |
| POST | `/canteen/items/import` | Import Canteen Items |
| GET | `/canteen/menus` | List Menus |
| POST | `/canteen/menus` | Add Menu |
| GET | `/canteen/menus/export` | Export Menus |
| GET | `/canteen/menus/{record_id}` | Read Menu |
| PATCH | `/canteen/menus/{record_id}` | Change Menu |
| DELETE | `/canteen/menus/{record_id}` | Delete Menu |
| POST | `/canteen/menus/import` | Import Menus |
| GET | `/canteen/plans` | List Meal Plans |
| POST | `/canteen/plans` | Add Meal Plan |
| GET | `/canteen/plans/export` | Export Meal Plans |
| GET | `/canteen/plans/{record_id}` | Read Meal Plan |
| PATCH | `/canteen/plans/{record_id}` | Change Meal Plan |
| DELETE | `/canteen/plans/{record_id}` | Delete Meal Plan |
| POST | `/canteen/plans/import` | Import Meal Plans |
| GET | `/canteen/subscriptions` | List Meal Subscriptions |
| POST | `/canteen/subscriptions` | Add Meal Subscription |
| GET | `/canteen/subscriptions/export` | Export Meal Subscriptions |
| GET | `/canteen/subscriptions/{record_id}` | Read Meal Subscription |
| PATCH | `/canteen/subscriptions/{record_id}` | Change Meal Subscription |
| DELETE | `/canteen/subscriptions/{record_id}` | Delete Meal Subscription |
| POST | `/canteen/subscriptions/import` | Import Meal Subscriptions |

## Circulars

| | Path | |
|---|---|---|
| GET | `/announcements` | List Announcements |
| POST | `/announcements` | Create Announcement |
| PUT | `/announcements/{announcement_id}` | Update Announcement |
| DELETE | `/announcements/{announcement_id}` | Delete Announcement |
| POST | `/announcements/{announcement_id}/submit` | Submit Announcement |
| POST | `/announcements/{announcement_id}/decide` | Decide Announcement |

## Complaints

| | Path | |
|---|---|---|
| GET | `/complaints` | List Complaints |
| POST | `/complaints` | Create Complaint |
| GET | `/complaints/{complaint_id}` | Read Complaint |
| PATCH | `/complaints/{complaint_id}` | Update Complaint |

## Counselling

| | Path | |
|---|---|---|
| GET | `/counselling` | List Counselling Sessions |
| POST | `/counselling` | Add Counselling Session |
| GET | `/counselling/export` | Export Counselling Sessions |
| GET | `/counselling/{record_id}` | Read Counselling Session |
| PATCH | `/counselling/{record_id}` | Change Counselling Session |

## Departments

| | Path | |
|---|---|---|
| GET | `/departments` | List Departments |
| POST | `/departments` | Add Department |
| GET | `/departments/export` | Export Departments |
| GET | `/departments/{record_id}` | Read Department |
| PATCH | `/departments/{record_id}` | Change Department |
| DELETE | `/departments/{record_id}` | Delete Department |
| POST | `/departments/import` | Import Departments |

## Designations

| | Path | |
|---|---|---|
| GET | `/designations` | List Designations |
| POST | `/designations` | Add Designation |
| GET | `/designations/export` | Export Designations |
| GET | `/designations/{record_id}` | Read Designation |
| PATCH | `/designations/{record_id}` | Change Designation |
| DELETE | `/designations/{record_id}` | Delete Designation |
| POST | `/designations/import` | Import Designations |

## Disciplinary actions

| | Path | |
|---|---|---|
| GET | `/disciplinary-actions` | List Actions |
| POST | `/disciplinary-actions` | Add Action |
| GET | `/disciplinary-actions/export` | Export Actions |
| GET | `/disciplinary-actions/{record_id}` | Read Action |
| PATCH | `/disciplinary-actions/{record_id}` | Change Action |

## Discipline

| | Path | |
|---|---|---|
| POST | `/incidents/{incident_id}/inform-parent` | Tells the family that the school wants to talk. The details stay out of email and SMS. |

## Documents

| | Path | |
|---|---|---|
| GET | `/certificates` | Certificates |
| POST | `/certificates` | Issue |
| POST | `/certificates/{certificate_id}/revoke` | Revoke |
| GET | `/certificates/{certificate_id}/pdf` | Download |
| POST | `/id-cards` | Id Cards |
| POST | `/document-jobs` | Start Job |
| GET | `/public/verify/{code}` | Confirms that a printed certificate is genuine, showing only what the paper itself shows. |

## Employees

| | Path | |
|---|---|---|
| GET | `/employees` | List Staff Members |
| POST | `/employees` | Add Staff Member |
| GET | `/employees/export` | Export Staff Members |
| GET | `/employees/{record_id}` | Read Staff Member |
| PATCH | `/employees/{record_id}` | Change Staff Member |
| DELETE | `/employees/{record_id}` | Delete Staff Member |
| POST | `/employees/import` | Import Staff Members |

## Employment events

| | Path | |
|---|---|---|
| GET | `/employment-events` | List Employment Records |
| POST | `/employment-events` | Add Employment Record |
| GET | `/employment-events/export` | Export Employment Records |
| GET | `/employment-events/{record_id}` | Read Employment Record |
| PATCH | `/employment-events/{record_id}` | Change Employment Record |
| DELETE | `/employment-events/{record_id}` | Delete Employment Record |

## Enquiries

| | Path | |
|---|---|---|
| GET | `/enquiries` | List Enquiries |
| POST | `/enquiries` | Add Enquiry |
| GET | `/enquiries/export` | Export Enquiries |
| GET | `/enquiries/{record_id}` | Read Enquiry |
| PATCH | `/enquiries/{record_id}` | Change Enquiry |
| DELETE | `/enquiries/{record_id}` | Delete Enquiry |
| POST | `/enquiries/import` | Import Enquiries |

## Events

| | Path | |
|---|---|---|
| GET | `/events/{event_id}/registrations` | Registrations |
| POST | `/events/{event_id}/registrations` | Register Students |
| PATCH | `/event-registrations/{registration_id}` | Set Outcome |
| POST | `/events/{event_id}/publish` | Publish |
| GET | `/events/summary` | Summary |
| GET | `/events` | List Events |
| POST | `/events` | Add Event |
| GET | `/events/export` | Export Events |
| GET | `/events/{record_id}` | Read Event |
| PATCH | `/events/{record_id}` | Change Event |
| DELETE | `/events/{record_id}` | Delete Event |
| POST | `/events/import` | Import Events |

## Examinations

| | Path | |
|---|---|---|
| GET | `/exams` | Exams |
| POST | `/exams` | Create Exam |
| PUT | `/exams/{exam_id}` | Update Exam |
| DELETE | `/exams/{exam_id}` | Delete Exam |
| GET | `/exams/{exam_id}` | Read Exam |
| POST | `/exams/{exam_id}/classes` | Add Classes |
| PATCH | `/exam-papers/{paper_id}` | Schedule Paper |
| DELETE | `/exam-papers/{paper_id}` | Remove Paper |
| POST | `/exams/{exam_id}/status` | Change Status |
| GET | `/mark-sheets` | Mark Sheets |
| GET | `/mark-sheets/{sheet_id}` | Read Sheet |
| PUT | `/mark-sheets/{sheet_id}` | Save Marks |
| POST | `/mark-sheets/{sheet_id}/review` | Review Sheet |
| GET | `/exams/{exam_id}/results` | Results |
| GET | `/exams/{exam_id}/results/export` | Export Results |
| GET | `/exams/{exam_id}/analytics` | Analytics |
| GET | `/exam-rechecks` | Rechecks |
| POST | `/exam-rechecks/{revaluation_id}/finish` | Finish Recheck |
| GET | `/co-scholastic/{section_id}` | Co Scholastic |
| PUT | `/co-scholastic` | Save Co Scholastic |
| GET | `/report-cards` | Report Cards |
| POST | `/report-cards/{section_id}/prepare` | Prepare Cards |
| POST | `/report-cards/{section_id}/publish` | Publish Cards |
| PATCH | `/report-cards/{card_id}/remark` | Set Remark |
| GET | `/report-cards/{card_id}/pdf` | Card Pdf |

## Expense categories

| | Path | |
|---|---|---|
| GET | `/expense-categories` | List Expense Categories |
| POST | `/expense-categories` | Add Expense Category |
| GET | `/expense-categories/export` | Export Expense Categories |
| GET | `/expense-categories/{record_id}` | Read Expense Category |
| PATCH | `/expense-categories/{record_id}` | Change Expense Category |
| DELETE | `/expense-categories/{record_id}` | Delete Expense Category |
| POST | `/expense-categories/import` | Import Expense Categories |

## Expenses

| | Path | |
|---|---|---|
| GET | `/expenses` | List Expenses |
| POST | `/expenses` | Add Expense |
| GET | `/expenses/export` | Export Expenses |
| GET | `/expenses/{record_id}` | Read Expense |
| PATCH | `/expenses/{record_id}` | Change Expense |
| DELETE | `/expenses/{record_id}` | Delete Expense |
| POST | `/expenses/import` | Import Expenses |

## Family

| | Path | |
|---|---|---|
| GET | `/family/children` | Children |
| GET | `/family/{student_id}/home` | The first screen: is my child at school, what is due, and what needs me. |
| GET | `/family/{student_id}/profile` | Profile |
| GET | `/family/{student_id}/certificates/{certificate_id}/pdf` | Certificate |
| GET | `/family/{student_id}/attendance` | Child Attendance |
| POST | `/family/{student_id}/leave` | Ask Leave |
| POST | `/family/{student_id}/leave/{leave_id}/cancel` | Cancel Leave |
| GET | `/family/{student_id}/timetable` | Child Timetable |
| GET | `/family/{student_id}/exams` | Child Exams |
| GET | `/family/{student_id}/results` | Child Results |
| POST | `/family/{student_id}/recheck` | Ask Recheck |
| GET | `/family/{student_id}/report-cards/{card_id}/pdf` | Child Report Card |
| GET | `/family/{student_id}/assignments` | Child Assignments |
| GET | `/family/{student_id}/learning` | Child Learning |
| GET | `/family/{student_id}/fees` | Child Fees |
| GET | `/family/{student_id}/receipts/{receipt_id}/pdf` | Child Receipt |
| POST | `/family/{student_id}/pay` | Pay |
| POST | `/family/{student_id}/pay/{order_id}/simulate` | Local only: stands in for the gateway's page. It signs a callback and sends it down the same |
| GET | `/family/{student_id}/transport` | Child Transport |
| GET | `/family/{student_id}/library` | Child Library |
| POST | `/family/{student_id}/library/{book_id}/reserve` | Child Reserve |
| GET | `/family/{student_id}/calendar` | Child Calendar |
| GET | `/family/{student_id}/conduct` | Incidents the school has told the family about, and counselling appointments it has shared. Never notes. |
| GET | `/family/{student_id}/events` | Child Events |
| POST | `/family/{student_id}/events/{event_id}/join` | Join Event |
| GET | `/family/{student_id}/meetings` | Child Meetings |
| POST | `/family/{student_id}/meetings/{slot_id}/book` | Book Slot |
| POST | `/family/{student_id}/meetings/{slot_id}/cancel` | Cancel Slot |
| GET | `/family/{student_id}/complaints` | My Complaints |
| POST | `/family/{student_id}/complaints` | Complain |
| GET | `/family/{student_id}/privacy` | Privacy |
| POST | `/family/{student_id}/privacy/consent` | Consent is a history, never an edit: each choice adds a new record. |
| POST | `/family/{student_id}/privacy/requests` | Ask Privacy |

## Fees

| | Path | |
|---|---|---|
| GET | `/fees/structures` | Structures |
| POST | `/fees/structures` | Create Structure |
| PUT | `/fees/structures/{structure_id}` | Update Structure |
| POST | `/fees/structures/{structure_id}/activate` | Activate |
| POST | `/fees/structures/{structure_id}/archive` | Archive |
| POST | `/fees/structures/{structure_id}/issue` | Issue |
| GET | `/fees/summary` | Fee Summary |
| GET | `/fees/dues` | Dues |
| GET | `/fees/dues/export` | Export Dues |
| POST | `/fees/remind` | Remind |
| GET | `/fees/students/{student_id}` | Student Account |
| POST | `/fees/collect` | Collect |
| POST | `/fees/invoices/{invoice_id}/cancel` | Cancel Invoice |
| POST | `/fees/payments/{payment_id}/refund` | Request Refund |
| POST | `/fees/refunds/{refund_id}/decide` | Decide Refund |
| POST | `/fees/payments/{payment_id}/bounce` | Bounce |
| POST | `/fees/concessions` | Request Concession |
| POST | `/fees/concessions/{concession_id}/decide` | Decide Concession |
| GET | `/fees/approvals` | Approvals |
| GET | `/fees/receipts` | Receipts |
| GET | `/fees/receipts/{receipt_id}/pdf` | Download Receipt |
| GET | `/fees/collection` | Money received in a period by day, by method, by fee head and by class. |
| GET | `/fees/heads` | List Fee Heads |
| POST | `/fees/heads` | Add Fee Head |
| GET | `/fees/heads/export` | Export Fee Heads |
| GET | `/fees/heads/{record_id}` | Read Fee Head |
| PATCH | `/fees/heads/{record_id}` | Change Fee Head |
| DELETE | `/fees/heads/{record_id}` | Delete Fee Head |
| POST | `/fees/heads/import` | Import Fee Heads |
| GET | `/fees/concession-types` | List Concessions |
| POST | `/fees/concession-types` | Add Concession |
| GET | `/fees/concession-types/export` | Export Concessions |
| GET | `/fees/concession-types/{record_id}` | Read Concession |
| PATCH | `/fees/concession-types/{record_id}` | Change Concession |
| DELETE | `/fees/concession-types/{record_id}` | Delete Concession |
| POST | `/fees/concession-types/import` | Import Concessions |

## Files

| | Path | |
|---|---|---|
| POST | `/files` | Upload |
| GET | `/files/{file_id}/link` | A five-minute link, because images, videos and PDF viewers can't send an Authorization header. |
| GET | `/attachments/{entity}/{entity_id}` | List Attachments |
| POST | `/attachments` | Add Attachment |
| PATCH | `/attachments/{link_id}` | Verify Attachment |
| DELETE | `/attachments/{link_id}` | Remove Attachment |

## Finance

| | Path | |
|---|---|---|
| POST | `/expenses/{expense_id}/decide` | Decide Expense |
| GET | `/finance/summary` | Income received against approved expenses, month by month. |
| GET | `/finance/reconciliation` | Reconciliation |
| POST | `/finance/reconciliation/upload` | Columns: Date, Description, Reference, Amount. Lines already uploaded are skipped. |
| PUT | `/finance/reconciliation/{line_id}` | Match Line |

## Front office

| | Path | |
|---|---|---|
| GET | `/front-office/today` | Today |
| POST | `/front-office/visitors/{visitor_id}/leave` | Visitor Leaves |
| GET | `/front-office/pickup/{student_id}` | Guardians the family has approved to collect this child. |
| POST | `/front-office/gate-passes/{pass_id}/use` | Use Pass |
| GET | `/front-office/visitors` | List Visitors |
| POST | `/front-office/visitors` | Add Visitor |
| GET | `/front-office/visitors/export` | Export Visitors |
| GET | `/front-office/visitors/{record_id}` | Read Visitor |
| PATCH | `/front-office/visitors/{record_id}` | Change Visitor |
| DELETE | `/front-office/visitors/{record_id}` | Delete Visitor |
| POST | `/front-office/visitors/import` | Import Visitors |
| GET | `/front-office/gate-passes` | List Gate Passes |
| POST | `/front-office/gate-passes` | Add Gate Pass |
| GET | `/front-office/gate-passes/export` | Export Gate Passes |
| GET | `/front-office/gate-passes/{record_id}` | Read Gate Pass |
| GET | `/front-office/calls` | List Calls |
| POST | `/front-office/calls` | Add Call |
| GET | `/front-office/calls/export` | Export Calls |
| GET | `/front-office/calls/{record_id}` | Read Call |
| PATCH | `/front-office/calls/{record_id}` | Change Call |
| DELETE | `/front-office/calls/{record_id}` | Delete Call |
| POST | `/front-office/calls/import` | Import Calls |
| GET | `/front-office/parcels` | List Parcels |
| POST | `/front-office/parcels` | Add Parcel |
| GET | `/front-office/parcels/export` | Export Parcels |
| GET | `/front-office/parcels/{record_id}` | Read Parcel |
| PATCH | `/front-office/parcels/{record_id}` | Change Parcel |
| DELETE | `/front-office/parcels/{record_id}` | Delete Parcel |
| POST | `/front-office/parcels/import` | Import Parcels |
| GET | `/front-office/appointments` | List Appointments |
| POST | `/front-office/appointments` | Add Appointment |
| GET | `/front-office/appointments/export` | Export Appointments |
| GET | `/front-office/appointments/{record_id}` | Read Appointment |
| PATCH | `/front-office/appointments/{record_id}` | Change Appointment |
| DELETE | `/front-office/appointments/{record_id}` | Delete Appointment |
| POST | `/front-office/appointments/import` | Import Appointments |

## Guardians

| | Path | |
|---|---|---|
| GET | `/guardians` | List Guardians |
| GET | `/guardians/export` | Export Guardians |
| GET | `/guardians/{record_id}` | Read Guardian |
| PATCH | `/guardians/{record_id}` | Change Guardian |

## Health

| | Path | |
|---|---|---|
| GET | `/health/live` | Live |
| GET | `/health/ready` | Ready |

## Hostel

| | Path | |
|---|---|---|
| GET | `/hostel/overview` | Every hostel with its rooms and beds, and who sleeps where. |
| POST | `/hostel/rooms/bulk` | Add Rooms |
| POST | `/hostel/allocations` | Allocate |
| POST | `/hostel/allocations/{allocation_id}/end` | Vacate |
| GET | `/hostel/night` | Night |
| POST | `/hostel/night` | Mark Night |
| POST | `/hostel/leaves/{leave_id}/move` | Move Leave |
| POST | `/hostel/bill` | Bill |
| GET | `/hostel/hostels` | List Hostels |
| POST | `/hostel/hostels` | Add Hostel |
| GET | `/hostel/hostels/export` | Export Hostels |
| GET | `/hostel/hostels/{record_id}` | Read Hostel |
| PATCH | `/hostel/hostels/{record_id}` | Change Hostel |
| DELETE | `/hostel/hostels/{record_id}` | Delete Hostel |
| POST | `/hostel/hostels/import` | Import Hostels |
| GET | `/hostel/rooms` | List Rooms |
| POST | `/hostel/rooms` | Add Room |
| GET | `/hostel/rooms/export` | Export Rooms |
| GET | `/hostel/rooms/{record_id}` | Read Room |
| PATCH | `/hostel/rooms/{record_id}` | Change Room |
| DELETE | `/hostel/rooms/{record_id}` | Delete Room |
| POST | `/hostel/rooms/import` | Import Rooms |
| GET | `/hostel/leaves` | List Hostel Leave |
| POST | `/hostel/leaves` | Add Hostel Leave |
| GET | `/hostel/leaves/export` | Export Hostel Leave |
| GET | `/hostel/leaves/{record_id}` | Read Hostel Leave |
| PATCH | `/hostel/leaves/{record_id}` | Change Hostel Leave |
| GET | `/hostel/visitors` | List Hostel Visitors |
| POST | `/hostel/visitors` | Add Hostel Visitor |
| GET | `/hostel/visitors/export` | Export Hostel Visitors |
| GET | `/hostel/visitors/{record_id}` | Read Hostel Visitor |
| PATCH | `/hostel/visitors/{record_id}` | Change Hostel Visitor |
| DELETE | `/hostel/visitors/{record_id}` | Delete Hostel Visitor |
| POST | `/hostel/visitors/import` | Import Hostel Visitors |
| GET | `/hostel/mess` | List Mess Menus |
| POST | `/hostel/mess` | Add Mess Menu |
| GET | `/hostel/mess/export` | Export Mess Menus |
| GET | `/hostel/mess/{record_id}` | Read Mess Menu |
| PATCH | `/hostel/mess/{record_id}` | Change Mess Menu |
| DELETE | `/hostel/mess/{record_id}` | Delete Mess Menu |
| POST | `/hostel/mess/import` | Import Mess Menus |

## Incidents

| | Path | |
|---|---|---|
| GET | `/incidents` | List Incidents |
| POST | `/incidents` | Add Incident |
| GET | `/incidents/export` | Export Incidents |
| GET | `/incidents/{record_id}` | Read Incident |
| PATCH | `/incidents/{record_id}` | Change Incident |

## Inventory

| | Path | |
|---|---|---|
| GET | `/inventory/summary` | Summary |
| POST | `/inventory/movements` | Add Movement |
| GET | `/inventory/movements` | List Stock Movements |
| POST | `/inventory/requests/{request_id}/decide` | Decide Request |
| GET | `/inventory/orders` | Orders |
| POST | `/inventory/orders` | Create Order |
| POST | `/inventory/orders/{order_id}/receive` | Receive |
| POST | `/inventory/orders/{order_id}/cancel` | Cancel Order |
| GET | `/inventory/items` | List Items |
| POST | `/inventory/items` | Add Item |
| GET | `/inventory/items/export` | Export Items |
| GET | `/inventory/items/{record_id}` | Read Item |
| PATCH | `/inventory/items/{record_id}` | Change Item |
| DELETE | `/inventory/items/{record_id}` | Delete Item |
| POST | `/inventory/items/import` | Import Items |
| GET | `/inventory/categories` | List Item Categories |
| POST | `/inventory/categories` | Add Item Category |
| GET | `/inventory/categories/export` | Export Item Categories |
| GET | `/inventory/categories/{record_id}` | Read Item Category |
| PATCH | `/inventory/categories/{record_id}` | Change Item Category |
| DELETE | `/inventory/categories/{record_id}` | Delete Item Category |
| POST | `/inventory/categories/import` | Import Item Categories |
| GET | `/inventory/suppliers` | List Suppliers |
| POST | `/inventory/suppliers` | Add Supplier |
| GET | `/inventory/suppliers/export` | Export Suppliers |
| GET | `/inventory/suppliers/{record_id}` | Read Supplier |
| PATCH | `/inventory/suppliers/{record_id}` | Change Supplier |
| DELETE | `/inventory/suppliers/{record_id}` | Delete Supplier |
| POST | `/inventory/suppliers/import` | Import Suppliers |
| GET | `/inventory/requests` | List Purchase Requests |
| POST | `/inventory/requests` | Add Purchase Request |
| GET | `/inventory/requests/export` | Export Purchase Requests |
| GET | `/inventory/requests/{record_id}` | Read Purchase Request |
| PATCH | `/inventory/requests/{record_id}` | Change Purchase Request |
| DELETE | `/inventory/requests/{record_id}` | Delete Purchase Request |
| GET | `/inventory/movements/export` | Export Stock Movements |
| GET | `/inventory/movements/{record_id}` | Read Stock Movement |
| GET | `/inventory/assets` | List Assets |
| POST | `/inventory/assets` | Add Asset |
| GET | `/inventory/assets/export` | Export Assets |
| GET | `/inventory/assets/{record_id}` | Read Asset |
| PATCH | `/inventory/assets/{record_id}` | Change Asset |
| DELETE | `/inventory/assets/{record_id}` | Delete Asset |
| POST | `/inventory/assets/import` | Import Assets |
| GET | `/inventory/asset-services` | List Asset Services |
| POST | `/inventory/asset-services` | Add Asset Service |
| GET | `/inventory/asset-services/export` | Export Asset Services |
| GET | `/inventory/asset-services/{record_id}` | Read Asset Service |
| PATCH | `/inventory/asset-services/{record_id}` | Change Asset Service |
| DELETE | `/inventory/asset-services/{record_id}` | Delete Asset Service |
| POST | `/inventory/asset-services/import` | Import Asset Services |

## Learning

| | Path | |
|---|---|---|
| GET | `/courses` | List Courses |
| POST | `/courses` | Create Course |
| GET | `/courses/{course_id}` | Read Course |
| PUT | `/courses/{course_id}` | Update Course |
| DELETE | `/courses/{course_id}` | Delete Course |
| POST | `/courses/{course_id}/status` | Course Status |
| PUT | `/courses/{course_id}/students` | Chooses students by hand, for courses not tied to whole sections. |
| GET | `/courses/{course_id}/students` | List Students |
| POST | `/courses/{course_id}/units` | Add Unit |
| PATCH | `/course-units/{unit_id}` | Rename Unit |
| DELETE | `/course-units/{unit_id}` | Delete Unit |
| POST | `/courses/{course_id}/lessons` | Add Lesson |
| PUT | `/lessons/{lesson_id}` | Update Lesson |
| DELETE | `/lessons/{lesson_id}` | Delete Lesson |
| PUT | `/courses/{course_id}/lesson-order` | Order Lessons |
| GET | `/courses/{course_id}/analytics` | Course Analytics |
| GET | `/assignments` | List Assignments |
| POST | `/assignments` | Create Assignment |
| PUT | `/assignments/{assignment_id}` | Update Assignment |
| DELETE | `/assignments/{assignment_id}` | Delete Assignment |
| POST | `/assignments/{assignment_id}/publish` | Publish Assignment |
| POST | `/assignments/{assignment_id}/close` | Close Assignment |
| GET | `/assignments/{assignment_id}/submissions` | Submissions |
| POST | `/submissions/{submission_id}/grade` | Grade Submission |
| GET | `/question-banks` | Banks |
| POST | `/question-banks` | Create Bank |
| DELETE | `/question-banks/{bank_id}` | Delete Bank |
| GET | `/question-banks/{bank_id}/questions` | Questions |
| POST | `/question-banks/{bank_id}/questions` | Add Question |
| PUT | `/questions/{question_id}` | Update Question |
| DELETE | `/questions/{question_id}` | Delete Question |
| GET | `/courses/{course_id}/quizzes` | List Quizzes |
| POST | `/courses/{course_id}/quizzes` | Create Quiz |
| GET | `/quizzes/{quiz_id}` | Read Quiz |
| PUT | `/quizzes/{quiz_id}` | Update Quiz |
| DELETE | `/quizzes/{quiz_id}` | Delete Quiz |
| PUT | `/quizzes/{quiz_id}/questions` | Quiz Questions |
| POST | `/quizzes/{quiz_id}/pick` | Pick Questions |
| POST | `/quizzes/{quiz_id}/publish` | Publish Quiz |
| POST | `/quizzes/{quiz_id}/close` | Close Quiz |
| POST | `/quizzes/{quiz_id}/release` | Release Results |
| GET | `/quizzes/{quiz_id}/results` | Quiz Results |
| GET | `/quiz-attempts/{attempt_id}` | Read Attempt |
| POST | `/quiz-attempts/{attempt_id}/grade` | Grade Attempt |
| GET | `/courses/{course_id}/gradebook` | Read Gradebook |
| PUT | `/courses/{course_id}/gradebook/categories` | Set Categories |
| POST | `/courses/{course_id}/gradebook/items` | Add Item |
| PUT | `/gradebook-items/{item_id}/grade` | Set Cell |
| GET | `/courses/{course_id}/discussions` | Discussions |
| POST | `/courses/{course_id}/discussions` | Start Discussion |
| GET | `/discussions/{discussion_id}` | Read Discussion |
| PATCH | `/discussions/{discussion_id}` | Moderate |
| POST | `/discussions/{discussion_id}/posts` | Reply |
| PATCH | `/discussion-posts/{post_id}` | Moderate Post |
| GET | `/learn/courses` | My Courses |
| GET | `/learn/courses/{course_id}` | My Course |
| GET | `/learn/lessons/{lesson_id}` | Open Lesson |
| POST | `/learn/lessons/{lesson_id}/complete` | Complete Lesson |
| GET | `/learn/assignments` | My Assignments |
| POST | `/learn/assignments/{assignment_id}/submit` | Submit Assignment |
| GET | `/learn/quizzes/{quiz_id}` | My Quiz |
| POST | `/learn/quizzes/{quiz_id}/start` | Start Quiz |
| GET | `/learn/attempts/{attempt_id}` | Resume Attempt |
| PUT | `/learn/attempts/{attempt_id}/answers/{question_id}` | Save Answer |
| POST | `/learn/attempts/{attempt_id}/submit` | Submit Attempt |
| GET | `/learn/grades` | My Grades |

## Leave

| | Path | |
|---|---|---|
| GET | `/leave/mine` | My Leave |
| POST | `/leave` | Request Leave |
| POST | `/leave/{request_id}/cancel` | Cancel Leave |
| GET | `/leave/requests` | Leave Requests |
| POST | `/leave/requests/{request_id}/decide` | Decide Leave |

## Leave types

| | Path | |
|---|---|---|
| GET | `/leave-types` | List Leave Types |
| POST | `/leave-types` | Add Leave Type |
| GET | `/leave-types/export` | Export Leave Types |
| GET | `/leave-types/{record_id}` | Read Leave Type |
| PATCH | `/leave-types/{record_id}` | Change Leave Type |
| DELETE | `/leave-types/{record_id}` | Delete Leave Type |
| POST | `/leave-types/import` | Import Leave Types |

## Library

| | Path | |
|---|---|---|
| GET | `/library/summary` | Summary |
| GET | `/library/catalogue` | Catalogue |
| POST | `/library/books/{book_id}/copies` | Add Copies |
| GET | `/library/loans` | List Loans |
| POST | `/library/issue` | Issue |
| POST | `/library/loans/{loan_id}/return` | Give Back |
| POST | `/library/loans/{loan_id}/renew` | Renew |
| POST | `/library/loans/{loan_id}/fine-paid` | Fine Paid |
| GET | `/library/reservations` | Reservations |
| POST | `/library/reservations` | Reserve |
| GET | `/library/books` | List Books |
| POST | `/library/books` | Add Book |
| GET | `/library/books/export` | Export Books |
| GET | `/library/books/{record_id}` | Read Book |
| PATCH | `/library/books/{record_id}` | Change Book |
| DELETE | `/library/books/{record_id}` | Delete Book |
| POST | `/library/books/import` | Import Books |
| GET | `/library/copies` | List Book Copies |
| POST | `/library/copies` | Add Book Copy |
| GET | `/library/copies/export` | Export Book Copies |
| GET | `/library/copies/{record_id}` | Read Book Copy |
| PATCH | `/library/copies/{record_id}` | Change Book Copy |
| DELETE | `/library/copies/{record_id}` | Delete Book Copy |
| POST | `/library/copies/import` | Import Book Copies |
| GET | `/library/categories` | List Book Categories |
| POST | `/library/categories` | Add Book Category |
| GET | `/library/categories/export` | Export Book Categories |
| GET | `/library/categories/{record_id}` | Read Book Category |
| PATCH | `/library/categories/{record_id}` | Change Book Category |
| DELETE | `/library/categories/{record_id}` | Delete Book Category |
| POST | `/library/categories/import` | Import Book Categories |

## Meetings

| | Path | |
|---|---|---|
| GET | `/meetings` | Meetings |
| POST | `/meetings` | Creates back-to-back slots for every teacher of the chosen classes. |
| GET | `/meetings/{meeting_id}/slots` | Slots |
| PATCH | `/meeting-slots/{slot_id}` | Write Summary |

## Messages

| | Path | |
|---|---|---|
| GET | `/conversations` | Conversations |
| POST | `/conversations` | Start Conversation |
| GET | `/conversations/contacts` | For parents, the teachers of their children. For staff, guardians of students they teach. |
| GET | `/conversations/{conversation_id}` | Read Conversation |
| POST | `/conversations/{conversation_id}/messages` | Send Message |

## Meta

| | Path | |
|---|---|---|
| GET | `/meta/resources` | Describes every register this person can open, so the app can draw its tables and forms. |
| GET | `/lookups/{table}` | Options for a dropdown. |
| GET | `/search` | Global search. Each kind of record appears only to people who may open it. |
| GET | `/jobs/{job_id}` | Job Status |

## Notifications

| | Path | |
|---|---|---|
| GET | `/notifications` | Notifications |
| POST | `/notifications/read` | Mark Read |
| GET | `/notifications/preferences` | Preferences |
| PUT | `/notifications/preferences` | Set Preference |
| GET | `/deliveries` | Deliveries |
| GET | `/notices` | The circulars this person received, newest first, with their full text and files. |

## Payments

| | Path | |
|---|---|---|
| POST | `/payments/webhook/{provider_name}` | Called by the payment provider. Trust comes only from the signature over the raw body. |

## Payroll

| | Path | |
|---|---|---|
| GET | `/salaries` | Salaries |
| POST | `/salaries/{employee_id}` | Set Salary |
| GET | `/payroll` | Payroll Runs |
| POST | `/payroll` | Run Payroll |
| POST | `/payroll/{run_id}/action` | Payroll Action |
| GET | `/payroll/{run_id}/payslips` | Payslips |
| GET | `/payroll/{run_id}/export` | Export Payroll |
| GET | `/payslips/mine` | My Payslips |
| GET | `/payslips/{payslip_id}/pdf` | Payslip Pdf |

## Periods

| | Path | |
|---|---|---|
| GET | `/periods` | List Periods |
| POST | `/periods` | Add Period |
| GET | `/periods/export` | Export Periods |
| GET | `/periods/{record_id}` | Read Period |
| PATCH | `/periods/{record_id}` | Change Period |
| DELETE | `/periods/{record_id}` | Delete Period |
| POST | `/periods/import` | Import Periods |

## Platform console

| | Path | |
|---|---|---|
| GET | `/platform/dashboard` | Dashboard |
| GET | `/platform/schools` | Schools |
| GET | `/platform/schools/{tenant_id}` | Counts and billing only. Platform staff can't open a school's student records from here. |
| POST | `/platform/schools/{tenant_id}/status` | Set School Status |
| PUT | `/platform/schools/{tenant_id}/features` | Override Features |
| POST | `/platform/schools/{tenant_id}/extend` | Longer trial, or more time to pay. |
| GET | `/platform/plans` | Plans |
| POST | `/platform/plans` | Create Plan |
| PUT | `/platform/plans/{plan_id}` | Update Plan |
| GET | `/platform/invoices` | Invoices |
| POST | `/platform/invoices/{invoice_id}/paid` | Mark Paid |
| GET | `/platform/tickets` | Tickets |
| GET | `/platform/tickets/{ticket_id}` | Console Ticket |
| POST | `/platform/tickets/{ticket_id}/reply` | Console Reply |
| GET | `/platform/notices` | List Notices |
| POST | `/platform/notices` | Create Notice |
| PUT | `/platform/notices/{notice_id}` | Update Notice |
| GET | `/platform/leads` | Leads |
| PATCH | `/platform/leads/{lead_id}` | Update Lead |
| GET | `/platform/audit` | Platform actions, sign-in failures and subscription changes. A school's own log stays with the school. |
| GET | `/platform/team` | Team |
| POST | `/platform/team` | Add Team Member |
| DELETE | `/platform/team/{user_id}` | Remove Team Member |
| GET | `/platform/settings` | Read Settings |
| PATCH | `/platform/settings` | Update Settings |
| GET | `/platform/system` | Health of this installation, measured now. |

## Privacy

| | Path | |
|---|---|---|
| GET | `/privacy/requests` | Requests |
| POST | `/privacy/requests/{request_id}/answer` | Answer |
| GET | `/privacy/consents` | The latest choice for each student and purpose, and who has no admission consent on file. |
| POST | `/privacy/consents` | Record Consent |
| GET | `/privacy/students/{student_id}/export` | A machine-readable copy of what the school holds, to answer an access request. |
| POST | `/privacy/students/{student_id}/erase` | Removes personal details of someone who has left. Marks and fee records stay, without contact details, |

## Public

| | Path | |
|---|---|---|
| GET | `/public/admissions/{slug}` | Public Form |
| POST | `/public/admissions/{slug}` | Public Apply |
| GET | `/public/admissions/{slug}/track` | Track |
| GET | `/public/plans` | Plans |
| GET | `/public/boards` | Boards |
| POST | `/public/leads` | Create Lead |

## Reports

| | Path | |
|---|---|---|
| GET | `/dashboard` | Dashboard |
| GET | `/approvals` | Approvals |
| GET | `/reports` | List Reports |
| GET | `/reports/{key}` | Read Report |
| GET | `/reports/{key}/export` | Export Report |
| GET | `/analytics/students/{student_id}` | One student's percentage across published examinations. |

## Salary components

| | Path | |
|---|---|---|
| GET | `/salary-components` | List Salary Components |
| POST | `/salary-components` | Add Salary Component |
| GET | `/salary-components/export` | Export Salary Components |
| GET | `/salary-components/{record_id}` | Read Salary Component |
| PATCH | `/salary-components/{record_id}` | Change Salary Component |
| DELETE | `/salary-components/{record_id}` | Delete Salary Component |
| POST | `/salary-components/import` | Import Salary Components |

## Salary history

| | Path | |
|---|---|---|
| GET | `/salary-history` | List Salary Changes |
| GET | `/salary-history/export` | Export Salary Changes |
| GET | `/salary-history/{record_id}` | Read Salary Change |

## School

| | Path | |
|---|---|---|
| GET | `/school` | Read School |
| PATCH | `/school` | Update School |
| PATCH | `/school/settings` | Update Settings |

## Setup

| | Path | |
|---|---|---|
| GET | `/setup` | Status |
| POST | `/setup/year` | Create Year |
| POST | `/setup/classes` | Add Classes |
| POST | `/setup/defaults` | Defaults |
| POST | `/setup/complete` | Complete |
| PUT | `/setup/teaching` | Who teaches each subject in a section, saved together. |

## Staff

| | Path | |
|---|---|---|
| GET | `/employees/{employee_id}/profile` | Employee Profile |
| GET | `/teachers` | Teachers |

## Staff attendance

| | Path | |
|---|---|---|
| GET | `/staff-attendance` | Staff Day |
| POST | `/staff-attendance` | Mark Staff |
| GET | `/staff-attendance/month` | Staff Month |

## Students

| | Path | |
|---|---|---|
| GET | `/students` | Students |
| POST | `/students` | Create Student |
| GET | `/students/export` | Export Students |
| GET | `/students/import/template` | Import Template |
| POST | `/students/import` | Checks every row first. With commit=true and no errors, all rows are saved together or not at all. |
| GET | `/students/{student_id}` | Everything this person may see about one student, on one page. |
| PATCH | `/students/{student_id}` | Update Student |
| POST | `/students/{student_id}/guardians` | Add Guardian |
| PATCH | `/students/{student_id}/guardians/{link_id}` | Update Guardian Link |
| DELETE | `/students/{student_id}/guardians/{link_id}` | Unlinks the guardian, which also ends their access to this child at once. |
| PUT | `/students/{student_id}/section` | Change Section |
| POST | `/students/{student_id}/leave-school` | Student Leaves |
| GET | `/promotions/{section_id}` | Promotion List |
| POST | `/promotions` | Promote |
| GET | `/students-udise/check` | Finds records that are missing details commonly needed for UDISE+. It does not contact UDISE+. |

## Subscription

| | Path | |
|---|---|---|
| GET | `/subscription` | My Subscription |
| POST | `/subscription/change` | Change Plan |
| POST | `/subscription/invoices/{invoice_id}/pay` | Local only: records a simulated payment, clearly labelled as such. |
| POST | `/subscription/cancel` | Cancel Subscription |
| POST | `/subscription/resume` | Resume Subscription |

## Support

| | Path | |
|---|---|---|
| GET | `/support/tickets` | My Tickets |
| POST | `/support/tickets` | Open Ticket |
| GET | `/support/tickets/{ticket_id}` | Read Ticket |
| POST | `/support/tickets/{ticket_id}/reply` | Reply Ticket |
| GET | `/platform-notices` | Current Notices |

## Timetable

| | Path | |
|---|---|---|
| GET | `/timetables` | Timetables |
| POST | `/timetables` | Create |
| DELETE | `/timetables/{timetable_id}` | Delete |
| GET | `/timetables/{timetable_id}/grid` | Grid |
| GET | `/timetables/{timetable_id}/issues` | Issues |
| PUT | `/timetables/{timetable_id}/slot` | Put a lesson in a slot, replacing what the section has there. |
| DELETE | `/timetables/{timetable_id}/slot/{entry_id}` | Clear Slot |
| POST | `/timetables/{timetable_id}/fill` | Fill |
| POST | `/timetables/{timetable_id}/publish` | Publish |
| GET | `/timetables/{timetable_id}/pdf` | Pdf |
| GET | `/timetable/day` | A teacher's lessons for a day, or a section's. |
| GET | `/timetable/cover` | Cover |
| POST | `/timetable/cover` | Assign Cover |

## Transport

| | Path | |
|---|---|---|
| GET | `/transport/routes/overview` | Overview |
| GET | `/transport/routes/{route_id}/students` | Riders |
| POST | `/transport/allocations` | Gives a student a seat. The route is locked so the last seat can't be given twice. |
| POST | `/transport/allocations/{allocation_id}/end` | End Allocation |
| POST | `/transport/bill` | Invoices one month's transport for every rider. Running it twice adds nothing. |
| GET | `/transport/alerts` | Papers and services that are due within 30 days, or late. |
| POST | `/transport/positions/simulate` | Local stand-in for a GPS provider. Every position it writes is marked as simulated. |
| GET | `/transport/vehicles` | List Vehicles |
| POST | `/transport/vehicles` | Add Vehicle |
| GET | `/transport/vehicles/export` | Export Vehicles |
| GET | `/transport/vehicles/{record_id}` | Read Vehicle |
| PATCH | `/transport/vehicles/{record_id}` | Change Vehicle |
| DELETE | `/transport/vehicles/{record_id}` | Delete Vehicle |
| POST | `/transport/vehicles/import` | Import Vehicles |
| GET | `/transport/drivers` | List Drivers And Attendants |
| POST | `/transport/drivers` | Add Driver Or Attendant |
| GET | `/transport/drivers/export` | Export Drivers And Attendants |
| GET | `/transport/drivers/{record_id}` | Read Driver Or Attendant |
| PATCH | `/transport/drivers/{record_id}` | Change Driver Or Attendant |
| DELETE | `/transport/drivers/{record_id}` | Delete Driver Or Attendant |
| POST | `/transport/drivers/import` | Import Drivers And Attendants |
| GET | `/transport/routes` | List Routes |
| POST | `/transport/routes` | Add Route |
| GET | `/transport/routes/export` | Export Routes |
| GET | `/transport/routes/{record_id}` | Read Route |
| PATCH | `/transport/routes/{record_id}` | Change Route |
| DELETE | `/transport/routes/{record_id}` | Delete Route |
| POST | `/transport/routes/import` | Import Routes |
| GET | `/transport/stops` | List Stops |
| POST | `/transport/stops` | Add Stop |
| GET | `/transport/stops/export` | Export Stops |
| GET | `/transport/stops/{record_id}` | Read Stop |
| PATCH | `/transport/stops/{record_id}` | Change Stop |
| DELETE | `/transport/stops/{record_id}` | Delete Stop |
| POST | `/transport/stops/import` | Import Stops |
| GET | `/transport/documents` | List Vehicle Documents |
| POST | `/transport/documents` | Add Vehicle Document |
| GET | `/transport/documents/export` | Export Vehicle Documents |
| GET | `/transport/documents/{record_id}` | Read Vehicle Document |
| PATCH | `/transport/documents/{record_id}` | Change Vehicle Document |
| DELETE | `/transport/documents/{record_id}` | Delete Vehicle Document |
| POST | `/transport/documents/import` | Import Vehicle Documents |
| GET | `/transport/services` | List Vehicle Services |
| POST | `/transport/services` | Add Vehicle Service |
| GET | `/transport/services/export` | Export Vehicle Services |
| GET | `/transport/services/{record_id}` | Read Vehicle Service |
| PATCH | `/transport/services/{record_id}` | Change Vehicle Service |
| DELETE | `/transport/services/{record_id}` | Delete Vehicle Service |
| POST | `/transport/services/import` | Import Vehicle Services |

## Users and roles

| | Path | |
|---|---|---|
| GET | `/users` | Users |
| POST | `/users/invite` | Invite |
| POST | `/users/login` | Create or reset a username and one-time password. It is shown once and never stored in readable form. |
| PUT | `/users/{membership_id}/roles` | Set Roles |
| PUT | `/users/{membership_id}/access` | Set Access |
| GET | `/roles` | Roles |
| POST | `/roles` | Create Role |
| GET | `/roles/catalogue` | Catalogue |
| PUT | `/roles/{role_id}` | Update Role |
| DELETE | `/roles/{role_id}` | Delete Role |
| GET | `/audit` | Audit Log |

