// Courses: the list page (/courses: start a course) and a course's page (/courses/<id>):
// name, agency, instructor, notes and its dives (ADR 0030).
import { getUnits } from "../units.js";
import { applyUnits, readJson, api, toast, editInPlace } from "./common.js";
import { wireGroupPage, wireNewForm } from "./group.js";
import { COURSES } from "./padi.js";

const units = await getUnits();
applyUnits(document, units);

const names = document.getElementById("course-names");
names?.replaceChildren(...COURSES.map((name) => Object.assign(document.createElement("option"), { value: name })));

wireNewForm(document.getElementById("new-course"), async (form) => {
  const course = await api("POST", "/api/courses", {
    name: form.elements.name.value.trim(), agency: form.elements.agency.value.trim(),
  });
  return `/courses/${course.id}`;
});

const course = readJson("course-data");
if (course) {
  const url = `/api/courses/${course.id}`;
  wireGroupPage(course, { url, noun: "course", section: "Courses", listHref: "/courses", deleteAction: "delete" });

  // agency and instructor: click to edit, saved on Enter or blur
  for (const el of document.querySelectorAll("[data-course-field]")) {
    const key = el.dataset.courseField;
    const edit = async () => {
      if (el.classList.contains("editing")) return;
      const text = await editInPlace(el, { value: course[key] });
      if (text === null || text.trim() === course[key]) { el.textContent = course[key]; return; }
      try {
        const updated = await api("PATCH", url, { [key]: text.trim() });
        course[key] = updated[key];
        toast("Saved");
      } catch (err) {
        toast(`Not saved: ${err.message}`, true);
      }
      el.textContent = course[key];
    };
    el.addEventListener("click", edit);
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === el) { e.preventDefault(); edit(); } });
  }
}
