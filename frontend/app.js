const $ = (sel) => document.querySelector(sel);

// fetch wrapper: sends JSON and turns HTTP errors into exceptions carrying the backend message
async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Erro ${res.status}`);
  return data;
}

// Show only the form for the current login step
function showStep(step) {
  for (const s of ["phone", "code", "password"]) $(`#form-${s}`).hidden = s !== step;
  $("#login-error").textContent = "";
  $(`#form-${step} input`)?.focus();
}

async function loadStatus() {
  const badge = $("#badge");
  try {
    const s = await api("/api/status");
    if (s.error) { badge.textContent = "erro"; badge.className = "badge err"; }
    else if (s.authorized) { badge.textContent = "logado"; badge.className = "badge ok"; }
    else if (s.connected) { badge.textContent = "não logado"; badge.className = "badge warn"; }
    else { badge.textContent = "desconectado"; badge.className = "badge err"; }

    $("#status").innerHTML = `
      <dt>Conectado ao Telegram</dt><dd>${s.connected ? "sim" : "não"}</dd>
      <dt>Autenticado</dt><dd>${s.authorized ? "sim" : "não"}</dd>
      <dt>Pasta de downloads</dt><dd><code>${s.download_dir}</code></dd>
      ${s.error ? `<dt>Erro</dt><dd class="error">${s.error}</dd>` : ""}`;

    // Decide which screen to show
    $("#login").hidden = !s.connected || s.authorized;
    $("#home").hidden = !s.authorized;
    $("#logout").hidden = !s.authorized;
    if (s.authorized) {
      const me = await api("/api/auth/me");
      $("#user").textContent = me.user.username ? `@${me.user.username}` : me.user.name;
      if (!dialogsLoaded) { dialogsLoaded = true; connectEvents(); await loadFolders(); await loadDialogs(); }
    } else {
      $("#user").textContent = "";
      dialogsLoaded = false;
    }
  } catch (e) {
    badge.textContent = "servidor fora";
    badge.className = "badge err";
    $("#status").innerHTML = `<dd class="error">${e.message}</dd>`;
  }
}

// Wrap each submit: prevent reload, disable the button and show errors
function onSubmit(form, handler) {
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const btn = form.querySelector("button[type=submit]");
    btn.disabled = true;
    $("#login-error").textContent = "";
    try { await handler(new FormData(form)); }
    catch (e) { $("#login-error").textContent = e.message; }
    finally { btn.disabled = false; }
  });
}

onSubmit($("#form-phone"), async (fd) => {
  await api("/api/auth/send-code", { phone: fd.get("phone") });
  showStep("code");
});

onSubmit($("#form-code"), async (fd) => {
  const r = await api("/api/auth/sign-in", { code: fd.get("code") });
  if (r.needs_password) return showStep("password");
  await loadStatus();
});

onSubmit($("#form-password"), async (fd) => {
  await api("/api/auth/password", { password: fd.get("password") });
  $("#form-password").reset(); // do not leave the password in the field
  await loadStatus();
});

$("#back").addEventListener("click", () => showStep("phone"));
$("#refresh").addEventListener("click", loadStatus);
$("#logout").addEventListener("click", async () => {
  if (!confirm("Encerrar a sessão deste app no Telegram?")) return;
  await api("/api/auth/logout", {});
  showStep("phone");
  await loadStatus();
});

// ---------- Groups and channels ----------
let dialogsLoaded = false;
let selectedDialog = null;

// Escape Telegram text before putting it in HTML (titles may contain < > &)
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const fmtNum = (n) => (n == null ? "—" : n.toLocaleString("pt-BR"));

async function loadFolders(refresh = false) {
  const folders = await api(`/api/folders?refresh=${refresh}`);
  const sel = $("#dlg-folder");
  const current = sel.value;
  sel.innerHTML = `<option value="">Todas as pastas</option>` + folders
    .filter((f) => !f.rule_based || f.count) // rule-only folders cannot filter anything here
    .map((f) => `<option value="${f.id}">${esc(f.title)} (${f.count})</option>`).join("");
  sel.value = current;
}

