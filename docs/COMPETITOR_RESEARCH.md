# Competitor research

Accessed 23 December 2026. Everything here is paraphrased from vendor pages or public
search results. Vendor claims (customer counts, ratings, "50+ modules") are marketing
statements that nobody here has verified. `RESEARCH_SOURCES.md` lists every URL and what
happened when it was opened.

No competitor product was logged in to. Screens behind a login, and anything a vendor does
not publish, are unknown to us.

## School ERP

### Fedena — read directly

| Aspect | What the pages show |
| --- | --- |
| Roles | Separate dashboards for teachers, non-teaching staff, students, parents and management. Mentions counsellors, department heads and "privileged employees". |
| Modules | 22 core plus 39 add-ons, sold in Standard, Premium and Ultimate tiers. Library, transport, hostel, inventory and discipline are add-ons, as are payment gateways, online examinations, assignments and audit. |
| Workflows | Enquiries move through stages, are assigned to a counsellor and filter as new, qualified, processed or rejected. Imports report which rows failed. The timetable generator avoids teacher clashes and teacher load limits. Fee audit logs record who scheduled, collected or reverted a transaction. |
| Price | Annual, plus GST: ₹50,000 / ₹75,000 / ₹1,00,000, then a quoted Enterprise tier. Unlimited users. |
| Strengths | Breadth, transparent pricing, import logs, a real enquiry pipeline, accounting exports. |
| Weaknesses | Core school needs (assignments, online exams, audit) sit in higher tiers. The payment gateways named are PayPal and Authorize.net, not Indian UPI-first providers. Some module descriptions are visibly copied from others. |

### Schoolcanvas — read directly

| Aspect | What the pages show |
| --- | --- |
| Roles | Parent app, staff app (teachers, wardens, drivers, attendants, office), web console for administrators. |
| Modules | Eight suites: students, communication, finance, academics and exams, admissions and front office, transport, HR and payroll, add-ons (hostel, cafeteria, infirmary, multi-school). A separate LMS called Assist. |
| Workflows | Teachers mark only the exceptions; percentages follow. Same-day absence alerts in several languages. Fee heads, instalments, route-wise transport fees, sibling discounts and late fines are set once. Marks are entered once and registers, grades and report cards follow. Substitutions draw on staff attendance. Complaints get an ID, owner, deadline and escalation. |
| Compliance | CBSE, ICSE and state boards, Holistic Progress Card, UDISE+ and APAAR, and a "DPDP-ready" claim. |
| Strengths | One student record across modules; exception-first attendance; accountable complaints. |
| Weaknesses | No published pricing. The LMS is a separate product. Messaging providers are not named. |

### Schoollog — read directly

| Aspect | What the pages show |
| --- | --- |
| Roles | One app with separate views for management, teachers, parents and students. One parent login covers several children. |
| Modules | Admissions, attendance (including biometric and RFID), exams, Holistic Progress Card, fees, HR and payroll, inventory, transport tracking, WhatsApp. |
| Workflows | Class-wise or period-wise attendance from a phone. Staff attendance feeds leave and payroll. AI drafts circulars that a principal approves. Timetable, grades and attendance stay readable offline. |
| Strengths | Mobile first, multi-child parents, approval before circulars go out. |
| Weaknesses | Quote-only pricing. AI claims without evidence. Course-level LMS features are not described on the pages read. |

### SuperLMS — not a usable reference

`superlms.com` answers with a redirect to a GoDaddy "domain for sale" page. There is no
product at that address, so nothing from it was used.

### Others — search summaries only

Entab CampusCare, Edunext, MyClassboard, Skolaro and Teachmint were seen only through search
results and third-party comparison pages, several of them affiliate content. Treated as
context, not evidence. The recurring themes: online fee payment, parent apps, bus tracking
and per-module licensing.

## Learning management

| Product | How it was studied | What shaped our design |
| --- | --- | --- |
| Moodle | `docs.moodle.org` refused automated reading (403). Only search summaries of its quiz settings were available. | When time expires the open attempt is submitted automatically by default. Attempt grades can be highest, average, first or last. Users can be given individual timing overrides. A passing grade can unlock later activities. |
| Canvas | The basics guide renders in the browser and returned no text. Community and university help pages were read through search summaries. | Weighted assignment groups. "Drop lowest" removes the score whose removal helps the student most, not simply the lowest percentage. Items can be exempt from dropping. |
| Google Classroom | Overview help page read directly. | Materials, assignments and grades live in one stream. Guardians get summaries of missing and upcoming work. |

## Design references

Linear, Stripe and Notion were used from general familiarity, not inspected for this project.
The lessons taken are restraint, dense but calm tables, keyboard access and one accent colour.
No layout, asset or wording was copied.

## What schools appear to need that these products split apart

1. An LMS that shares the ERP's classes, enrolments and gradebook instead of a second product.
2. Money records that can be audited by default, not as a top-tier add-on.
3. Board rules a school can read and change, with the source of each rule visible.
4. Clear limits on who can see a child's records, including counselling notes.
5. Published plans and limits.
