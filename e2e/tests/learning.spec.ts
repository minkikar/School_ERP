import type { Page } from "@playwright/test";
import { api, as, expect, family, stamp, test, toast } from "./helpers";

/** A teacher builds a small course, one student works through it, and the marks come back. */
test.describe.configure({ mode: "serial" });

const title = `Magnets ${stamp()}`;
let teacher: Page, student: Page, course = "";

test.beforeAll(async ({ browser }) => {
  teacher = await as(browser, "teacher");
  student = await as(browser, "student", true);
});
test.afterAll(async ({ request }) => {
  if (course) await (await api(request, "admin")).post(`/courses/${course}/status`, { status: "archived" });
  await teacher.context().close();
  await student.context().close();
});

test("8. a course is created with two lessons and published", async () => {
  await teacher.goto("/app/courses");
  await teacher.getByRole("button", { name: "New course" }).click();
  await teacher.getByLabel("Title").fill(title);
  await teacher.getByRole("checkbox", { name: "Class 10 A" }).check();
  await teacher.getByRole("button", { name: "Create course" }).click();
  await toast(teacher, "Course created");
  course = teacher.url().split("/").at(-1) as string;
  await teacher.getByRole("button", { name: "Add the first unit" }).click();
  await teacher.getByLabel("Title").fill("Poles");
  await teacher.getByRole("button", { name: "Save unit" }).click();
  for (const [lesson, after] of [["Two poles", ""], ["Like poles repel", "Two poles"]]) {
    await teacher.getByRole("button", { name: "Lesson", exact: true }).click();
    await teacher.getByLabel("Title").fill(lesson);
    await teacher.getByLabel("Text", { exact: true }).fill(`${lesson}.\n\nTry it with two bar magnets.`);
    if (after) await teacher.getByLabel("Opens after").selectOption({ label: after });
    await teacher.getByRole("button", { name: "Save lesson" }).click();
    await toast(teacher, "Lesson saved");
    await expect(teacher.getByRole("dialog")).toHaveCount(0);
  }
  await teacher.getByRole("button", { name: "Publish" }).click();
  await toast(teacher, "Course published");
});

test("9. the student finishes the lessons in order", async () => {
  await student.goto(`/learn/courses/${course}`);
  await expect(student.getByText("Opens after “Two poles”")).toBeVisible();
  await expect(student.getByRole("link", { name: /Like poles repel/ })).toHaveCount(0);
  await student.getByRole("link", { name: "Start" }).click();
  await expect(student.getByRole("heading", { name: "Two poles" })).toBeVisible();
  await student.getByRole("button", { name: "Done, next lesson" }).click();
  await expect(student.getByRole("heading", { name: "Like poles repel" })).toBeVisible();
  await student.getByRole("button", { name: "Mark as done" }).click();
  await toast(student, "Lesson done");
  await student.goto(`/learn/courses/${course}`);
  await expect(student.getByText("2 of 2 done")).toBeVisible();
});

const work = `Magnet diary ${stamp()}`;

test("10. homework is set, and handed in with a photo from a phone", async () => {
  await teacher.goto(`/app/courses/${course}?tab=assignments`);
  await teacher.getByRole("button", { name: "New assignment" }).click();
  await teacher.getByLabel("Title").fill(work);
  await teacher.getByLabel("Instructions").fill("Write three things that stick to a magnet.");
  await teacher.getByLabel("Due", { exact: true }).fill(new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 16));
  await teacher.getByRole("button", { name: "Save draft" }).click();
  await teacher.getByRole("button", { name: "Publish" }).click();
  await toast(teacher, "Published");

  await student.goto("/learn/assignments");
  await student.getByRole("link", { name: new RegExp(work) }).click();
  await student.getByLabel("Your answer").fill("A pin, a key and a paper clip.");
  // A one-pixel PNG, as a stand-in for a photo of a notebook.
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
  await student.locator('input[type="file"]').setInputFiles({ name: "notebook.png", mimeType: "image/png", buffer: png });
  await expect(student.getByText("notebook.png")).toBeVisible();
  await student.getByRole("button", { name: "Hand in" }).click();
  await toast(student, "Handed in");
  await expect(student.getByText(/^Handed in \d/)).toBeVisible();
});

test("11. the teacher reads it, grades it, and the student sees why", async () => {
  await teacher.reload();
  await teacher.getByRole("row").filter({ hasText: "To grade" }).click();
  await expect(teacher.getByText("A pin, a key and a paper clip.")).toBeVisible();
  await expect(teacher.getByRole("button", { name: "notebook.png" })).toBeVisible();
  await teacher.getByLabel("Marks out of 10").fill("11");
  await teacher.getByRole("button", { name: "Save and go on" }).click();
  await expect(teacher.getByText("Must be 10 or less.")).toBeVisible();
  await teacher.getByLabel("Marks out of 10").fill("8");
  await teacher.getByLabel("Feedback").fill("Good. Is the key steel or brass?");
  await teacher.getByRole("button", { name: "Save and go on" }).click();
  await toast(teacher, "Graded");
  await student.reload();
  await expect(student.getByText("8 out of 10")).toBeVisible();
  await expect(student.getByText("Is the key steel or brass?")).toBeVisible();
});