async function loadDialogs(refresh = false) {
  const params = new URLSearchParams({ q: $("#dlg-search").value, refresh });
  if ($("#dlg-folder").value) params.set("folder", $("#dlg-folder").value);
  const list = $("#dlg-list");
  list.innerHTML = `<li class="muted">carregando…</li>`;
  try {
    const data = await api(`/api/dialogs?${params}`);
    const items = $("#dlg-archived").checked ? data.items : data.items.filter((d) => !d.archived);
    $("#dlg-count").textContent = `(${items.length})`;
    list.innerHTML = items.map((d) => `
      <li data-id="${d.id}" class="${selectedDialog === d.id ? "sel" : ""}">
        <span class="title">${esc(d.title)}</span>
        <span class="tag">${d.kind}</span>
        ${d.archived ? `<span class="tag">arquivado</span>` : ""}
        <span class="meta">${d.username ? "@" + esc(d.username) + " · " : ""}${fmtNum(d.members)} membros</span>
      </li>`).join("") || `<li class="muted">nada encontrado</li>`;
  } catch (e) {
    list.innerHTML = `<li class="error">${esc(e.message)}</li>`;
  }
}

// Debounced search: wait 300 ms after the last keystroke before calling the API
let searchTimer;
$("#dlg-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadDialogs(), 300);
});
$("#dlg-folder").addEventListener("change", () => loadDialogs());
$("#dlg-archived").addEventListener("change", () => loadDialogs());
$("#dlg-refresh").addEventListener("click", async () => { await loadFolders(true); await loadDialogs(true); });

// Click an item: select it and open its video list
$("#dlg-list").addEventListener("click", (ev) => {
  const li = ev.target.closest("li[data-id]");
  if (!li) return;
  selectedDialog = Number(li.dataset.id);
  document.querySelectorAll("#dlg-list li.sel").forEach((x) => x.classList.remove("sel"));
  li.classList.add("sel");
  openVideos(selectedDialog, li.querySelector(".title").textContent);
});

// ---------- Videos of a chat ----------
// Current list state; reset whenever the chat or the order changes
// downloadedCount: whole chat, from the server, then bumped live by finished jobs
const vid = { dialogId: null, items: [], nextOffset: null, total: null, videoTotal: 0, downloadedCount: 0,
  selected: new Set() };

function fmtSize(bytes) {
  if (bytes == null) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i++; }
  return `${bytes.toFixed(i ? 1 : 0)} ${units[i]}`;
}

