"use strict";
const example = /*DEMO*/ null;
const $ = (id) => document.getElementById(id);
const el = (tag, name, text) => {
  const item = document.createElement(tag);
  if (name) item.className = name;
  if (text !== undefined) item.textContent = text;
  return item;
};
const record = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const name = (v) =>
  typeof v === "string" &&
  v.length > 0 &&
  v.length <= 8192 &&
  !/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(v);
const positive = (v) => Number.isSafeInteger(v) && v > 0;
const ref = (v) =>
  v === null ||
  (typeof v === "string" && /^(?:[\da-f]{40}|[\da-f]{64})$/.test(v));
function check(value) {
  if (!value)
    throw new Error(
      "Choose a valid branch-bind/1 report. The last report is still open.",
    );
}
function validate(r) {
  check(
    record(r) &&
      r.format === "branch-bind/1" &&
      record(r.paths) &&
      record(r.agents) &&
      ref(r.base),
  );
  const names = Object.keys(r.agents);
  check(
    names.length >= 2 &&
      names.length <= 8 &&
      names.every(
        (k) => /^[a-zA-Z0-9_][a-zA-Z0-9_-]{0,39}$/.test(k) && ref(r.agents[k]),
      ),
  );
  check(Object.entries(r.paths).every(([k, v]) => name(k) && name(v)));
  check(
    Array.isArray(r.findings) &&
      Array.isArray(r.gaps) &&
      r.findings.length + r.gaps.length <= 20000,
  );
  check(
    Number.isSafeInteger(r.evaluatedPairs) &&
      r.evaluatedPairs >= r.findings.length,
  );
  const agent = (v) => name(v) && Object.hasOwn(r.agents, v);
  const path = (v) => name(v) && Object.hasOwn(r.paths, v);
  const pair = (f) =>
    agent(f.caller) &&
    agent(f.provider) &&
    f.caller !== f.provider &&
    name(f.target) &&
    f.target.includes(".") &&
    path(owner(f)) &&
    positive(f.providerLine) &&
    positive(f.line);
  for (const f of r.findings) {
    check(
      record(f) &&
        pair(f) &&
        path(f.module) &&
        name(f.callerSignature) &&
        name(f.providerSignature),
    );
    if (f.kind === "retargeted") {
      check(
        Array.isArray(f.changes) &&
          f.changes.length > 0 &&
          f.changes.every(
            (m) => record(m) && name(m.before) && name(m.after) && name(m.slot),
          ),
      );
    } else check(f.kind === "rejected" && name(f.reason));
  }
  for (const g of r.gaps) {
    check(
      record(g) &&
        path(g.module) &&
        name(g.reason) &&
        (g.target === undefined || name(g.target)) &&
        (g.line === undefined || positive(g.line)),
    );
    check(
      g.caller === undefined
        ? agent(g.agent) && g.provider === undefined
        : pair(g),
    );
  }
  return r;
}
const owner = (f) => f.target.slice(0, f.target.lastIndexOf("."));
const captions = {
  retargeted: "Retargeted",
  rejected: "Rejected",
  gap: "Coverage gap",
};
const badge = (kind) => el("span", "pill " + kind, captions[kind]);
const pageSize = 6;
let report,
  entries = [],
  matches = [],
  page = 0,
  selected = 0,
  pending = 0;
