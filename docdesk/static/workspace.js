"use strict";

const get = (id) => document.getElementById(id);
const create = (tag, text) => {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  return element;
};

async function api(path, options) {
  const response = await fetch(path, options);
  if (response.status === 204) return;
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed.");
  return data;
}

function status(id, text = "", failed = false) {
  get(id).textContent = text;
  get(id).toggleAttribute("data-error", failed);
}

function upload(file, sheet) {
  const data = new FormData();
  data.set("file", file);
  if (sheet !== undefined) data.set("sheet", sheet);
  return { method: "POST", body: data };
}

function showView() {
  const active = location.hash === "#excel" ? "excel" : "pdf";
  for (const view of ["pdf", "excel"]) {
    get(view).hidden = view !== active;
    const link = document.querySelector(`nav a[href="#${view}"]`);
    if (view === active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

window.addEventListener("hashchange", showView);
showView();

const documents = get("document");
const questionForm = get("question-form");
const history = get("conversation");
const empty = get("empty");
const sessions = new Map();
let queryBusy = false;

function selectDocument() {
  const active = documents.value;
  history.replaceChildren(...(sessions.get(active) || [empty]));
  empty.querySelector("h3").textContent = active ? "Ready for a question" : "Start with a PDF";
  empty.querySelector("p").textContent = active
    ? "Ask a question or find matching passages in the selected PDF."
    : "Upload a document or load the example from the library.";
  get("remove-pdf").disabled = !active;
  for (const button of questionForm.querySelectorAll("button")) button.disabled = !active || queryBusy;
}

async function refreshLibrary(preferred = documents.value) {
  const items = await api("/api/documents");
  documents.replaceChildren(...(items.length
    ? items.map(({ id, name }) => new Option(name, id))
    : [new Option("No PDFs yet", "")]));
  if (items.some(({ id }) => id === preferred)) documents.value = preferred;
  selectDocument();
}

let libraryBusy = false;
async function editLibrary(action, working, finished) {
  if (libraryBusy) return;
  libraryBusy = true;
  status("library-status", working);
  try {
    const item = await action();
    await refreshLibrary(item?.id);
    status("library-status", finished);
  } catch (error) {
    status("library-status", error.message, true);
  } finally {
    libraryBusy = false;
  }
}

documents.addEventListener("change", selectDocument);
get("pdf-upload").addEventListener("submit", (event) => {
  event.preventDefault();
  const file = get("pdf-file").files[0];
  if (file) editLibrary(() => api("/api/documents", upload(file)), "Reading PDF…", "PDF added to your library.");
});
get("demo-pdf").addEventListener("click", () => editLibrary(
  () => api("/api/documents/example", { method: "POST" }), "Loading example…", "Example PDF ready.",
));
get("remove-pdf").addEventListener("click", () => {
  const id = documents.value;
  if (!id || !window.confirm("Remove the selected PDF and its saved index?")) return;
  editLibrary(async () => {
    await api(`/api/documents/${encodeURIComponent(id)}`, { method: "DELETE" });
    sessions.delete(id);
  }, "Removing PDF…", "PDF removed.");
});

get("engine").addEventListener("change", () => {
  get("engine-note").textContent = get("engine").value === "gemini"
    ? "Gemini receives PDF excerpts and your question to create a cited answer."
    : "Local search returns excerpts directly from the PDF.";
});

questionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = documents.value;
  const input = get("question");
  const question = input.value.trim();
  if (!id || !question || queryBusy) return;
  const operation = event.submitter?.value || "answer";
  queryBusy = true;
  selectDocument();
  status("question-status", "Searching the PDF…");
  try {
    const result = await api("/api/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document_id: id, question, operation, engine: get("engine").value }),
    });
    const turn = create("article");
    turn.className = "turn";
    turn.append(create("h3", question), create("p", result.answer ?? (
      result.sources.length ? "Matching passages are listed below." : "No matching passages were found."
    )));
    result.sources.forEach((source, index) => {
      const detail = create("details");
      detail.append(create("summary", `[${index + 1}] Page ${source.page}`), create("p", source.text));
      turn.append(detail);
    });
    if ([...documents.options].some(({ value }) => value === id)) {
      sessions.set(id, [...(sessions.get(id) || []), turn]);
    }
    if (input.value.trim() === question) input.value = "";
    status("question-status", "Search complete.");
  } catch (error) {
    status("question-status", error.message, true);
  } finally {
    queryBusy = false;
    selectDocument();
    history.scrollTop = history.scrollHeight;
  }
});

const sheet = get("sheet");
let openedWorkbook;
let workbookBusy = false;

function columnName(index) {
  const letter = String.fromCharCode(65 + index % 26);
  return index < 26 ? letter : columnName(Math.floor(index / 26) - 1) + letter;
}

function renderSheet(data) {
  sheet.replaceChildren(...data.sheets.map((name) => new Option(name, name)));
  sheet.value = data.sheet;
  get("sheet-title").textContent = data.sheet;
  const panel = get("sheet-preview");
  panel.replaceChildren();
  get("row-limit").textContent = data.truncated ? "Showing up to 50 rows and 40 columns." : "";
  if (!data.rows.some((row) => row.some((value) => value !== null))) {
    panel.append(create("p", "This worksheet is empty."));
    return;
  }
  const table = create("table");
  table.setAttribute("aria-label", data.sheet);
  const header = table.createTHead().insertRow();
  const corner = create("th", "Row");
  corner.scope = "col";
  header.append(corner);
  const width = Math.max(...data.rows.map((row) => row.length));
  for (let index = 0; index < width; index += 1) {
    const heading = create("th", columnName(index));
    heading.scope = "col";
    header.append(heading);
  }
  const body = table.createTBody();
  data.rows.forEach((values, index) => {
    const row = body.insertRow();
    const number = create("th", index + 1);
    number.scope = "row";
    row.append(number);
    for (let col = 0; col < width; col += 1) {
      row.append(create("td", values[col] ?? ""));
    }
  });
  panel.append(table);
}

async function openWorkbook(file, selection) {
  if (workbookBusy) return;
  const previous = get("sheet-title").textContent;
  workbookBusy = true;
  sheet.disabled = true;
  status("workbook-status", "Reading workbook…");
  try {
    const data = file
      ? await api("/api/workbooks/preview", upload(file, selection))
      : await api(`/api/workbooks/example${selection ? `?sheet=${encodeURIComponent(selection)}` : ""}`);
    openedWorkbook = file;
    renderSheet(data);
    status("workbook-status", file ? file.name : "Example workbook");
  } catch (error) {
    if (sheet.options.length) sheet.value = previous;
    status("workbook-status", error.message, true);
  } finally {
    workbookBusy = false;
    sheet.disabled = !sheet.options.length;
  }
}

get("workbook-upload").addEventListener("submit", (event) => {
  event.preventDefault();
  const file = get("workbook-file").files[0];
  if (file) openWorkbook(file);
});
get("demo-workbook").addEventListener("click", () => openWorkbook());
sheet.addEventListener("change", () => openWorkbook(openedWorkbook, sheet.value));
refreshLibrary().catch((error) => status("library-status", error.message, true));
