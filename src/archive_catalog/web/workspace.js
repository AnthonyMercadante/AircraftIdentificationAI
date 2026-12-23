"use strict";
// All catalog text is added with textContent, never as HTML.
(() => {
  const { catalog, summary, study } = window.ARCHIVE;
  const records = catalog.records;
  const FIELDS = ["description", "number", "date", "place", "credit", "caption"];
  const RIGHTS = { approved: "Approved", restricted: "Restricted", unknown: "No rights decision" };
  const key = "archive-review:" + location.pathname;
  const $ = (id) => document.getElementById(id);
  let current = null;
  let year = "";
  let decisions = [];

  const el = (tag, props = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (name in node) node[name] = value;
      else node.setAttribute(name, value);
    }
    node.append(...children.filter((child) => child !== null && child !== ""));
    return node;
  };
  const say = (text) => { $("message").textContent = text; };

  try {
    const saved = JSON.parse(localStorage.getItem(key) || "{}");
    if (Array.isArray(saved.decisions)) decisions = saved.decisions;
    $("reviewer").value = saved.reviewer || "";
  } catch { say("Earlier decisions could not be read from this browser."); }

  const store = () => {
    try {
      localStorage.setItem(key, JSON.stringify({ decisions, reviewer: $("reviewer").value.trim() }));
      return true;
    } catch { return false; }
  };

  const history = (number) => decisions.filter((item) => item.number === number);
  const latest = (number, field) => history(number).filter((item) => item.field === field).at(-1);
  const isFinal = (item) => item && (item.action === "accept" || item.action === "correct");
  const recordYear = (record) => {
    const reviewed = latest(record.number, "date");
    const text = isFinal(reviewed) ? reviewed.value : record.fields.date || "";
    return (text.match(/\b(1[89]|20)\d\d\b/) || [""])[0];
  };
  const suggestions = (record, field) => {
    const seen = new Set();
    return record.scans.flatMap((scan) => scan.suggestions
      .filter((item) => item.field === field && item.value && !seen.has(item.value) && seen.add(item.value))
      .map((item) => ({ ...item, path: scan.path })));
  };

  const TESTS = {
    all: () => true,
    needs_review: (record) => record.status === "needs_review",
    matched: (record) => record.status === "matched",
    suggested: (record) => FIELDS.some((field) => suggestions(record, field).length),
    decided: (record) => history(record.number).length > 0,
    deferred: (record) => FIELDS.some((field) => latest(record.number, field)?.action === "defer"),
    duplicates: (record) => record.scans.some((scan) => scan.same_file_as.length),
    restricted: (record) => record.rights.status === "restricted",
    no_rights: (record) => record.rights.status === "unknown",
  };
  const searchable = (record) => JSON.stringify([record.number, record.description, record.fields,
    record.scans.map((scan) => [scan.path, scan.suggestions.map((item) => item.value)]),
    history(record.number).map((item) => item.value)]).toLowerCase();

  function visible(ignoreYear = false) {
    const words = $("search").value.toLowerCase().split(/\s+/).filter(Boolean);
    const test = TESTS[$("filter").value];
    const group = $("collection").value;
    return records.filter((record) => test(record)
      && (!group || record.collections.includes(group))
      && (ignoreYear || !year || recordYear(record).slice(0, 3) + "0" === year)
      && words.every((word) => searchable(record).includes(word)));
  }

  function drawList() {
    const counts = {};
    for (const record of visible(true)) {
      const found = recordYear(record);
      if (found) counts[found.slice(0, 3) + "0"] = (counts[found.slice(0, 3) + "0"] || 0) + 1;
    }
    if (year && !counts[year]) counts[year] = 0;
    const most = Math.max(1, ...Object.values(counts));
    $("timeline").querySelector("div").replaceChildren(...Object.keys(counts).sort().map((decade) => {
      const bar = el("span");
      bar.style.height = `${4 + 44 * counts[decade] / most}px`;
      return el("button", {
        type: "button", "aria-pressed": String(year === decade),
        "aria-label": `${decade}s, ${counts[decade]} records`,
        onclick: () => {
          year = year === decade ? "" : decade;
          drawList();
          $("timeline").querySelector(`[aria-label^="${decade}s"]`)?.focus();
        },
      }, bar, `${decade}s`);
    }));

    const shown = visible();
    $("count").textContent = `${shown.length} of ${records.length} records`;
    $("list").replaceChildren(...shown.map((record) => {
      const open = record.status === "needs_review";
      const button = el("button", { type: "button", onclick: () => show(record.number, true) },
        record.number, el("small", {}, record.description || "No description"),
        open ? el("small", { className: "open" }, "Needs review") : null);
      if (record.number === current) button.setAttribute("aria-current", "true");
      return el("li", {}, button);
    }));
  }

  function decide(record, field, action, value, focusId) {
    const reviewer = $("reviewer").value.trim();
    if (!reviewer) {
      say("Enter a reviewer name first.");
      $("reviewer").focus();
      return;
    }
    if (action === "correct" && !value.trim()) {
      say("Type the correct value first.");
      $(`${field}-value`).focus();
      return;
    }
    decisions.push({ number: record.number, field, action, value: value.trim(), reviewer, at: new Date().toISOString() });
    const kept = store();
    show(record.number);
    drawList();
    say(kept ? `${record.number} ${field}: ${action} recorded.`
      : "Recorded on this page only. The browser refused to store it, so save your decisions before leaving.");
    $(focusId)?.focus();
  }

  function scanView(record) {
    const box = el("div");
    record.scans.forEach((scan, index) => {
      const place = record.scans.length > 1 ? `, scan ${index + 1} of ${record.scans.length}` : "";
      const label = `${record.number}${scan.side ? `, ${scan.side}` : ""}${place}`;
      if (!scan.preview) {
        const why = record.rights.status === "approved" ? "This scan has no preview. See the notes above."
          : "No preview was made, because this record is not approved for use.";
        box.append(el("p", { className: "none" }, `${label}: ${why}`));
      } else {
        const image = el("img", { src: scan.preview, alt: `Scan of ${label}`, draggable: false });
        const view = el("div", { className: "view", tabIndex: 0, role: "region", "aria-label": `Scan of ${label}. Scroll to move.` }, image);
        const level = el("output", {}, "100%");
        let zoom = 1;
        const set = (next) => {
          const x = (view.scrollLeft + view.clientWidth / 2) / view.scrollWidth;
          const y = (view.scrollTop + view.clientHeight / 2) / view.scrollHeight;
          zoom = Math.min(5, Math.max(1, next));
          image.style.width = `${zoom * 100}%`;
          view.scrollLeft = x * view.scrollWidth - view.clientWidth / 2;
          view.scrollTop = y * view.scrollHeight - view.clientHeight / 2;
          level.textContent = `${Math.round(zoom * 100)}%`;
        };
        view.onpointerdown = (event) => {
          if (event.pointerType !== "mouse" || event.button) return;
          const start = [event.clientX + view.scrollLeft, event.clientY + view.scrollTop];
          view.setPointerCapture(event.pointerId);
          view.onpointermove = (move) => {
            view.scrollLeft = start[0] - move.clientX;
            view.scrollTop = start[1] - move.clientY;
          };
          view.onpointerup = view.onpointercancel = () => { view.onpointermove = null; };
        };
        const tool = (text, name, action) => el("button", { type: "button", "aria-label": `${name}, ${label}`, onclick: action }, text);
        box.append(view, el("div", { className: "tools" }, tool("−", "Zoom out", () => set(zoom - 0.5)),
          tool("+", "Zoom in", () => set(zoom + 0.5)), tool("Fit", "Fit to width", () => set(1)), level));
      }
      box.append(el("p", { className: "soft" }, scan.path));
      if (scan.same_file_as.length) box.append(el("p", {}, `Identical file: ${scan.same_file_as.join(", ")}`));
    });
    return record.scans.length ? box : el("p", { className: "none" }, "No scan has this number.");
  }

  function fieldView(record, field) {
    const offers = field === "description"
      ? (record.description ? [{ value: record.description }] : []) : suggestions(record, field);
    const known = record.fields[field];
    const last = latest(record.number, field);
    const id = `${field}-value`;
    const box = el("section", { className: "field" }, el("h3", { id: `${field}-name` }, field[0].toUpperCase() + field.slice(1)));
    if (known) box.append(el("p", {}, `Catalog: ${known}`));
    offers.forEach((offer, index) => {
      const accept = `${field}-accept-${index}`;
      box.append(el("p", {}, `${field === "description" ? "Catalog" : "Suggested"}: ${offer.value}`),
        offer.evidence ? el("blockquote", { className: "soft" }, offer.evidence) : "",
        offer.path ? el("p", { className: "soft" }, `Read by ${offer.provider} from ${offer.path}`) : "",
        el("div", { className: "actions" },
          el("button", { type: "button", id: accept, "aria-label": `Accept ${field}: ${offer.value}`, onclick: () => decide(record, field, "accept", offer.value, accept) }, "Accept"),
          el("button", { type: "button", id: `${accept}-no`, "aria-label": `Reject ${field}: ${offer.value}`, onclick: () => decide(record, field, "reject", offer.value, `${accept}-no`) }, "Reject")));
    });
    if (!known && !offers.length) box.append(el("p", { className: "soft" }, "Unknown"));
    if (isFinal(last)) box.append(el("p", { className: "final" }, `Reviewed: ${last.value}`));
    else if (last) box.append(el("p", { className: "final" }, last.action === "defer" ? "Deferred" : `Rejected: ${last.value}`));
    box.append(el("details", {}, el("summary", {}, "Correct or defer"), el("div", { className: "actions" },
      el("input", { id, "aria-label": `Correct ${field}`, value: isFinal(last) ? last.value : known || offers[0]?.value || "" }),
      el("button", { type: "button", onclick: () => decide(record, field, "correct", $(id).value, `${field}-name`) }, "Save correction"),
      el("button", { type: "button", onclick: () => decide(record, field, "defer", "", `${field}-name`) }, "Defer"))));
    return box;
  }

  function rowTable(title, rows) {
    return el("section", {}, el("h3", {}, title), ...rows.map((source) => el("details", { open: rows.length > 1 },
      el("summary", {}, `${source.reference} (${source.number})`),
      el("div", { className: "scroll" }, el("table", {}, el("tbody", {}, ...Object.entries(source.raw)
        .filter(([, value]) => value).map(([name, value]) => el("tr", {}, el("th", { scope: "row" }, name), el("td", {}, value)))))))));
  }

  function show(number, focus = false) {
    const record = records.find((item) => item.number === number);
    if (!record) return;
    current = number;
    const past = history(number);
    const rights = [RIGHTS[record.rights.status], record.rights.note, record.rights.credit && `Credit: ${record.rights.credit}`].filter(Boolean).join(". ");
    $("record").replaceChildren(
      el("div", {}, el("h2", {}, record.number), el("p", { className: "soft" }, rights)),
      record.issues.length ? el("ul", { className: "issues", "aria-label": "Needs review" }, ...record.issues.map((text) => el("li", {}, text))) : "",
      el("div", { className: "pair" }, scanView(record), el("div", {}, ...FIELDS.map((field) => fieldView(record, field)))),
      record.sources.length ? rowTable("Original catalog rows", record.sources) : "",
      record.leads.length ? rowTable("Rows that might belong here", record.leads) : "",
      past.length ? el("section", {}, el("h3", {}, "History"), el("ol", {}, ...past.map((item) => el("li", {},
        `${new Date(item.at).toLocaleString()}, ${item.reviewer}: ${item.action} ${item.field}${item.value ? ` “${item.value}”` : ""}`)))) : "");
    document.querySelectorAll("#list [aria-current]").forEach((node) => node.removeAttribute("aria-current"));
    [...document.querySelectorAll("#list button")].find((node) => node.firstChild.data === number)?.setAttribute("aria-current", "true");
    try { window.history.replaceState(null, "", "#" + encodeURIComponent(number)); } catch { /* Some browsers block this for local files. */ }
    if (focus) {
      say("");
      $("record").focus({ preventScroll: true });
      if ($("record").getBoundingClientRect().top < 0 || innerWidth <= 760) $("record").scrollIntoView();
    }
  }

  function reviewedCatalog() {
    return { ...catalog, records: records.map((record) => {
      const reviewed = {};
      for (const field of FIELDS) {
        const last = latest(record.number, field);
        if (isFinal(last)) reviewed[field] = { value: last.value, reviewer: last.reviewer };
      }
      return { ...record, reviewed, history: history(record.number) };
    }) };
  }
  // A leading quote stops spreadsheet programs from running text as a formula.
  const cell = (value) => `"${String(value ?? "").replace(/^[=+\-@\t\r]/, "'$&").replace(/"/g, '""')}"`;
  const EXPORTS = {
    decisions: () => ["decisions.jsonl", decisions.map((item) => JSON.stringify(item) + "\n").join("")],
    json: () => ["catalog.reviewed.json", JSON.stringify(reviewedCatalog(), null, 2) + "\n"],
    csv: () => ["catalog.reviewed.csv", [["number", "status", "rights", "original_description", ...FIELDS.map((field) => `reviewed_${field}`)],
      ...reviewedCatalog().records.map((record) => [record.number, record.status, record.rights.status, record.description,
        ...FIELDS.map((field) => record.reviewed[field]?.value)])].map((row) => row.map(cell).join(",") + "\n").join("")],
  };
  document.querySelectorAll("[data-export]").forEach((button) => {
    button.onclick = () => {
      const [name, text] = EXPORTS[button.dataset.export]();
      const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
      el("a", { href: url, download: name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      say(`${name} saved.`);
    };
  });

  function drawStudy() {
    if (!study) return;
    const names = { ocr_rules: "OCR and rules", model: "Local vision model", model_checked: "Model, checked against OCR text", rules_then_model: "Rules first, then checked model" };
    $("study").hidden = false;
    $("study").querySelector("div").append(
      el("p", {}, `Measured on ${study.cards} invented cards, not on museum scans.`),
      el("div", { className: "scroll" }, el("table", {},
        el("thead", {}, el("tr", {}, ...["Method", "Correct", "Wrong", "Missed", "Filled in when absent", "Fixes per card"].map((text) => el("th", { scope: "col" }, text)))),
        el("tbody", {}, ...Object.entries(study.methods).map(([name, item]) => el("tr", {}, el("th", { scope: "row" }, names[name] || name),
          ...[`${item.right} of ${item.stated}`, item.wrong, item.missed, `${item.absent - item.abstained} of ${item.absent}`, item.fixes_per_card].map((value) => el("td", {}, String(value)))))))));
  }

  $("summary").append(...Object.entries(summary).map(([name, count]) => el("div", {}, el("dt", {}, name), el("dd", {}, String(count)))));
  const loose = [...catalog.unassigned_scans.map((item) => `${item.path}: ${item.note}`), ...catalog.unreadable_rows.map((item) => `${item.reference}: ${item.note}`)];
  if (loose.length) $("loose").append(el("h3", {}, "Items without a usable number"), el("ul", {}, ...loose.map((text) => el("li", {}, text))));
  drawStudy();
  $("collection").append(...[...new Set(records.flatMap((record) => record.collections))].sort()
    .map((name) => el("option", { value: name }, name)));
  $("search").oninput = $("filter").onchange = $("collection").onchange = drawList;
  $("reviewer").onchange = store;
  drawList();
  const wanted = decodeURIComponent(location.hash.slice(1));
  show(records.some((record) => record.number === wanted) ? wanted : records[0]?.number);
})();
