/** What the product does, in one place. The public pages, the contents list and the feature page all read this. */

/** `feature` is the plan feature that switches a module on. The plan's name is looked up from live plans. */
export type Module = { name: string; line: string; points: string[]; feature?: string };

export const ERP: Module[] = [
  { name: "Admissions", line: "From the first phone call to a seat in class.", points: ["Enquiries with follow-up dates", "An online form for each school, with tracking", "Documents, assessment and waiting list", "One step from approved to enrolled, with fees issued"] },
  { name: "Student records", line: "One page for each child, for as long as they are with you.", points: ["Family links across brothers and sisters", "Who may collect a child, and who may not", "Import from Excel with every mistake shown by row", "UDISE+ completeness check"] },
  { name: "Classes and subjects", line: "The shape of your school, and who teaches what.", points: ["Classes, sections, streams and seats", "Optional subjects student by student", "Syllabus progress and weekly lesson plans", "Marks and pass rules you can edit"] },
  { name: "Attendance", line: "A register that takes a teacher under a minute.", points: ["Everyone starts present, tap who is away", "Works on a phone and keeps unsaved marks", "Corrections need a second person", "Low-attendance list against your limit"] },
  { name: "Timetable", line: "Built by hand, or filled for you.", points: ["Clashes caught as you work", "Drafts beside the published timetable", "Free teachers suggested when someone is away", "PDF for every section and teacher"] },
  { name: "Fees", line: "Every rupee in a ledger that can't be rewritten.", points: ["Structures, instalments, concessions and late fees", "Counter collection with numbered receipts", "Refunds and concessions need approval", "Bank statement matching"] },
  { name: "Examinations", line: "Date sheet to report card, with no spreadsheet between.", points: ["Papers made from each class's subjects", "Keyboard-friendly marks entry, then verification", "Grades and pass rules from your board profile", "Report cards as PDF, one or a whole section"] },
  { name: "Staff and payroll", line: "People, leave, attendance and pay.", points: ["Leave balances and approvals", "Salary parts by amount or percent", "Payroll that a second person approves", "Payslips each person opens themselves"], feature: "Payroll" },
  { name: "Transport", line: "Routes, stops, seats and papers.", points: ["Riders by stop, with pickup times", "Insurance and permits listed before they expire", "Monthly billing by stop", "Ready for a GPS provider"], feature: "Transport" },
  { name: "Library", line: "A counter that keeps up with the queue.", points: ["Issue and return by number", "Renewals, reservations and fines", "Catalogue families can search"] },
  { name: "Stock and assets", line: "What you have, where it is and when it runs out.", points: ["Issue, receive and count stock", "Requests, orders and part deliveries", "Assets with repairs and custodians"], feature: "Inventory and assets" },
  { name: "Hostel", line: "Beds, nights, leave and meals.", points: ["Rooms and beds at a glance", "Night register", "Leave that tells the family when a child goes out and returns"], feature: "Hostel" },
  { name: "Canteen", line: "A counter without loose change.", points: ["Prepaid balance for each student", "Meal plans billed with fees", "Diet notes shown at the counter"], feature: "Canteen" },
  { name: "Front office", line: "Who is in the building, right now.", points: ["Visitors, appointments, calls and parcels", "Gate passes checked against approved guardians"] },
  { name: "Events", line: "Annual days, competitions and trips.", points: ["Registration with a parent's consent", "Positions and achievements on the student's page"] },
  { name: "Conduct and counselling", line: "Kept with care, and kept apart.", points: ["Good conduct recorded too", "Counselling notes only counsellors can open"] },
  { name: "Communication", line: "Say it once, to the right people.", points: ["Circulars with approval and read counts", "Messages between parents and teachers", "Complaints with an owner and a date", "Parent meeting times booked online"] },
  { name: "Certificates and ID cards", line: "Printed in a minute, checked by anyone.", points: ["Transfer, bonafide, character and more", "A QR code that proves a certificate is real", "ID cards for a whole section"] },
];

export const LMS: Module[] = [
  { name: "Courses and lessons", line: "Reading, video, documents and links, in order.", points: ["Lessons that open one after another", "Progress each student and teacher can see", "Courses for sections or chosen students"] },
  { name: "Homework and assignments", line: "Hand in from a phone, even a photo of a notebook.", points: ["Late work rules you decide", "Return for changes, with feedback", "Grade one after another without closing the page"] },
  { name: "Question banks", line: "Write a question once, use it for years.", points: ["Seven kinds, from one right answer to long answers", "Topics and difficulty", "Pick at random when you need ten more"] },
  { name: "Online tests", line: "A clock the server keeps, so nobody loses time.", points: ["Answers saved as they are given", "Shuffled questions and choices", "Marks taken off for wrong choices, if you want", "Marked by itself, except where a teacher must read"] },
  { name: "Gradebook", line: "Weights that add up, and a grade that explains itself.", points: ["Categories, weights and drop lowest", "Excused work left out fairly", "Students see how each mark counts"] },
  { name: "Discussions", line: "A place to ask without raising a hand.", points: ["Questions separate from discussions", "Teachers can pin, close and hide"] },
  { name: "Learning insight", line: "Who may need help, and why.", points: ["Progress, missing work and falling marks together", "Which questions a class found hard", "A prompt to talk, never a label"] },
];

export const PLATFORM: Module[] = [
  { name: "People and permissions", line: "Eighteen ready roles, or make your own.", points: ["Permissions action by action", "Teachers see only their own sections", "Every important change in an audit log nobody can edit"] },
  { name: "Reports", line: "Thirteen live reports, and dashboards for each job.", points: ["Excel, CSV and PDF", "Charts with the numbers behind them"] },
  { name: "Privacy tools", line: "Help with your duties to families.", points: ["Consent by purpose, which parents can change", "Requests to see, correct or erase", "A copy of a child's data in one file"] },
  { name: "Boards", line: "Thirty-one starting points, each marked by how well we could check it.", points: ["National, state and open schooling boards", "Every number can be changed by your school", "Sources shown beside the rules"] },
];