const pairName = (f) => (f.caller ? f.caller + " → " + f.provider : f.agent);
function openReport(value) {
  report = validate(value);
  entries = [
    ...report.findings,
    ...report.gaps.map((g) => ({ ...g, kind: "gap" })),
  ];
  const names = Object.keys(report.agents).sort();
  $("origin").textContent = report.base
    ? "Base " + report.base.slice(0, 10)
    : "Synthetic example";
  $("agents").textContent = names.length + " agents";
  $("total").textContent = report.evaluatedPairs;
  $("swaps").textContent = report.findings.filter(
    (f) => f.kind === "retargeted",
  ).length;
  $("fails").textContent =
    report.findings.length - Number($("swaps").textContent);
  $("skips").textContent = report.gaps.length;
  $("who").replaceChildren(
    new Option("All agents", ""),
    ...names.map((s) => new Option(s, s)),
  );
  $("which").value = "";
  $("error").hidden = true;
  filter();
}
function filter() {
  const who = $("who").value,
    kind = $("which").value;
  matches = entries.filter(
    (e) =>
      (!who || [e.agent, e.caller, e.provider].includes(who)) &&
      (!kind || e.kind === kind),
  );
  jump(0);
}
function jump(n) {
  page = n;
  selected = n * pageSize;
  const rows = $("rows");
  rows.replaceChildren();
  const end = Math.min(selected + pageSize, matches.length);
  for (let i = selected; i < end; i++) {
    const f = matches[i],
      b = el("button", "item");
    b.append(
      badge(f.kind),
      el("strong", "", f.target || f.module),
      el(
        "small",
        "",
        pairName(f) +
          " · " +
          report.paths[f.module] +
          (f.line ? ":" + f.line : ""),
      ),
    );
    b.onclick = () => choose(i);
    rows.append(b);
  }
  rows.scrollLeft = rows.scrollTop = 0;
  $("page").textContent = matches.length
    ? selected + 1 + "–" + end + " of " + matches.length
    : "0 items";
  $("prev").disabled = n === 0;
  $("next").disabled = end >= matches.length;
  $("note").textContent =
    "Review includes " + matches.length + " of " + entries.length + " items";
  choose(selected);
}

