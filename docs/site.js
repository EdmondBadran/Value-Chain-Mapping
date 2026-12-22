/* Wires the shared chain views to the page: the scroll story and the explorer. */
(async function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const problem = (words) => { $("problem").textContent = words; $("problem").hidden = !words; };
  const load = async (name) => {
    const answer = await fetch(`data/${name}.json`);
    if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
    return answer.json();
  };

  let index, story;
  try {
    [index, story] = await Promise.all([load("index"), load("story")]);
  } catch {
    problem("The data did not load. Reload the page, or open it through a web server if you are viewing a local copy.");
    return;
  }

  // Story: the step nearest the reading line decides what the stage shows.
  const flow = new VC.Flow($("story"), index);
  flow.set({ chain: story });
  const steps = [...document.querySelectorAll(".step")];
  const key = (colour, words) => `<span><i style="background:var(${colour})"></i>${words}</span>`;
  const jumps = steps.map((step, i) => {
    const jump = document.createElement("button");
    jump.type = "button";
    jump.setAttribute("aria-label", `Step ${i + 1} of ${steps.length}: ${step.querySelector("h1, h2").textContent}`);
    jump.title = step.querySelector("h1, h2").textContent;
    jump.addEventListener("click", () => step.scrollIntoView());
    return jump;
  });
  $("progress").replaceChildren(...jumps);
  let current = null;
  function follow() {
    const line = window.innerHeight * (window.innerWidth > 860 ? 0.55 : 0.8);
    const step = steps.filter((s) => s.getBoundingClientRect().top < line).pop() || steps[0];
    if (step === current) return;
    current = step;
    const at = steps.indexOf(step);
    jumps.forEach((jump, i) => {
      jump.classList.toggle("past", i <= at);
      if (i === at) jump.setAttribute("aria-current", "step");
      else jump.removeAttribute("aria-current");
    });
    const { upto, view = "sectors", rate } = step.dataset;
    const dimension = rate ? index.dimensions.indexOf(rate) : null;
    flow.set({ upto: Number(upto), view, dimension });
    $("story-key").innerHTML = rate
      ? key("--rate-1", "very low") + key("--rate-3", "medium") + key("--rate-5", "very high pressure") + key("--rate-0", "not rated")
      : view === "map" ? key("--home", "France") + key("--abroad", "foreign suppliers") : key("--home", "from France") + key("--abroad", "from abroad");
  }
  follow();
  addEventListener("scroll", follow, { passive: true });
  addEventListener("resize", follow);
  const pause = $("story-pause");
  const say = () => { pause.textContent = flow.still ? "Play motion" : "Pause motion"; };
  pause.addEventListener("click", () => { flow.pause(!flow.still); say(); });
  say();

  // Explorer
  const panel = VC.panel($("panel"), index);
  const names = index.economies.filter((e) => e[0] !== "ROW").sort((a, b) => a[1].localeCompare(b[1], "en"));
  for (const [code, name] of names) $("economy").add(new Option(name, code));
  const tries = [...$("tries").querySelectorAll("[data-chain]")];
  const files = new Map();
  let turn = 0;
  let shown = null; // [economy, sector] on screen

  async function choose(economy, wanted, share) {
    const mine = ++turn;
    const slow = setTimeout(() => $("panel").setAttribute("aria-busy", "true"), 150);
    try {
      if (!files.has(economy)) files.set(economy, await load(economy));
    } catch {
      if (mine !== turn) return;
      problem("That country did not load. Check your connection and choose it again.");
      if (shown) [$("economy").value, $("sector").value] = shown; // so that choosing it again counts as a change
      return;
    } finally {
      clearTimeout(slow);
      if (mine === turn) $("panel").removeAttribute("aria-busy");
    }
    if (mine !== turn) return; // a later choice has overtaken this one
    problem("");
    const chains = files.get(economy);
    const sector = chains.some((c) => c.s === wanted) ? wanted : chains[0].s;
    $("sector").replaceChildren(...index.sectors.filter((s) => chains.some((c) => c.s === s[0])).map((s) => new Option(s[1], s[0])));
    $("economy").value = economy;
    $("sector").value = sector;
    const place = $("economy").selectedOptions[0].text;
    const label = index.sectors.find((s) => s[0] === sector);
    panel.set(chains.find((c) => c.s === sector), `${label[2]} in ${place}`);
    shown = [economy, sector];
    for (const b of tries) b.setAttribute("aria-pressed", String(b.dataset.chain === shown.join("_")));
    if (share) history.replaceState(null, "", `?chain=${economy}_${sector}`); // a link to this chain
  }

  const change = () => choose($("economy").value, $("sector").value, true);
  $("economy").addEventListener("change", change);
  $("sector").addEventListener("change", change);
  const parse = (chain) => /^([A-Z]{3})_(\w+)$/.exec(chain || "")?.slice(1) || [];
  for (const b of tries) b.addEventListener("click", () => choose(...parse(b.dataset.chain), true));

  /** Copy, and say so on the button itself. */
  async function copy(button, words) {
    const label = button.dataset.label ||= button.textContent;
    try {
      await navigator.clipboard.writeText(words);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Copying is blocked here";
    }
    clearTimeout(button.timer);
    button.timer = setTimeout(() => { button.textContent = label; }, 2000);
  }
  $("share").addEventListener("click", () => {
    if (shown) copy($("share"), `${location.origin}${location.pathname}?chain=${shown.join("_")}#explore`);
  });
  for (const pre of document.querySelectorAll("pre")) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy";
    button.textContent = "Copy";
    button.setAttribute("aria-live", "polite");
    button.addEventListener("click", () => copy(button, pre.textContent));
    const box = document.createElement("div");
    box.className = "code";
    pre.replaceWith(box);
    box.append(pre, button);
  }

  $("pick").addEventListener("submit", (e) => e.preventDefault());
  const [economy, sector] = parse(new URLSearchParams(location.search).get("chain"));
  if (names.some((e) => e[0] === economy)) choose(economy, sector);
  else choose("DEU", "C29");
})();
