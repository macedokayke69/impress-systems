// Impress Systems — lógica da interface de pesquisa.

const form = document.getElementById("search-form");
const input = document.getElementById("q");
const resultsEl = document.getElementById("results");
const emptyEl = document.getElementById("empty");
const emptyText = document.getElementById("empty-text");
const statusEl = document.getElementById("status");
const filtersEl = document.getElementById("filters");

const SOURCE_ORDER = ["printables", "makerworld", "thingiverse", "myminifactory", "cults3d"];
const activeSources = new Set(); // vazio = todas

// ---------- filtros ----------

function renderFilters(sources) {
  filtersEl.innerHTML = "";
  sources.forEach((source) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.textContent = source.label;
    chip.setAttribute("aria-pressed", String(activeSources.has(source.key)));
    chip.title = source.configured ? source.notes : source.notes + " (sem chave configurada)";
    chip.addEventListener("click", () => {
      if (activeSources.has(source.key)) activeSources.delete(source.key);
      else activeSources.add(source.key);
      chip.setAttribute("aria-pressed", String(activeSources.has(source.key)));
      if (input.value.trim().length >= 2) runSearch(input.value.trim());
    });
    filtersEl.appendChild(chip);
  });
}

async function loadSources() {
  try {
    const response = await fetch("/api/sources");
    const data = await response.json();
    const ordered = SOURCE_ORDER
      .map((key) => data.sources.find((s) => s.key === key))
      .filter(Boolean);
    renderFilters(ordered);
  } catch {
    /* a pesquisa funciona mesmo sem a lista de filtros */
  }
}

// ---------- apresentação ----------

function formatNumber(value) {
  if (value === null || value === undefined) return null;
  if (value >= 1000) return (value / 1000).toFixed(value >= 10000 ? 0 : 1).replace(".", ",") + " mil";
  return String(value);
}

function card(model, label) {
  const article = document.createElement("article");
  article.className = "card";

  const thumb = document.createElement("div");
  thumb.className = "thumb";

  const tag = document.createElement("span");
  tag.className = "source-tag";
  tag.textContent = label || model.source;

  if (model.image) {
    const img = document.createElement("img");
    img.src = model.image;
    img.alt = model.title;
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", () => {
      img.remove();
      thumb.appendChild(placeholder(model.title));
    });
    thumb.appendChild(img);
  } else {
    thumb.appendChild(placeholder(model.title));
  }
  thumb.appendChild(tag);

  const body = document.createElement("div");
  body.className = "card-body";

  const title = document.createElement("h3");
  title.textContent = model.title;

  const meta = document.createElement("div");
  meta.className = "meta";
  const parts = [];
  if (model.author) parts.push("por " + model.author);
  const downloads = formatNumber(model.downloads);
  if (downloads) parts.push(downloads + " downloads");
  const likes = formatNumber(model.likes);
  if (likes) parts.push(likes + " gostos");
  if (model.category) parts.push(model.category);
  meta.textContent = parts.join(" · ");

  const footer = document.createElement("div");
  footer.className = "card-footer";

  const license = document.createElement("span");
  license.className = "license";
  license.textContent = model.license || "licença não indicada";

  const open = document.createElement("a");
  open.className = "open";
  open.href = model.url;
  open.target = "_blank";
  open.rel = "noopener noreferrer";
  open.textContent = "Abrir ↗";

  footer.append(license, open);
  body.append(title, meta, footer);
  article.append(thumb, body);
  return article;
}

function placeholder(title) {
  const span = document.createElement("span");
  span.className = "ph";
  span.textContent = (title || "?")
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word[0])
    .join("")
    .toUpperCase();
  return span;
}

function renderStatus(sources) {
  statusEl.innerHTML = "";
  statusEl.hidden = false;
  sources.forEach((source) => {
    const badge = document.createElement("span");
    if (source.status === "ok") {
      badge.className = "badge ok";
      badge.textContent = `${source.label}: ${source.count} · ${source.took_ms} ms`;
    } else if (source.status === "not_configured") {
      badge.className = "badge warn";
      badge.textContent = `${source.label}: sem chave configurada`;
    } else {
      badge.className = "badge error";
      badge.textContent = `${source.label}: ${source.error}`;
    }
    statusEl.appendChild(badge);
  });
}

function showSkeletons(count) {
  resultsEl.innerHTML = "";
  emptyEl.hidden = true;
  for (let i = 0; i < count; i += 1) {
    const div = document.createElement("div");
    div.className = "skeleton";
    resultsEl.appendChild(div);
  }
}

// ---------- pesquisa ----------

async function runSearch(query) {
  const button = form.querySelector("button");
  button.disabled = true;
  showSkeletons(8);

  const params = new URLSearchParams({ q: query, limit: "12" });
  if (activeSources.size > 0) params.set("sources", [...activeSources].join(","));

  try {
    const response = await fetch("/api/search?" + params.toString());
    if (!response.ok) throw new Error("A pesquisa falhou (HTTP " + response.status + ").");
    const data = await response.json();

    const labels = Object.fromEntries(data.sources.map((s) => [s.key, s.label]));
    resultsEl.innerHTML = "";
    data.results.forEach((model) => resultsEl.appendChild(card(model, labels[model.source])));
    renderStatus(data.sources);

    emptyEl.hidden = data.results.length > 0;
    emptyText.textContent =
      data.sources.every((s) => s.status !== "ok")
        ? "Nenhum repositório respondeu. Verifica a ligação à Internet ou as chaves no ficheiro .env."
        : `Sem resultados para “${query}”. Tenta outra palavra.`;
  } catch (error) {
    resultsEl.innerHTML = "";
    emptyEl.hidden = false;
    emptyText.textContent = error.message + " O servidor está a correr em localhost:8000?";
    statusEl.hidden = true;
  } finally {
    button.disabled = false;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const query = input.value.trim();
  if (query.length >= 2) runSearch(query);
});

loadSources();
