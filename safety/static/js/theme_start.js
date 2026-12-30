// Puts the saved theme on the page before it is drawn, so it never flashes white first.
// theme.js runs the switch itself. The normal theme needs nothing.
{
  const saved = localStorage.getItem("theme");
  if (saved === "blend" || saved === "dark") document.documentElement.dataset.theme = saved;
}
