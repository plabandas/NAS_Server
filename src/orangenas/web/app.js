"use strict";

// Everything shown here comes from /api/snapshot. All text is added with textContent, so names
// of files, disks and services can never be run as code.

const MAX_POINTS = 720;
const SVG = "http://www.w3.org/2000/svg";
const MARKS = { ok: "✓", warning: "!", critical: "✕", unknown: "?" };
const WORDS = { ok: "OK", warning: "Warning", critical: "Critical", unknown: "Unknown" };

const byId = (id) => document.getElementById(id);

function element(tag, className = "", ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

function shape(tag, attributes) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

// --- Words and numbers -------------------------------------------------------------------------

function bytes(value) {
  if (value === null) return "unknown";
  const units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"];
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(unit ? 1 : 0)} ${units[unit]}`;
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function duration(seconds) {
  if (seconds === null) return "unknown";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  if (days) return `${plural(days, "day")}, ${hours} h`;
  return `${hours} h ${Math.floor((seconds % 3600) / 60)} min`;
}

function percent(value) {
  return value === null ? "unknown" : `${Math.round(value)}%`;
}

const time = (date) =>
  date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const day = (seconds) =>
  new Date(seconds * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

function levelOf(value, warning, critical) {
  if (value === null || value === undefined) return "unknown";
  if (value >= critical) return "critical";
  return value >= warning ? "warning" : "ok";
}

function state(level, text) {
  const mark = element("span", `mark ${level}`, MARKS[level]);
  mark.setAttribute("aria-hidden", "true");
  return element("span", "state", mark, element("span", "", text));
}

function table(target, headings, rows, empty) {
  if (!rows.length) {
    target.replaceChildren(element("tbody", "", element("tr", "", element("td", "", empty))));
    return;
  }
  const row = (cells, tag) =>
    element("tr", "", ...cells.map((cell) => element(tag, "", cell)));
  target.replaceChildren(
    element("thead", "", row(headings, "th")),
    element("tbody", "", ...rows.map((cells) => row(cells, "td"))),
  );
}

// --- Line chart of a percentage ------------------------------------------------------------------

class PercentChart {
  constructor(target, name) {
    this.name = name;
    this.points = [];
    this.hovered = null;
    this.target = target;
    this.now = element("p", "now");
    this.svg = shape("svg", { role: "img" });
    this.tooltip = element("div", "tooltip");
    this.tooltip.hidden = true;
    this.values = element("table");
    this.details = element("details", "", element("summary", "", "Show as a table"));
    this.details.append(element("div", "scroll", this.values));
    target.append(this.now, this.svg, this.tooltip, this.details);

    this.svg.addEventListener("pointermove", (event) => this.hover(event));
    this.svg.addEventListener("pointerdown", (event) => this.hover(event));
    this.svg.addEventListener("pointerleave", () => this.leave());
    this.details.addEventListener("toggle", () => this.draw());
    new ResizeObserver(() => this.draw()).observe(target);
  }

  add(date, value, pause) {
    const last = this.points.at(-1);
    if (last && date <= last.date) return; // the same reading, shared with another open page
    this.points.push({ date, value, joined: Boolean(last) && date - last.date < pause });
    this.points = this.points.slice(-MAX_POINTS);
    this.now.textContent = percent(value);
    this.draw();
  }

  draw() {
    const known = this.points.filter((point) => point.value !== null);
    const width = this.svg.clientWidth;
    if (!width || !known.length) return;
    const box = { left: 40, right: width - 10, top: 8, bottom: 146 };
    const first = this.points[0].date;
    const span = Math.max(this.points.at(-1).date - first, 60000);
    this.x = (date) => box.left + ((date - first) / span) * (box.right - box.left);
    this.y = (value) => box.bottom - (value / 100) * (box.bottom - box.top);

    const parts = [];
    for (const value of [0, 50, 100]) {
      const y = this.y(value);
      const label = shape("text", { x: box.left - 8, y: y + 4, "text-anchor": "end" });
      label.textContent = `${value}%`;
      parts.push(shape("line", { class: "grid", x1: box.left, x2: box.right, y1: y, y2: y }), label);
    }
    const start = shape("text", { x: box.left, y: box.bottom + 18 });
    start.textContent = time(first);
    parts.push(start);
    if (this.points.at(-1).date - first >= 60000) {
      const end = shape("text", { x: box.right, y: box.bottom + 18, "text-anchor": "end" });
      end.textContent = time(this.points.at(-1).date);
      parts.push(end);
    }
    for (const run of this.runs()) {
      const line = run.map((p) => `${this.x(p.date).toFixed(1)},${this.y(p.value).toFixed(1)}`);
      const from = this.x(run[0].date).toFixed(1);
      const to = this.x(run.at(-1).date).toFixed(1);
      parts.push(
        shape("path", { class: "area", d: `M${from},${box.bottom}L${line.join("L")}L${to},${box.bottom}Z` }),
        shape("path", { class: "line", d: `M${line.join("L")}` }),
      );
    }
    const shown = this.hovered ?? known.at(-1);
    if (this.hovered) {
      const x = this.x(shown.date);
      parts.push(shape("line", { class: "cursor", x1: x, x2: x, y1: box.top, y2: box.bottom }));
    }
    parts.push(shape("circle", { class: "dot", cx: this.x(shown.date), cy: this.y(shown.value), r: 5 }));
    this.svg.replaceChildren(...parts);

    const numbers = known.map((point) => point.value);
    this.svg.setAttribute(
      "aria-label",
      `${this.name} since ${time(first)}: now ${percent(numbers.at(-1))}, ` +
        `lowest ${percent(Math.min(...numbers))}, highest ${percent(Math.max(...numbers))}`,
    );
    if (this.details.open) {
      const rows = this.points.slice(-30).reverse();
      table(this.values, ["Time", this.name], rows.map((p) => [time(p.date), percent(p.value)]), "");
    }
  }

  // Lines are broken where a value is missing or the page was paused, so no value is invented.
  runs() {
    const runs = [];
    let previous = null;
    for (const point of this.points) {
      if (point.value !== null) {
        if (previous && previous.value !== null && point.joined) runs.at(-1).push(point);
        else runs.push([point]);
      }
      previous = point;
    }
    return runs;
  }

  hover(event) {
    const known = this.points.filter((point) => point.value !== null);
    if (!known.length || !this.x) return;
    const x = event.clientX - this.svg.getBoundingClientRect().left;
    const distance = (point) => Math.abs(this.x(point.date) - x);
    this.hovered = known.reduce((best, point) => (distance(point) < distance(best) ? point : best));
    this.draw();
    this.tooltip.textContent = `${percent(this.hovered.value)} at ${time(this.hovered.date)}`;
    this.tooltip.hidden = false;
    const middle = this.x(this.hovered.date) - this.tooltip.offsetWidth / 2;
    const limit = this.target.clientWidth - this.tooltip.offsetWidth;
    this.tooltip.style.left = `${Math.max(0, Math.min(middle, limit))}px`;
    this.tooltip.style.top = `${this.now.offsetHeight - this.tooltip.offsetHeight + 4}px`;
  }

  leave() {
    this.hovered = null;
    this.tooltip.hidden = true;
    this.draw();
  }
}

// --- Sections ------------------------------------------------------------------------------------

function showHealth(health) {
  const headings = {
    ok: "No problems found",
    warning: "Something needs attention",
    critical: "Act now",
    unknown: "Some information could not be read",
  };
  byId("health-level").replaceChildren(state(health.level, headings[health.level]));
  byId("problems").replaceChildren(
    ...health.problems.map((problem) =>
      element(
        "li",
        "",
        state(problem.level, `${WORDS[problem.level]}: ${problem.message}`),
        element("p", "secondary", problem.advice),
      ),
    ),
  );
  const details = byId("not-checked");
  details.hidden = !health.not_checked.length;
  details.querySelector("summary").textContent = `Not checked (${health.not_checked.length})`;
  details
    .querySelector("ul")
    .replaceChildren(...health.not_checked.map((text) => element("li", "", text)));
}

function tile(label, value, note, level) {
  const words = { warning: "High", critical: "Too high" };
  const status = words[level] ? state(level, words[level]) : null;
  return element(
    "div",
    "tile",
    element("p", "label", label),
    element("p", "value", value),
    element("p", "note", note),
    status,
  );
}

function showTiles(system, limits) {
  const { temperature_celsius: celsius, memory, load_average: load } = system;
  byId("tiles").replaceChildren(
    tile(
      "Processor temperature",
      celsius === null ? "No sensor" : `${celsius.toFixed(1)} °C`,
      `Warning at ${limits.cpu_temperature_warning} °C`,
      levelOf(celsius, limits.cpu_temperature_warning, limits.cpu_temperature_critical),
    ),
    tile(
      "Memory available",
      memory ? bytes(memory.available_bytes) : "Unknown",
      memory ? `of ${bytes(memory.total_bytes)}` : "",
      levelOf(memory?.used_percent, limits.memory_warning_percent, limits.memory_critical_percent),
    ),
    tile(
      "Load, 1 minute",
      load ? load[0].toFixed(2) : "Unknown",
      system.cpu_count ? `${plural(system.cpu_count, "core")}` : "",
    ),
    tile("Running for", duration(system.uptime_seconds), "since the last start"),
  );
}

function meter(filesystem, limits) {
  const used = filesystem.used_percent;
  const level = levelOf(used, limits.storage_warning_percent, limits.storage_critical_percent);
  const fill = element("div", "fill");
  fill.style.width = `${used ?? 0}%`;
  const track = element("div", "track", fill);
  track.setAttribute("role", "meter");
  track.setAttribute("aria-label", `${filesystem.name} used`);
  track.setAttribute("aria-valuemin", "0");
  track.setAttribute("aria-valuemax", "100");
  track.setAttribute("aria-valuenow", String(used ?? 0));
  const words = { warning: "Getting full", critical: "Almost full" };
  const text =
    used === null
      ? "Space could not be read"
      : `${bytes(filesystem.used_bytes)} of ${bytes(filesystem.total_bytes)} used (${percent(used)})`;
  return element(
    "div",
    "meter",
    element("div", "row", element("span", "", filesystem.name), element("span", "", text)),
    track,
    element(
      "div",
      "row secondary",
      element("span", "", [filesystem.type, filesystem.read_only ? "read-only" : ""].filter(Boolean).join(", ")),
      used === null ? null : element("span", "", `${bytes(filesystem.available_bytes)} free`),
    ),
    words[level] ? state(level, words[level]) : null,
  );
}

function diskHealth(health) {
  if (!health) return state("unknown", "Not read yet");
  const bad = Object.entries(health.bad_sectors).map(([name, count]) => `${count} ${name}`);
  if (health.status === "failed") return state("critical", "Failing: copy your files now");
  if (health.status === "passed") {
    return bad.length ? state("warning", `Bad sectors: ${bad.join(", ")}`) : state("ok", "Passed");
  }
  return state("unknown", health.reason ?? "Not available");
}

function showStorage(storage, limits) {
  const messages = [];
  if (storage.error) messages.push(state("unknown", storage.error));
  if (storage.missing) {
    messages.push(state("critical", `${plural(storage.missing, "expected drive")} not mounted`));
  }
  byId("filesystems").replaceChildren(
    ...messages,
    ...storage.filesystems.map((filesystem) => meter(filesystem, limits)),
  );
  table(
    byId("disks"),
    ["Disk", "Health", "Temperature", "Type", "Size", "Model"],
    storage.disks.map((disk) => [
      disk.device.replace("/dev/", ""),
      diskHealth(disk.health),
      disk.health?.temperature_celsius ? `${disk.health.temperature_celsius} °C` : "—",
      disk.kind,
      bytes(disk.size_bytes),
      disk.model ?? "—",
    ]),
    "No disks were found",
  );
}

function showBackups(backups) {
  const holder = element("table");
  table(
    holder,
    ["Backup", "Last good copy", "Latest result"],
    backups.map((backup) => [
      backup.job,
      backup.last_success ? day(backup.last_success) : "never",
      backup.last_result === "failed"
        ? state("critical", "Failed")
        : backup.last_success
          ? state("ok", "Finished")
          : state("warning", "Not run yet"),
    ]),
    "No backups are set up. One drive is not a backup.",
  );
  byId("backups").replaceChildren(element("div", "scroll", holder));
}

function showServices(services) {
  if (services.error) {
    byId("services").replaceChildren(state("unknown", services.error));
    return;
  }
  const levels = { running: "ok", failed: "critical" };
  const holder = element("table");
  table(
    holder,
    ["Service", "State"],
    services.items.map((service) => [
      service.label,
      state(levels[service.state] ?? "unknown", service.state.replaceAll("-", " ")),
    ]),
    "No known services are installed",
  );
  byId("services").replaceChildren(holder);
}

function showNetwork(network) {
  const kinds = { private: "home network", tailscale: "tailnet", public: "public" };
  table(
    byId("network"),
    ["Interface", "State", "Speed", "Addresses"],
    network.interfaces.map((item) => [
      item.name,
      // Tunnels have no cable, so the kernel calls their link "unknown" even when they work.
      item.state === "unknown" && item.addresses.length ? "active" : item.state,
      item.speed_mbps ? `${item.speed_mbps} Mb/s` : "—",
      item.addresses
        .map(({ address, scope }) => `${address} (${kinds[scope] ?? scope})`)
        .join(", ") || "none",
    ]),
    network.error ?? "No network interfaces were found",
  );
}

// --- Refreshing ----------------------------------------------------------------------------------

const charts = {
  cpu: new PercentChart(byId("cpu-chart"), "Processor use"),
  memory: new PercentChart(byId("memory-chart"), "Memory use"),
};
let interval = 10;
let timer = null;
let last = null;

function show(data) {
  const { system } = data;
  interval = data.refresh_seconds;
  last = new Date(data.generated_at);
  byId("main").hidden = false;
  byId("hostname").textContent = system.hostname ?? "NAS";
  document.title = `${data.health.level === "ok" ? "" : "(!) "}${system.hostname ?? "NAS"} – OrangeNAS`;
  byId("machine").textContent = [system.hardware, system.os, system.architecture]
    .filter(Boolean)
    .join(" · ");
  byId("version").textContent = `OrangeNAS ${data.version}`;
  showHealth(data.health);
  showTiles(system, data.limits);
  showStorage(data.storage, data.limits);
  showBackups(data.backups);
  showServices(data.services);
  showNetwork(data.network);
  const pause = interval * 3500;
  charts.cpu.add(last, system.cpu_percent, pause);
  charts.memory.add(last, system.memory?.used_percent ?? null, pause);
}

async function refresh() {
  clearTimeout(timer);
  const controller = new AbortController();
  const limit = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch("api/snapshot", { cache: "no-store", signal: controller.signal });
    if (!response.ok) throw new Error(`status ${response.status}`);
    show(await response.json());
    document.body.classList.remove("stale");
    byId("updated").textContent = `Updated ${time(last)}`;
  } catch {
    document.body.classList.add("stale");
    byId("updated").textContent = last
      ? `No answer from the NAS. These values are from ${time(last)}.`
      : "No answer from the NAS. Trying again.";
  } finally {
    clearTimeout(limit);
  }
  // A page in the background asks for nothing, which leaves the NAS idle.
  if (!document.hidden) timer = setTimeout(refresh, interval * 1000);
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) clearTimeout(timer);
  else refresh();
});

const theme = byId("theme");
function applyTheme(value) {
  if (value) document.documentElement.dataset.theme = value;
  else delete document.documentElement.dataset.theme;
  theme.value = value;
}
theme.addEventListener("change", () => {
  applyTheme(theme.value);
  try {
    localStorage.setItem("theme", theme.value);
  } catch {
    // Private windows may refuse; the choice then lasts until the page is closed.
  }
});
let remembered = "";
try {
  remembered = localStorage.getItem("theme") ?? "";
} catch {
  // Same as above.
}
applyTheme(["light", "dark"].includes(remembered) ? remembered : "");
refresh();