test("12. an online test is taken, saved as it goes, and marked", async ({ request }) => {
  const desk = await api(request, "teacher");
  const bank = (await desk.json("/question-banks"))[0];
  const items = (await desk.json(`/question-banks/${bank.id}/questions`)).items as { id: string; kind: string; prompt: string }[];
  await teacher.goto(`/app/courses/${course}?tab=quizzes`);
  await teacher.getByRole("button", { name: "New test" }).click();
  await teacher.getByLabel("Title").fill("Quick test");
  await teacher.getByLabel("Time limit, minutes").fill("10");
  await teacher.getByRole("button", { name: "Create draft" }).click();
  await teacher.getByRole("button", { name: "Choose from a question bank" }).click();
  for (const kind of ["single", "true_false", "fill_blank", "long"]) await teacher.getByRole("checkbox", { name: new RegExp(items.find((q) => q.kind === kind)!.prompt.slice(0, 24).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")) }).check();
  await teacher.getByRole("button", { name: "Add to the test" }).click();
  await toast(teacher, "Questions saved");
  await teacher.getByRole("button", { name: "Publish" }).click();
  await teacher.getByRole("dialog").getByRole("button", { name: "Publish" }).click();
  await toast(teacher, "Published");
  const quiz = teacher.url().split("/").at(-1);

  await student.goto(`/learn/quizzes/${quiz}`);
  await student.getByRole("button", { name: "Start" }).click();
  await student.getByRole("dialog").getByRole("button", { name: "Start" }).click();
  await expect(student.getByRole("timer")).toBeVisible();
  await student.getByRole("radio", { name: "35°" }).check();
  await expect(student.getByText("1 of 4 answered, all saved")).toBeVisible();

  // Closing the page loses nothing.
  await student.reload();
  await expect(student.getByRole("radio", { name: "35°" })).toBeChecked();
  await student.getByRole("button", { name: "Next" }).click();
  await student.getByRole("radio", { name: "False" }).check();
  await student.getByRole("button", { name: "Next" }).click();
  await student.getByRole("textbox", { name: "Your answer" }).fill("ampere");
  await student.getByRole("button", { name: "Next" }).click();
  await student.getByRole("textbox", { name: "Your answer" }).fill("I = V / R = 12 / 4 = 3 A. Doubling R halves it.");
  await student.getByRole("button", { name: "Hand in" }).click();
  await student.getByRole("dialog").getByRole("button", { name: "Hand in" }).click();
  await expect(student.getByText("Your teacher is still grading this")).toBeVisible();

  await teacher.goto(`/app/quizzes/${quiz}?tab=results`);
  await teacher.getByRole("button", { name: "Grade", exact: true }).click();
  await expect(teacher.getByText("Doubling R halves it.")).toBeVisible();
  await teacher.getByLabel("Marks / 3").fill("2.5");
  await teacher.getByRole("button", { name: "Save marks" }).click();
  await toast(teacher, "Marks saved");
  await student.reload();
  // 1 for the angle, 0 for the wrong true or false, 1 for the blank, 2.5 from the teacher.
  await expect(student.getByText("4.5 / 6")).toBeVisible();
});

test("the gradebook adds it all up", async ({ request }) => {
  const { older } = await family(request);
  await teacher.goto(`/app/courses/${course}?tab=gradebook`);
  const row = teacher.getByRole("row").filter({ hasText: older.name });
  await expect(row).toContainText("8");
  await expect(row).toContainText("4.5");
  await expect(row).toContainText("%");
});

test("a question in the discussion is answered by the teacher", async () => {
  await student.goto(`/learn/courses/${course}?tab=discussions`);
  await student.getByRole("button", { name: "Ask or start a topic" }).click();
  await student.getByLabel("Title").fill("Why is north called north?");
  await student.getByLabel("Details").fill("Is it because of the Earth?");
  await student.getByRole("button", { name: "Post", exact: true }).click();
  await toast(student, "Posted");
  await teacher.goto(`/app/courses/${course}?tab=discussions`);
  await teacher.getByRole("button", { name: /Why is north called north/ }).click();
  await teacher.getByLabel("Your reply").fill("Yes. It points towards the Earth's north.");
  await teacher.getByRole("button", { name: "Reply" }).click();
  await toast(teacher, "Reply posted");
  await student.reload();
  await expect(student.getByText("It points towards the Earth's north.")).toBeVisible();
});

