// The Users page, for admins: add a person with a role, change a role, remove a person.
// The server refuses changes to your own sign-in, so the page does not offer them.

import { el, getJson, sendJson } from "./dom.js";

const ROLE_NAMES = { viewer: "Viewer", supervisor: "Supervisor", admin: "Admin" };
const MIN_PASSWORD = 8;

const form = document.getElementById("user-form");
const rows = document.getElementById("user-rows");
const formError = document.getElementById("user-error");
const listError = document.getElementById("user-list-error");

let started = false;
let myEmail = "";

export async function startUsers(signedInEmail) {
  myEmail = signedInEmail;
  if (!started) {
    started = true;
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      addPerson();
    });
  }
  await loadPeople();
}

async function loadPeople() {
  try {
    drawPeople((await getJson("/api/users")).data);
    listError.textContent = "";
  } catch (error) {
    listError.textContent = `Could not load the people: ${error.message}`;
  }
}

function drawPeople(people) {
  rows.replaceChildren(...people.map(personRow));
}

function personRow(person) {
  const row = el("tr");
  const name = el("td", "", person.name);
  const isMe = person.email === myEmail;
  if (isMe) name.append(" ", el("span", "you", "(you)"));

  const role = el("td");
  const remove = el("td");
  if (isMe) {
    // Another admin must change your role, so there is always one admin left.
    role.textContent = ROLE_NAMES[person.role];
  } else {
    role.append(roleSelect(person));
    remove.append(removeButton(person));
  }
  row.append(name, el("td", "", person.email), role, remove);
  return row;
}

function roleSelect(person) {
  const select = el("select");
  select.setAttribute("aria-label", `Role of ${person.name}`);
  for (const [value, text] of Object.entries(ROLE_NAMES)) {
    const option = new Option(text, value, false, value === person.role);
    select.append(option);
  }
  select.addEventListener("change", () => setRole(person, select));
  return select;
}

function removeButton(person) {
  const button = el("button", "ghost danger", "Remove");
  button.type = "button";
  button.addEventListener("click", () => removePerson(person));
  return button;
}

async function setRole(person, select) {
  select.disabled = true;
  try {
    const url = `/api/users/${encodeURIComponent(person.email)}/role`;
    drawPeople((await sendJson(url, "PUT", { role: select.value })).data);
    listError.textContent = "";
  } catch (error) {
    select.value = person.role;
    select.disabled = false;
    listError.textContent = `Not saved: ${error.message}`;
  }
}

async function removePerson(person) {
  if (!confirm(`Remove ${person.name}? They are signed out at once and cannot sign in again.`)) {
    return;
  }
  try {
    await sendJson(`/api/users/${encodeURIComponent(person.email)}`, "DELETE");
    listError.textContent = "";
  } catch (error) {
    listError.textContent = `Not removed: ${error.message}`;
  }
  await loadPeople();
}

// What is wrong with the form, or "" if nothing. The server checks again.
function formProblem(details) {
  if (!details.name) return "Type a name.";
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(details.email)) return "Type a full email, like asha@ceat.com.";
  if (details.password.length < MIN_PASSWORD) return `The password needs ${MIN_PASSWORD} or more letters.`;
  return "";
}

async function addPerson() {
  const details = {
    name: form.elements.name.value.trim(),
    email: form.elements.email.value.trim().toLowerCase(),
    password: form.elements.password.value,
    role: form.elements.role.value,
  };
  formError.textContent = formProblem(details);
  if (formError.textContent) return;

  const button = form.querySelector(".pill");
  button.disabled = true;
  try {
    drawPeople((await sendJson("/api/users", "POST", details)).data);
    form.reset();
  } catch (error) {
    formError.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}