function fmtDuration(sec) {
  if (sec == null) return "—";
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

function openVideos(dialogId, title) {
  Object.assign(vid, { dialogId, items: [], nextOffset: null, total: null, videoTotal: 0, downloadedCount: 0 });
  vid.selected.clear();
  $("#vid-title").textContent = title;
  $("#vid-table tbody").innerHTML = "";
  $("#videos").hidden = false;
  $("#videos").scrollIntoView({ behavior: "smooth" });
  loadVideos();
}

async function loadVideos() {
  const dialogId = vid.dialogId;
  const params = new URLSearchParams({
    kind: $("#vid-kind").value, order: $("#vid-order").value, strategy: $("#vid-strategy").value, limit: 100,
  });
  if (vid.nextOffset) params.set("offset_id", vid.nextOffset);
  $("#vid-more").disabled = true;
  $("#vid-summary").textContent = "carregando…";
  try {
    const data = await api(`/api/dialogs/${dialogId}/videos?${params}`);
    if (dialogId !== vid.dialogId) return; // user switched chats mid-request
    if (data.total != null) vid.total = data.total;
    vid.videoTotal = data.video_total ?? 0;
    vid.downloadedCount = data.downloaded_count;
    const start = vid.items.length;
    vid.items.push(...data.items);
    vid.nextOffset = data.next_offset;
    appendRows(data.items, start);
    renderSummary();
    $("#vid-more").hidden = !vid.nextOffset;
  } catch (e) {
    $("#vid-summary").innerHTML = `<span class="error">${esc(e.message)}</span>`;
  } finally {
    $("#vid-more").disabled = false;
  }
}

function appendRows(items, start) {
  const html = items.map((v, i) => `
    <tr data-msg="${v.msg_id}" class="${v.downloaded ? "downloaded" : ""}">
      <td><input type="checkbox" ${vid.selected.has(v.msg_id) ? "checked" : ""}></td>
      <td class="num">${v.downloaded ? DONE_MARK : ""} ${start + i + 1}</td>
      <td class="kind">${v.kind === "video" ? "vídeo" : v.video_file ? "vídeo (arquivo)" : "documento"}</td>
      <td class="final"></td>
      <td class="orig">${v.file_name ? esc(v.file_name) : `<span class="muted">(sem nome)</span>`}</td>
      <td class="caption" title="${esc(v.caption)}">${esc(v.caption.split("\n")[0])}</td>
      <td class="num">${v.kind === "document" ? "" : fmtDuration(v.duration)}</td>
      <td class="num">${fmtSize(v.size)}</td>
      <td class="num">${new Date(v.date).toLocaleDateString("pt-BR")}</td>
    </tr>`).join("");
  $("#vid-table tbody").insertAdjacentHTML("beforeend", html);
  renderFinalNames();
  if (!vid.items.length) $("#vid-table tbody").innerHTML = `<tr><td colspan="9" class="muted">Nada deste tipo neste chat.</td></tr>`;
}

const DONE_MARK = `<span class="ok-mark" title="Já baixado (está no histórico ou na pasta do chat)">✓</span>`;

// Rows the user can see: "só não baixados" hides the downloaded ones
const isVisible = (v) => !($("#vid-only-new").checked && v.downloaded);

function renderSummary() {
  const loadedSize = vid.items.reduce((s, v) => s + (v.size || 0), 0);
  $("#vid-summary").textContent =
    `${vid.items.length} de ${vid.total ?? "?"} carregados · ${fmtSize(loadedSize)} · ` +
    `${vid.downloadedCount} de ${vid.total ?? "?"} baixados`;
  const selSize = vid.items.filter((v) => vid.selected.has(v.msg_id)).reduce((s, v) => s + (v.size || 0), 0);
  $("#vid-selected").textContent = vid.selected.size
    ? `${vid.selected.size} selecionados · ${fmtSize(selSize)}` : "";
  $("#vid-dl-selected").disabled = vid.selected.size === 0;
  $("#vid-dl-all").textContent = `Baixar todos do canal${vid.total ? ` (${vid.total})` : ""}`;
  const visible = vid.items.filter(isVisible);
  $("#vid-all").checked = visible.length > 0 && visible.every((v) => vid.selected.has(v.msg_id));
}

// Final-name preview. Mirrors services/naming.py (with_prefix + dedupe);
// the backend recomputes at download time, this is display only.
// Final names always end in an extension, so any ".abc" counts (like
// split_ext(name, any_ext=True) in naming.py).
function splitExt(name) {
  const m = name.match(/(\.[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*)$/);
  return m && m[1].length <= 9 ? [name.slice(0, m.index), m[1].toLowerCase()] : [name, ""];
}

// Order prefix preview (services/naming.py order_prefixes) from the loaded rows
// only, since the list never reads the whole chat: videos 001, 002...; each
// document takes the number of the video before it, 003.1, 003.2.
// - Oldest first: the loaded rows start at the chat's beginning, so it is exact.
// - Newest first: videos count down from the total; a document gets a number
//   only if its lesson (an older video) is loaded too.
// - "Documentos" alone: the videos are not loaded, so no prefix.
// The download recomputes the exact numbers over the whole chat.
function previewPrefixes() {
  const out = new Map();
  if ($("#vid-kind").value === "document") return out;
  const rows = [...vid.items].sort((a, b) => a.msg_id - b.msg_id);
  const width = Math.max(2, String(vid.videoTotal).length);
  const fromStart = $("#vid-order").value === "asc" || !vid.nextOffset; // nothing older is missing
  const loadedVideos = rows.filter((v) => v.kind === "video").length;
  let video = fromStart ? 0 : vid.videoTotal - loadedVideos;
  let doc = 0, known = fromStart; // known: the video before this row is loaded (or there is none)
  for (const v of rows) {
    if (v.kind === "video") {
      video += 1; doc = 0; known = true;
      out.set(v.msg_id, String(video).padStart(width, "0"));
    } else if (known) {
      doc += 1;
      out.set(v.msg_id, `${String(video).padStart(width, "0")}.${doc}`);
    }
  }
  return out;
}

function finalNames() {
  const used = new Set();
  const prefixes = $("#vid-prefix").checked ? previewPrefixes() : new Map();
  return vid.items.map((v) => {
    let name = v.name;
    if (prefixes.has(v.msg_id)) name = `${prefixes.get(v.msg_id)} - ${name}`;
    const [stem, ext] = splitExt(name);
    let candidate = name, n = 2;
    while (used.has(candidate.toLowerCase())) candidate = `${stem} (${n++})${ext}`;
    used.add(candidate.toLowerCase());
    return { name: candidate, dup: candidate !== name };
  });
}

function renderFinalNames() {
  const names = finalNames();
  document.querySelectorAll("#vid-table tbody tr[data-msg]").forEach((tr, i) => {
    const td = tr.querySelector("td.final");
    td.textContent = names[i].name;
    td.classList.toggle("dup", names[i].dup);
    td.title = names[i].dup ? "Nome repetido: ganhou um número no final" : "";
  });
}

// Selection: one listener on the table instead of one per checkbox
$("#vid-table tbody").addEventListener("change", (ev) => {
  const tr = ev.target.closest("tr[data-msg]");
  if (!tr) return;
  const id = Number(tr.dataset.msg);
  ev.target.checked ? vid.selected.add(id) : vid.selected.delete(id);
  renderSummary();
});

$("#vid-all").addEventListener("change", (ev) => {
  // Only the visible rows: with "só não baixados" on, hidden rows stay unselected
  const on = ev.target.checked;
  vid.items.filter(isVisible).forEach((v) => (on ? vid.selected.add(v.msg_id) : vid.selected.delete(v.msg_id)));
  syncCheckboxes();
  renderSummary();
});

function syncCheckboxes() {
  document.querySelectorAll("#vid-table tbody tr[data-msg]").forEach((tr) => {
    tr.querySelector("input[type=checkbox]").checked = vid.selected.has(Number(tr.dataset.msg));
  });
}

$("#vid-only-new").addEventListener("change", (ev) => {
  $("#vid-table").classList.toggle("only-new", ev.target.checked);
  // A hidden row must not stay selected, or it would be downloaded without being seen
  if (ev.target.checked) vid.items.filter((v) => v.downloaded).forEach((v) => vid.selected.delete(v.msg_id));
  syncCheckboxes();
  renderSummary();
});

// Show the ✓ as soon as a queued job of the open chat finishes
function markDownloaded(msgId) {
  const v = vid.items.find((x) => x.msg_id === msgId);
  if (v?.downloaded) return; // already counted
  if (v) {
    v.downloaded = true;
    vid.selected.delete(msgId);
    const tr = document.querySelector(`#vid-table tbody tr[data-msg="${msgId}"]`);
    tr.classList.add("downloaded");
    tr.querySelector("td.num").insertAdjacentHTML("afterbegin", `${DONE_MARK} `);
    tr.querySelector("input[type=checkbox]").checked = false;
  }
  vid.downloadedCount++; // also for rows not loaded yet: the server counts them too
  renderSummary();
}

$("#vid-more").addEventListener("click", loadVideos);
$("#vid-prefix").addEventListener("change", renderFinalNames);

// ---------- Downloads ----------
async function enqueue(msgIds) {
  const body = {
    dialog_id: vid.dialogId,
    strategy: $("#vid-strategy").value,
    prefix: $("#vid-prefix").checked,
    msg_ids: msgIds, // null = all
    redownload: $("#vid-redownload").checked,
    kind: $("#vid-kind").value,
  };
  $("#vid-dl-msg").textContent = "montando a fila (lendo a lista completa do canal)…";
  try {
    const r = await api("/api/downloads", body);
    $("#vid-dl-msg").textContent =
      `${r.queued} na fila` +
      (r.ignored ? `, ${r.ignored} já estavam na fila` : "") +
      (r.already_downloaded ? `, ${r.already_downloaded} já baixados (pulados)` : "") +
      ` → ${r.folder}`;
    vid.selected.clear();
    document.querySelectorAll("#vid-table tbody input[type=checkbox]").forEach((c) => (c.checked = false));
    renderSummary();
  } catch (e) {
    $("#vid-dl-msg").innerHTML = `<span class="error">${esc(e.message)}</span>`;
  }
}

$("#vid-dl-selected").addEventListener("click", () => enqueue([...vid.selected]));
$("#vid-dl-all").addEventListener("click", () => {
  const n = vid.total ?? "todos os";
  const what = { video: "vídeos", document: "documentos", all: "arquivos" }[$("#vid-kind").value];
  if (confirm(`Baixar ${n} ${what} de "${$("#vid-title").textContent}"?`)) enqueue(null);
});

const STATUS_LABEL = {
  queued: "na fila", downloading: "baixando", done: "pronto",
  skipped: "já existia", canceled: "cancelado", error: "erro",
};

// Last status seen for each job. Only a change seen live (queued/downloading ->
// done/skipped) updates the list: jobs that had finished before the page opened
// are already in the server's answer.
const lastStatus = new Map();

function trackFinishedJobs(jobs) {
  for (const j of jobs) {
    const before = lastStatus.get(j.id);
    lastStatus.set(j.id, j.status);
    const wasActive = before === "queued" || before === "downloading";
    if (wasActive && (j.status === "done" || j.status === "skipped") && j.dialog_id === vid.dialogId) {
      markDownloaded(j.msg_id);
    }
  }
}

function renderDownloads(state) {
  const { jobs, summary } = state;
  trackFinishedJobs(jobs);
  $("#downloads").hidden = jobs.length === 0;
  if (!jobs.length) return;

  const c = summary.counts;
  const parts = ["downloading", "queued", "done", "skipped", "error", "canceled"]
    .filter((k) => c[k]).map((k) => `${c[k]} ${STATUS_LABEL[k]}`);
  const speed = summary.speed ? ` · ${fmtSize(summary.speed)}/s` : "";
  $("#dl-summary").textContent =
    `${parts.join(" · ")} · ${fmtSize(summary.done_bytes)} de ${fmtSize(summary.total_bytes)}${speed}`;
  const pct = summary.total_bytes ? (100 * summary.done_bytes) / summary.total_bytes : 0;
  $("#dl-total-bar").style.width = `${pct.toFixed(1)}%`;

  // Order: downloading, queued, error, then the rest
  const rank = { downloading: 0, queued: 1, error: 2 };
  const sorted = [...jobs].sort((a, b) => (rank[a.status] ?? 3) - (rank[b.status] ?? 3) || a.id - b.id);

  $("#dl-list").innerHTML = sorted.map((j) => {
    const p = j.size ? (100 * j.downloaded) / j.size : 0;
    const active = j.status === "queued" || j.status === "downloading";
    return `
      <li class="st-${j.status}">
        <div class="row">
          <span class="name" title="${esc(j.path)}">${esc(j.name)}</span>
          <span class="tag">${STATUS_LABEL[j.status]}</span>
          ${active ? `<button class="link" data-cancel="${j.id}">cancelar</button>` : ""}
        </div>
        <div class="bar"><div style="width:${p.toFixed(1)}%"></div></div>
        <div class="meta">
          ${esc(j.dialog_title)} · ${fmtSize(j.downloaded)} / ${fmtSize(j.size)}
          ${j.status === "downloading" && j.speed ? ` · ${fmtSize(j.speed)}/s` : ""}
          ${j.error ? ` · <span class="${j.status === "error" ? "error" : ""}">${esc(j.error)}</span>` : ""}
        </div>
      </li>`;
  }).join("");
}

// EventSource reconnects by itself if the server restarts
function connectEvents() {
  const es = new EventSource("/api/downloads/events");
  es.onmessage = (ev) => renderDownloads(JSON.parse(ev.data));
  es.onerror = () => { es.close(); setTimeout(connectEvents, 3000); };
}

$("#dl-list").addEventListener("click", (ev) => {
  const id = ev.target.dataset.cancel;
  if (id) api(`/api/downloads/${id}/cancel`, {});
});
$("#dl-retry").addEventListener("click", () => api("/api/downloads/retry", {}));
$("#dl-clear").addEventListener("click", () => api("/api/downloads/clear", {}));
$("#dl-cancel-all").addEventListener("click", () => {
  if (confirm("Cancelar todos os downloads? Os arquivos parciais ficam guardados para retomar.")) {
    api("/api/downloads/cancel-all", {});
  }
});
$("#vid-strategy").addEventListener("change", () => vid.dialogId && openVideos(vid.dialogId, $("#vid-title").textContent));
$("#vid-order").addEventListener("change", () => vid.dialogId && openVideos(vid.dialogId, $("#vid-title").textContent));
$("#vid-kind").addEventListener("change", () => vid.dialogId && openVideos(vid.dialogId, $("#vid-title").textContent));

loadStatus();