let resize;
const colors = ["#9ff4b9", "#ffbd7a", "#9fdaff", "#ebbbfc"];
function wiring(moves) {
  const box = el("div", "map"),
    head = el("div", "topline");
  head.append(
    el("small", "kicker", "Current binding"),
    el("small", "kicker", "With peer change"),
  );
  box.append(head);
  const grid = el("div", "wires");
  box.append(grid);
  const shown = moves.slice(0, 12);
  const dest = shown.map((m) => shown.findIndex((o) => o.before === m.after));
  const vacant = shown.map((_, i) => i).filter((i) => !dest.includes(i));
  const links = [];
  function terminal(m, i, side, row) {
    const cell = el("div", "terminal");
    cell.style.gridColumn = side === "before" ? "1" : "3";
    cell.style.gridRow = String(row + 1);
    cell.style.setProperty("--wire", colors[i % colors.length]);
    cell.append(el("small", "", m.slot), el("b", "", m[side]));
    grid.append(cell);
    return cell;
  }
  shown.forEach((m, i) => {
    const right = dest[i] >= 0 ? dest[i] : vacant.shift();
    links.push([terminal(m, i, "before", i), terminal(m, i, "after", right)]);
  });
  const ns = "http://www.w3.org/2000/svg",
    svg = document.createElementNS(ns, "svg");
  svg.style.gridRow = "1 / span " + shown.length;
  svg.setAttribute("aria-hidden", "true");
  grid.append(svg);
  function draw() {
    if (!grid.isConnected) return;
    svg.replaceChildren();
    const frame = svg.getBoundingClientRect();
    const mid = (cell) =>
      cell.getBoundingClientRect().top +
      cell.getBoundingClientRect().height / 2 -
      frame.top;
    links.forEach(([a, b], i) => {
      const y = mid(a),
        z = mid(b),
        w = frame.width;
      for (const outline of [true, false]) {
        const path = document.createElementNS(ns, "path");
        path.setAttribute(
          "d",
          "M0 " +
            y +
            " C" +
            w * 0.52 +
            " " +
            y +
            " " +
            w * 0.48 +
            " " +
            z +
            " " +
            w +
            " " +
            z,
        );
        path.setAttribute(
          "stroke",
          outline ? "#112e33" : colors[i % colors.length],
        );
        path.setAttribute("stroke-width", outline ? "9" : "3");
        path.setAttribute("fill", "none");
        svg.append(path);
      }
    });
  }
  resize = new ResizeObserver(draw);
  resize.observe(grid);
  requestAnimationFrame(draw);
  if (shown.length < moves.length)
    box.append(el("p", "", "First 12 moves shown. Save review for all moves."));
  return box;
}
function source(agent, role, file, line, sig) {
  const node = el("div");
  const commit = report.agents[agent];
  node.append(
    el(
      "small",
      "",
      role + " · " + agent + (commit ? " @ " + commit.slice(0, 9) : ""),
    ),
    el("span", "path", file + (line ? ":" + line : "")),
  );
  if (sig) node.append(el("code", "", sig));
  return node;
}
function choose(index) {
  selected = index;
  if (resize) resize.disconnect();
  Array.from($("rows").children).forEach((b, i) =>
    b.setAttribute("aria-pressed", String(page * pageSize + i === selected)),
  );
  const body = $("detail"),
    f = matches[index];
  body.replaceChildren();
  if (!f) {
    body.append(
      el(
        "h2",
        "",
        entries.length ? "No matching items" : "No reported findings",
      ),
      el(
        "p",
        "",
        !report.evaluatedPairs
          ? "Zero pairs checked. Verify the source root and branch tips before proceeding."
          : entries.length
            ? "Change the filters to see other items."
            : "Review unsupported call patterns and test the combined revisions.",
      ),
    );
    return;
  }
  const top = el("div", "topline");
  top.append(badge(f.kind), el("small", "", pairName(f)));
  body.append(top, el("h2", "", f.target || f.module));
  const summary =
    f.kind === "gap"
      ? "The scanner could not verify this case."
      : f.kind === "rejected"
        ? "The call binds on its own branch. The new signature rejects it."
        : "The call still binds, but at least one input reaches a different parameter.";
  body.append(el("p", "", summary));
  const sources = el("div", "sources");
  sources.append(
    source(
      f.caller || f.agent,
      f.caller ? "Caller" : "Agent",
      report.paths[f.module],
      f.line,
      f.kind !== "gap" ? f.callerSignature : null,
    ),
  );
  if (f.provider)
    sources.append(
      source(
        f.provider,
        "Provider",
        report.paths[owner(f)],
        f.providerLine,
        f.kind !== "gap" ? f.providerSignature : null,
      ),
    );
  body.append(sources);
  if (f.kind === "retargeted") body.append(wiring(f.changes));
  else {
    const info = el("div", "map");
    info.append(
      el(
        "small",
        "kicker",
        f.kind === "gap" ? "Why it was skipped" : "Binding error",
      ),
      el("p", "", f.reason),
    );
    body.append(info);
  }
  const next =
    f.kind === "gap"
      ? "Inspect the affected source manually and add a test for the missing case."
      : f.kind === "rejected"
        ? "Agree on the public signature and exercise this call against the combined changes."
        : "Confirm the intended parameter for each input. Check whether a rename alone explains the result.";
  body.append(el("div", "message", next));
}
function save() {
  const lines = [
    "Branch Bind • " +
      ($("who").value || "All agents") +
      " • " +
      ($("which").value || "All items"),
    "Selected " +
      matches.length +
      " of " +
      entries.length +
      " items. Checked pairs: " +
      report.evaluatedPairs,
    "Base " + (report.base || "synthetic example"),
  ];
  for (const [k, v] of Object.entries(report.agents))
    if (v) lines.push(k + " " + v);
  for (const f of matches) {
    lines.push(
      "",
      captions[f.kind] + " · " + pairName(f) + " · " + (f.target || f.module),
      report.paths[f.module] + (f.line ? ":" + f.line : ""),
    );
    if (f.provider) lines.push(report.paths[owner(f)] + ":" + f.providerLine);
    if (f.kind !== "gap")
      lines.push(f.callerSignature + " -> " + f.providerSignature);
    if (f.kind === "retargeted")
      for (const m of f.changes)
        lines.push(m.slot + ": " + m.before + " -> " + m.after);
    else lines.push(f.reason);
  }
  lines.push(
    "",
    "Review all known gaps and run integration tests. This is a filtered view.",
  );
  const link = el("a");
  link.href = URL.createObjectURL(
    new Blob([lines.join("\n") + "\n"], { type: "text/plain;charset=utf-8" }),
  );
  link.download = "branch-bind-review.txt";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 3000);
}
$("save").onclick = save;
$("open").onclick = () => $("file").click();
$("file").onchange = async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const token = ++pending;
  event.target.value = "";
  try {
    if (file.size > 5 * 1024 * 1024) throw new RangeError();
    const raw = await file.text();
    if (token === pending) openReport(JSON.parse(raw));
  } catch (e) {
    if (token === pending) {
      $("error").textContent =
        e instanceof RangeError
          ? "Choose a report up to 5 MiB. The last report is still open."
          : "Invalid report. Choose UTF-8 JSON generated by Branch Bind. The last report is still open.";
      $("error").hidden = false;
    }
  }
};
$("demo").onclick = () => {
  pending++;
  openReport(example);
};
$("who").onchange = $("which").onchange = filter;
$("prev").onclick = () => jump(page - 1);
$("next").onclick = () => jump(page + 1);
openReport(example);
