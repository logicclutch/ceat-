// The sign-in page. On the very first visit, the same form makes the sign-in instead.

const form = document.getElementById("login");
const button = form.querySelector(".main-button");
const errorText = document.getElementById("login-error");
let firstTime = false;

// What to tell the person when the server says a box is filled in wrong.
const FIX_THIS = {
  name: "Please enter your name.",
  email: "Please enter a full email address, like name@company.com.",
  password: "Use a password of 8 characters or more.",
};

async function send(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("The page server is not running. Start it, then try again.");
  }
  const answer = await response.json().catch(() => ({}));
  if (response.ok) return answer.data;
  throw new Error(problemText(answer.detail));
}

// The server sends one sentence, or a list of problems when a box is filled in wrong.
function problemText(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const box = detail[0].loc[detail[0].loc.length - 1];
    if (FIX_THIS[box]) return FIX_THIS[box];
  }
  return "Something went wrong. Please try again.";
}

// Nobody can sign in yet, so the form makes the first sign-in.
function askForFirstSignIn() {
  firstTime = true;
  document.getElementById("login-title").textContent =
    "This is the first visit. Choose the email and password you will use from now on.";
  document.getElementById("name-field").hidden = false;
  form.elements.name.required = true;
  form.elements.password.minLength = 8;
  form.elements.password.autocomplete = "new-password";
  form.elements.password.placeholder = "Make a password, 8 characters or more";
  button.textContent = "Make sign-in";
}

async function start() {
  try {
    const session = await send("/api/session");
    if (session.user) {
      location.replace("/");
      return;
    }
    if (session.first_time) askForFirstSignIn();
  } catch (error) {
    errorText.textContent = error.message;
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const { name, email, password } = form.elements;
  button.disabled = true;
  errorText.textContent = "";
  try {
    if (firstTime) {
      await send("/api/first-user", {
        name: name.value,
        email: email.value,
        password: password.value,
      });
    } else {
      await send("/api/login", { email: email.value, password: password.value });
    }
    location.replace("/");
  } catch (error) {
    errorText.textContent = error.message;
    button.disabled = false;
  }
});

// The eye button shows the password as plain letters, and hides it again.
document.getElementById("show-password").addEventListener("click", (event) => {
  const password = form.elements.password;
  const show = password.type === "password";
  password.type = show ? "text" : "password";
  event.currentTarget.setAttribute("aria-pressed", String(show));
  event.currentTarget.setAttribute("aria-label", show ? "Hide password" : "Show password");
});

start();
