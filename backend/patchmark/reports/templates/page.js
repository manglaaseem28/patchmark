// Shows an element's data-tip while it is hovered or focused, and opens a run when
// its square is followed. Text is only ever set through textContent.
const tip = document.getElementById("tip");
function show(target) {
  const [value, ...rest] = target.dataset.tip.split("\n");
  tip.replaceChildren(document.createElement("strong"), document.createElement("span"));
  tip.firstChild.textContent = value;
  tip.lastChild.textContent = rest.join("\n");
  tip.hidden = false;
  const box = target.getBoundingClientRect();
  const left = box.left + box.width / 2 - tip.offsetWidth / 2;
  const top = box.top - tip.offsetHeight - 8;
  tip.style.left = `${Math.max(8, Math.min(left, innerWidth - tip.offsetWidth - 8))}px`;
  tip.style.top = `${top < 8 ? box.bottom + 8 : top}px`;
}
const hide = () => { tip.hidden = true; };
for (const element of document.querySelectorAll("[data-tip]")) {
  element.addEventListener("pointerenter", () => show(element));
  element.addEventListener("focus", () => show(element));
  element.addEventListener("pointerleave", hide);
  element.addEventListener("blur", hide);
}
addEventListener("scroll", hide, { passive: true });
function openRun() {
  const run = location.hash && document.getElementById(location.hash.slice(1));
  if (run instanceof HTMLDetailsElement) {
    run.open = true;
    run.scrollIntoView({ block: "center" });
  }
}
addEventListener("hashchange", openRun);
openRun();
