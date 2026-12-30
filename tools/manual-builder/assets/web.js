const side = document.querySelector(".side");
const menu = side.querySelector(".menu");
const links = [...side.querySelectorAll("li a")];
const toggle = (open) => { side.classList.toggle("shown", open); menu.setAttribute("aria-expanded", open); };
menu.addEventListener("click", () => toggle(!side.classList.contains("shown")));
links.forEach((a) => a.addEventListener("click", () => toggle(false)));

// mark the chapter and section being read, and open that chapter in the menu
const places = links.map((a) => document.getElementById(a.hash.slice(1))).filter(Boolean);
let waiting = false;
function follow() {
  waiting = false;
  let now = null;
  for (const p of places) if (p.getBoundingClientRect().top < innerHeight * 0.3) now = p;
  links.forEach((a) => {
    const on = !!now && a.hash === "#" + now.id;
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
  });
  side.querySelectorAll("li:has(> ol)").forEach((li) => li.classList.toggle("open", !!li.querySelector("a.on")));
}
addEventListener("scroll", () => { if (!waiting) { waiting = true; requestAnimationFrame(follow); } }, { passive: true });
follow();

// find a topic: filters the menu by headings
const box = side.querySelector("input");
const none = side.querySelector(".none");
box.addEventListener("input", () => {
  const q = box.value.trim().toLowerCase();
  side.classList.toggle("finding", !!q);
  side.querySelectorAll(".list li").forEach((li) => { li.hidden = !!q && !li.textContent.toLowerCase().includes(q); });
  side.querySelectorAll(".group").forEach((g) => { g.hidden = !!q && ![...g.nextElementSibling.children].some((li) => !li.hidden); });
  none.hidden = !q || links.some((a) => a.textContent.toLowerCase().includes(q));
});

// a link to copy beside every heading
document.querySelectorAll("section.chap > h1, h2[id], h3[id]").forEach((h) => {
  const a = document.createElement("a");
  a.className = "anchor";
  a.href = "#" + (h.id || h.parentElement.id);
  a.textContent = "#";
  a.setAttribute("aria-label", "Link: " + h.textContent);
  h.append(a);
});
