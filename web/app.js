// Magic Room — интерфейс
"use strict";

// Телефонная версия подключает свой «сервер» в самой странице и задаёт window.MR_MOBILE
const MOBILE = !!window.MR_MOBILE;

const S = {
  settings: { lang: "ru", theme: "vintage" },
  folders: [],
  open: {},           // раскрытые папки в дереве
  route: { name: "home" },
  dirty: false,
};

// ───── мелочи ─────
const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function t(key, ...args) {
  const d = I18N[S.settings.lang] || I18N.ru;
  let s = d[key] ?? I18N.ru[key] ?? key;
  if (Array.isArray(s)) return s;
  args.forEach((a, i) => (s = s.replace(`{${i}}`, a)));
  return s;
}
async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.json !== undefined) {
    o.method = o.method || "POST";
    o.headers = { "Content-Type": "application/json" };
    o.body = JSON.stringify(o.json);
    delete o.json;
  }
  const r = await fetch(path, o);
  let data = null;
  try { data = await r.json(); } catch (e) { /* пусто */ }
  if (!r.ok) throw new Error((data && (data.detail || data.error)) || r.statusText);
  return data;
}
function toast(msg, onClick) {
  const el = document.createElement("div");
  el.className = "toast" + (onClick ? " clickable" : "");
  el.textContent = msg;
  if (onClick) el.onclick = () => { onClick(); el.remove(); };
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), onClick ? 6000 : 2600);
}
function fmtDate(iso) {
  if (!iso) return "";
  const loc = { ru: "ru-RU", uk: "uk-UA", en: "en-GB" }[S.settings.lang] || "ru-RU";
  return new Date(iso).toLocaleDateString(loc, { day: "numeric", month: "long", year: "numeric" });
}
const folderById = (id) => S.folders.find((f) => f.id === id);
const children = (pid) => S.folders.filter((f) => (f.parent_id || null) === (pid || null)).sort((a, b) => a.sort - b.sort || a.name.localeCompare(b.name));
function folderPath(id) {
  const out = [];
  let f = folderById(id);
  while (f) { out.unshift(f); f = folderById(f.parent_id); }
  return out;
}
function descendants(id) {
  const out = [];
  children(id).forEach((c) => { out.push(c.id, ...descendants(c.id)); });
  return out;
}
function flatFolders(pid = null, depth = 0, out = []) {
  children(pid).forEach((f) => { out.push({ ...f, depth }); flatFolders(f.id, depth + 1, out); });
  return out;
}
function translatePage() {
  document.documentElement.lang = S.settings.lang;
  document.querySelectorAll("[data-t]").forEach((el) => (el.textContent = t(el.dataset.t)));
  document.querySelectorAll("[data-tip]").forEach((el) => (el.title = t(el.dataset.tip)));
  $("#q").placeholder = t("search_ph");
}

// ───── старт ─────
async function boot() {
  const b = await api("/api/bootstrap");
  S.settings = b.settings;
  S.folders = b.folders;
  $("#ver").textContent = "v" + b.version;
  if (b.update && b.update.version) {
    const v = $("#ver");
    v.innerHTML = `v${esc(b.version)} · <a class="upd">✨ ${t("update_avail", esc(b.update.version))}</a>`;
    v.querySelector(".upd").onclick = () => api("/api/open-url", { json: { url: b.update.url } });
    setTimeout(() => toast(t("update_avail_long", b.update.version), () => api("/api/open-url", { json: { url: b.update.url } })), 2500);
  }
  document.body.dataset.theme = S.settings.theme;
  applyFont();
  showOwner();
  try { S.open = JSON.parse(localStorage.getItem("mr_open") || "{}"); } catch (e) { S.open = {}; }
  translatePage();
  renderSections();
  renderTree();
  go({ name: "home" });
  bindTop();
}

const FONT_SIZES = [[0.9, "font_s"], [1, "font_m"], [1.15, "font_l"], [1.3, "font_xl"], [1.45, "font_xxl"]];
const TEXT_SIZES = [[0.9, "font_s"], [1, "font_m"], [1.2, "font_l"], [1.4, "font_xl"], [1.65, "font_xxl"]];
// координаты мыши и кнопок — в экранных точках, а меню внутри увеличенной страницы
const menuZoom = () => parseFloat(document.body.style.zoom) || 1;
function applyFont() {
  const z = parseFloat(S.settings.font) || 1;
  document.body.style.zoom = z === 1 ? "" : String(z);
  document.body.style.setProperty("--read", String(parseFloat(S.settings.text_font) || 1));
}
async function stepText(dir) {
  const cur = parseFloat(S.settings.text_font) || 1;
  let i = TEXT_SIZES.findIndex(([v]) => Math.abs(v - cur) < 0.01);
  if (i < 0) i = 1;
  const n = dir === 0 ? TEXT_SIZES[1] : TEXT_SIZES[Math.max(0, Math.min(TEXT_SIZES.length - 1, i + dir))];
  if (Math.abs(n[0] - cur) < 0.01) return;
  S.settings = await api("/api/settings", { json: { text_font: n[0] } });
  applyFont();
  document.querySelectorAll("[data-tz]").forEach((x) => x.classList.toggle("on", Math.abs(parseFloat(x.dataset.tz) - n[0]) < 0.01));
  toast(t("text_now", t(n[1])));
}
// Ctrl + колесо мыши / Ctrl + «+» / Ctrl + «−» — крупнее и мельче тексты записей
document.addEventListener("keydown", (e) => {
  if (!e.ctrlKey) return;
  if (e.key === "+" || e.key === "=") { e.preventDefault(); stepText(1); }
  else if (e.key === "-" || e.key === "_") { e.preventDefault(); stepText(-1); }
  else if (e.key === "0") { e.preventDefault(); stepText(0); }
});
document.addEventListener("wheel", (e) => { if (e.ctrlKey) { e.preventDefault(); stepText(e.deltaY < 0 ? 1 : -1); } }, { passive: false });

function showOwner() {
  const o = (S.settings.owner || "").trim();
  const el = $("#brandSub");
  el.textContent = o;
  el.hidden = !o;
}

function renderSections() {
  const ic = (d) => `<svg viewBox="0 0 24 24">${d}</svg>`;
  const secs = [
    ["desk", ic('<path d="M3.5 11 12 4l8.5 7"/><path d="M5.5 9.5V20h13V9.5"/><path d="M10 20v-5.5h4V20"/>'), true],
    ["grimoire", ic('<path d="M3 5.5C5.5 4 8.5 4 12 6c3.5-2 6.5-2 9-.5V19c-2.5-1.5-5.5-1.5-9 .5-3.5-2-6.5-2-9-.5z"/><path d="M12 6v13.5"/>'), true],
    ["plans", ic('<path d="M10 6.5h10M10 12h10M10 17.5h10"/><path d="m3.5 6.5 1.3 1.3L7.2 5.3M3.5 12l1.3 1.3 2.4-2.5M3.5 17.5l1.3 1.3 2.4-2.5"/>'), true],
    ["clients", ic('<circle cx="9" cy="8" r="3.2"/><path d="M3 19c.6-3.4 3-5.2 6-5.2s5.4 1.8 6 5.2"/><circle cx="17" cy="9" r="2.5"/><path d="M16 13.9c2.4.1 4.3 1.6 4.9 4.6"/>'), true],
    ["readings", ic('<rect x="3.5" y="5" width="9" height="14" rx="1.5" transform="rotate(-10 8 12)"/><rect x="11" y="4" width="9" height="14" rx="1.5" transform="rotate(8 15.5 11)"/><path d="M15.6 8.6l.9 1.8 2 .3-1.4 1.4.3 2-1.8-.9-1.8.9.3-2-1.4-1.4 2-.3z"/>'), true],
    ["finances", ic('<path d="M15.5 6.5C14.6 5.2 13.3 4.5 11.6 4.5 9.2 4.5 7.6 6 7.6 7.9c0 4.4 8.8 3.3 8.8 8.2 0 2.1-1.8 3.4-4.4 3.4-2 0-3.6-.9-4.6-2.4"/><path d="M5.5 10.5h13M5.5 13.8h13"/>'), true],
    ["calendar", ic('<path d="M19 15.5A8 8 0 0 1 8.5 5a8 8 0 1 0 10.5 10.5z"/>'), true],
    ["reference", ic('<path d="M5 4.5h11a3 3 0 0 1 3 3V20H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/><path d="M10 8h5"/>'), true],
    ["secret", ic('<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3"/><circle cx="12" cy="15.5" r="1.3"/>'), true],
  ];
  $("#sections").innerHTML = secs.map(([k, ico, on]) =>
    `<button class="sec ${k === secOf(S.route) ? "active" : on ? "" : "dim"}" data-sec="${k}"><span class="ico">${ico}</span>${t(k)}${on ? "" : `<span class="soon">${t("soon")}</span>`}</button>`).join("") +
    `<button class="sec sec-settings" data-sec="settings"><span class="ico">${ic('<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M4.2 7.5l2.1 1.2M17.7 15.3l2.1 1.2M4.2 16.5l2.1-1.2M17.7 8.7l2.1-1.2"/>')}</span>${t("settings")}</button>`;
  $("#sections").onclick = (e) => {
    const b = e.target.closest(".sec");
    if (!b) return;
    if (b.dataset.sec === "desk") go({ name: "home" });
    else if (b.dataset.sec === "grimoire") go({ name: "grimoire" });
    else if (b.dataset.sec === "plans") go({ name: "plans" });
    else if (b.dataset.sec === "calendar") go({ name: "calendar" });
    else if (b.dataset.sec === "clients") go({ name: "clients" });
    else if (b.dataset.sec === "readings") go({ name: "readings" });
    else if (b.dataset.sec === "reference") go({ name: "reference" });
    else if (b.dataset.sec === "finances") go({ name: "finances" });
    else if (b.dataset.sec === "secret") go({ name: "secret" });
    else if (b.dataset.sec === "settings") settingsDialog();
    else go({ name: "soon", sec: b.dataset.sec });
  };
}

// ───── дерево папок ─────
function renderTree() {
  const active = S.route.name === "folder" ? S.route.id : null;
  const draw = (pid, depth) => children(pid).map((f) => {
    const kids = children(f.id);
    const open = S.open[f.id];
    return `<div class="node ${f.id === active ? "active" : ""}" data-id="${f.id}" style="padding-left:${8 + depth * 16}px">
        <span class="tw" data-tw="${f.id}">${kids.length ? (open ? "▾" : "▸") : ""}</span>
        <span class="fi">${esc(f.icon || "📁")}</span><span class="fn">${esc(f.name)}</span>
        <span class="cnt">${f.count || ""}</span><button class="more" data-more="${f.id}">⋯</button></div>` +
      (kids.length && open ? draw(f.id, depth + 1) : "");
  }).join("");
  $("#tree").innerHTML = draw(null, 0);
}

function bindTree() {
  const tree = $("#tree");
  tree.onclick = (e) => {
    const tw = e.target.closest("[data-tw]");
    const more = e.target.closest("[data-more]");
    if (more) { e.stopPropagation(); folderMenu(more.dataset.more, more); return; }
    if (tw && tw.textContent.trim()) { S.open[tw.dataset.tw] = !S.open[tw.dataset.tw]; saveOpen(); renderTree(); return; }
    const n = e.target.closest(".node");
    if (n) { S.open[n.dataset.id] = true; saveOpen(); go({ name: "folder", id: n.dataset.id }); }
  };
  tree.oncontextmenu = (e) => {
    const n = e.target.closest(".node");
    if (n) { e.preventDefault(); folderMenu(n.dataset.id, null, e.clientX, e.clientY); }
  };
  // перетаскивание записей в папки
  tree.ondragover = (e) => { const n = e.target.closest(".node"); if (n && e.dataTransfer.types.includes("text/entry")) { e.preventDefault(); n.classList.add("drop"); } };
  tree.ondragleave = (e) => { const n = e.target.closest(".node"); if (n) n.classList.remove("drop"); };
  tree.ondrop = async (e) => {
    const n = e.target.closest(".node");
    const id = e.dataTransfer.getData("text/entry");
    if (!n || !id) return;
    e.preventDefault();
    n.classList.remove("drop");
    await api("/api/entries", { json: { id, folder_id: n.dataset.id } });
    await refreshFolders();
    toast(t("saved"));
    rerender();
  };
}
const saveOpen = () => localStorage.setItem("mr_open", JSON.stringify(S.open));
async function refreshFolders() { S.folders = await api("/api/folders"); renderTree(); }

const ICONS = ["✦", "🕯", "☯", "🛡", "🌿", "☾", "📜", "🔮", "⛤", "🌙", "☀", "🗝", "💧", "🔥", "🌬", "🪨",
  "💰", "❤", "🌸", "🍃", "🧿", "🪬", "🐍", "🦉", "🐈‍⬛", "🌹", "⚱", "🕸", "📿", "💎", "🧂", "📁"];

function folderMenu(id, anchor, x, y) {
  closeMenu();
  const f = folderById(id);
  const m = document.createElement("div");
  m.className = "menu";
  m.innerHTML = `<button data-a="rename">✎ ${t("rename")}</button><button data-a="icon">◈ ${t("change_icon")}</button>
    <button data-a="sub">＋ ${t("subfolder")}</button><button data-a="move">⇄ ${t("move_to")}</button>
    <button data-a="del" class="danger">🗑 ${t("del")}</button>`;
  document.body.appendChild(m);
  const r = anchor ? anchor.getBoundingClientRect() : { left: x, bottom: y };
  const z = menuZoom();
  m.style.left = Math.min(r.left, innerWidth - 220 * z) / z + "px";
  m.style.top = Math.min(r.bottom + 4, innerHeight - 220 * z) / z + "px";
  m.onclick = async (e) => {
    const a = e.target.closest("button")?.dataset.a;
    closeMenu();
    if (a === "rename") folderDialog({ ...f });
    if (a === "icon") iconDialog(f);
    if (a === "sub") folderDialog({ parent_id: f.id, icon: "📁" });
    if (a === "move") moveDialog(f);
    if (a === "del" && confirm(t("confirm_delete_folder", f.name))) {
      S.folders = (await api(`/api/folders/${id}`, { method: "DELETE" })).folders;
      if (S.route.id === id) go({ name: "grimoire" }); else { renderTree(); rerender(); }
      toast(t("deleted"));
    }
  };
  setTimeout(() => document.addEventListener("click", closeMenu, { once: true }), 0);
}
function closeMenu() { document.querySelectorAll(".menu").forEach((m) => m.remove()); }

function modal(html, cls = "") {
  const w = $("#modal");
  w.innerHTML = `<div class="modal ${cls}">${html}</div>`;
  w.hidden = false;
  w.onclick = (e) => { if (e.target === w && !w.dataset.locked) closeModal(); };
  noAutofill(w);
  return w.firstElementChild;
}
function noAutofill(root) {
  root.querySelectorAll("input:not([type=password]), textarea").forEach((i) => {
    i.setAttribute("autocomplete", "off"); i.setAttribute("autocorrect", "off");
  });
}
// любые новые поля на странице — без белых подсказок браузера
new MutationObserver(() => noAutofill(document)).observe(document.documentElement, { childList: true, subtree: true });
function closeModal() { const w = $("#modal"); w.hidden = true; w.innerHTML = ""; delete w.dataset.locked; }

function folderDialog(f) {
  const isNew = !f.id;
  const m = modal(`<h2>${isNew ? t("new_folder") : t("rename")}</h2>
    <div class="field"><label>${t("folder_name")}</label><input id="fname" value="${esc(f.name || "")}"></div>
    <div class="btns"><button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>${t("save")}</button></div>`);
  const inp = $("#fname", m);
  inp.focus(); inp.select();
  const ok = async () => {
    const name = inp.value.trim();
    if (!name) return;
    const r = await api("/api/folders", { json: { ...f, name } });
    S.folders = r.folders;
    if (f.parent_id) S.open[f.parent_id] = true;
    saveOpen(); closeModal(); renderTree();
    if (isNew) go({ name: "folder", id: r.id }); else rerender();
  };
  $("[data-ok]", m).onclick = ok;
  $("[data-x]", m).onclick = closeModal;
  inp.onkeydown = (e) => { if (e.key === "Enter") ok(); };
}
function iconDialog(f) {
  const m = modal(`<h2>${t("change_icon")}</h2><div class="iconset">${ICONS.map((i) =>
    `<button class="${i === f.icon ? "on" : ""}" data-i="${i}">${i}</button>`).join("")}</div>
    <div class="btns"><button class="btn" data-x>${t("cancel")}</button></div>`);
  $(".iconset", m).onclick = async (e) => {
    const b = e.target.closest("[data-i]");
    if (!b) return;
    S.folders = (await api("/api/folders", { json: { id: f.id, icon: b.dataset.i } })).folders;
    closeModal(); renderTree(); rerender();
  };
  $("[data-x]", m).onclick = closeModal;
}
function moveDialog(f) {
  const banned = new Set([f.id, ...descendants(f.id)]);
  const opts = flatFolders().filter((x) => !banned.has(x.id));
  const m = modal(`<h2>${t("move_to")}</h2><div class="field"><select id="par">
      <option value="">${t("top_level")}</option>${opts.map((o) =>
        `<option value="${o.id}" ${o.id === f.parent_id ? "selected" : ""}>${"  ".repeat(o.depth)}${esc(o.icon)} ${esc(o.name)}</option>`).join("")}
    </select></div><div class="btns"><button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>${t("save")}</button></div>`);
  $("[data-ok]", m).onclick = async () => {
    const pid = $("#par", m).value || null;
    S.folders = (await api("/api/folders", { json: { id: f.id, parent_id: pid } })).folders;
    if (pid) { S.open[pid] = true; saveOpen(); }
    closeModal(); renderTree();
  };
  $("[data-x]", m).onclick = closeModal;
}

// ───── маршруты ─────
function go(route) {
  if (S.dirty && !confirm(t("leave_q"))) return;
  S.dirty = false;
  S.route = route;
  renderTree();
  rerender();
}
function rerender() {
  const r = S.route;
  $("#view").scrollTop = 0;
  document.querySelector(".side").dataset.sec = secOf(r);
  if (r.name === "home") return viewHome();
  if (r.name === "grimoire") return viewGrimoire();
  if (r.name === "plans") return viewPlans();
  if (r.name === "folder") return viewFolder(r.id);
  if (r.name === "entry") return viewEntry(r.id);
  if (r.name === "edit") return viewEdit(r.entry);
  if (r.name === "search") return viewSearch(r.q);
  if (r.name === "soon") return viewSoon(r.sec);
  if (r.name === "calendar") return viewCalendar(r.y, r.m, r.d);
  if (r.name === "clients") return viewClients();
  if (r.name === "client") return viewClient(r.id);
  if (r.name === "finances") return viewFinances(r.period || "month");
  if (r.name === "secret") return viewSecret(r.open);
  if (r.name === "memos") return viewMemos();
  if (r.name === "readings") return viewReadings(r.client);
  if (r.name === "reference") return viewReference(r.cat);
  if (r.name === "reading") return viewReading(r.id);
}

function cardHtml(e, showFolder) {
  const f = folderById(e.folder_id);
  const photo = e.photos && e.photos[0] ? `<img class="thumb" src="${e.photos[0].url}" alt="">` : "";
  return `<div class="card" data-e="${e.id}" draggable="true">${photo}<h3>${esc(e.title || t("untitled"))}</h3>
    <div class="snip">${esc(RICH.strip(e.body || "").slice(0, 300))}</div>
    <div class="foot">${showFolder && f ? `<span class="where">${esc(f.icon)} ${esc(f.name)}</span>` : ""}
    ${(e.tags || []).slice(0, 4).map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div></div>`;
}
function bindCards(root) {
  root.querySelectorAll("[data-e]").forEach((c) => {
    c.onclick = () => go({ name: "entry", id: c.dataset.e });
    c.ondragstart = (e) => e.dataTransfer.setData("text/entry", c.dataset.e);
  });
}

async function viewHome() {
  const [list, today] = await Promise.all([api("/api/entries"), api("/api/today")]);
  if (S.route.name !== "home") return;
  const v = $("#view");
  v.innerHTML = `${today.backup_due ? `<div class="backup-nag"><span class="bn-ico">💾</span><div class="bn-txt"><b>${t("bn_title")}</b>
        <span>${today.backup_due.last ? t("bn_last", fmtDate(today.backup_due.last)) : t("bn_never")}</span></div>
        <button class="btn primary" id="bnSave">💾 ${t("backup_save")}</button><button class="btn" id="bnLater">${t("bn_later")}</button></div>` : ""}
    ${dashHtml(today)}
    ${list.length ? `<div class="view-head"><span class="big-ico">📖</span><h1>${t("recent")}</h1></div>
      <div class="cards">${list.slice(0, 60).map((e) => cardHtml(e, true)).join("")}</div>` :
      `<div class="empty"><div class="glyph">☾</div><p>${t("empty_all")}</p>
       <p><button class="btn primary" id="emDict">🎙 ${t("dictate")}</button></p></div>`}`;
  bindDash(v, today);
  bindCards(v);
  if ($("#bnSave")) {
    $("#bnSave").onclick = async () => {
      const b = $("#bnSave"); b.disabled = true; b.textContent = t("backup_working");
      try {
        const r = await api("/api/backup/export", { method: "POST" });
        if (!r.cancelled) { toast(t("backup_saved", r.path)); viewHome(); return; }
      } catch (err) { toast(t("error", err.message)); }
      b.disabled = false; b.textContent = "💾 " + t("backup_save");
    };
    $("#bnLater").onclick = async () => { await api("/api/backup/snooze", { method: "POST" }); $(".backup-nag").remove(); };
  }
  if ($("#emDict")) $("#emDict").onclick = () => startDictation();
  clearTimeout(S.dashTimer);
  S.dashTimer = setTimeout(() => { if (S.route.name === "home" && !S.dirty && $("#modal").hidden) viewHome(); }, 5 * 60 * 1000);
}

// ───── главный экран: плашка ─────
const SIGN_GLYPH = { aries: "♈", taurus: "♉", gemini: "♊", cancer: "♋", leo: "♌", virgo: "♍", libra: "♎", scorpio: "♏", sagittarius: "♐", capricorn: "♑", aquarius: "♒", pisces: "♓" };
const SIGN_ORDER = Object.keys(SIGN_GLYPH);
const signIn = (k) => t("sign_in")[SIGN_ORDER.indexOf(k)];
const signName = (k) => t("sign_names")[SIGN_ORDER.indexOf(k)];
const hhmm = (iso) => iso.slice(11, 16);
const cap = (x) => x.charAt(0).toUpperCase() + x.slice(1);
const loc = () => ({ ru: "ru-RU", uk: "uk-UA", en: "en-GB" }[S.settings.lang] || "ru-RU");
function dayLabel(iso, opts = { day: "numeric", month: "long" }) { return new Date(iso.slice(0, 10) + "T12:00").toLocaleDateString(loc(), opts); }
function isoDay(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function addDays(iso, n) { const d = new Date(iso + "T12:00"); d.setDate(d.getDate() + n); return isoDay(d); }
function shortTime(iso, todayIso) {
  const d = iso.slice(0, 10);
  const pre = d === todayIso ? "" : d === addDays(todayIso, 1) ? t("tomorrow").toLowerCase() + " " : dayLabel(iso, { day: "numeric", month: "short" }) + " ";
  return pre + hhmm(iso);
}

function moonSvg(illum, waxing, size = 96, id = "m") {
  const r = size / 2 - 2, c = size / 2, k = illum / 100;
  const rx = Math.abs(1 - 2 * k) * r;
  const litSweep = waxing ? 1 : 0;
  const termSweep = waxing ? (k < 0.5 ? 0 : 1) : (k < 0.5 ? 1 : 0);
  const lit = k > 0.995 ? `<circle cx="${c}" cy="${c}" r="${r}" fill="url(#${id}g)"/>` : k < 0.005 ? "" :
    `<path d="M${c} ${c - r} A${r} ${r} 0 0 ${litSweep} ${c} ${c + r} A${rx} ${r} 0 0 ${termSweep} ${c} ${c - r}Z" fill="url(#${id}g)"/>`;
  return `<svg class="moon" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
    <defs><radialGradient id="${id}g" cx="40%" cy="35%" r="70%"><stop offset="0" stop-color="#fffbe9"/><stop offset="1" stop-color="#e3cf98"/></radialGradient></defs>
    <circle cx="${c}" cy="${c}" r="${r}" class="moon-dark"/>${lit}</svg>`;
}

function phaseHint(m) {
  if (m.phase === "new") return t("hint_new");
  if (m.phase === "full") return t("hint_full");
  return m.waxing ? t("hint_waxing") : t("hint_waning");
}

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? t("dash_night") : h < 12 ? t("dash_hello") : h < 18 ? t("dash_day") : t("dash_eve");
}

const PLANS = {};
// ───── «когда лучше провести» по луне ─────
function moonRange(w) {
  const a = dayLabel(w.from, { day: "numeric", month: "long" }), b = dayLabel(w.to, { day: "numeric", month: "long" });
  return w.from === w.to ? a : `${a} — ${b}`;
}
async function moonHint(box, ids, onPick, pickLabel) {
  box.innerHTML = "";
  ids = (ids || []).filter(Boolean);
  if (!ids.length) return;
  let list = [];
  try { list = await api(`/api/moon/suggest?ids=${ids.join(",")}`); } catch (e) { return; }
  box.innerHTML = list.map((x) => {
    const w = x.windows[0];
    if (!w) return "";
    const best = dayLabel(w.best, { day: "numeric", month: "long" });
    return `<div class="moon-hint"><span class="mh-ico">${{ full: "🌕", new: "🌑", waxing: "🌒", waning: "🌘" }[x.kind]}</span>
      <div class="mh-txt"><b>${esc(x.title || t("untitled"))}</b> — ${t("mk_" + x.kind)}.
        ${t("mh_next")} <b>${moonRange(w)}</b>${w.best !== w.from || w.best !== w.to ? `, ${t("mh_best")} <b>${best}</b>` : ""}.
        ${x.windows[1] ? `<span class="muted">${t("mh_after")} ${moonRange(x.windows[1])}.</span>` : ""}</div>
      ${onPick ? `<button type="button" class="btn small" data-best="${w.best}">${pickLabel || t("mh_set")} ${esc(dayLabel(w.best, { day: "numeric", month: "short" }))}</button>` : ""}</div>`;
  }).join("");
  box.querySelectorAll("[data-best]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); onPick(b.dataset.best, list.find((x) => x.windows[0] && x.windows[0].best === b.dataset.best)); }));
}

function planItem(p) {
  PLANS[p.id] = p;
  return `<div class="plan ${p.done ? "done" : ""}"><input type="checkbox" data-pdone="${p.id}" ${p.done ? "checked" : ""} title="${t("plan_done_tip")}">
    ${p.time ? `<span class="ptime">${esc(p.time)}</span>` : ""}<span class="ptext" data-pedit="${p.id}" title="${t("edit")}">${esc(p.text)}
    ${p.entry_title ? `<a class="plink" data-pe="${p.entry_id}">✦ ${esc(p.entry_title)}</a>` : ""}</span>
    <span class="pacts"><button type="button" class="pbtn" data-pedit="${p.id}" title="${t("edit")}">✎</button><button type="button" class="pbtn danger" data-pdel="${p.id}" title="${t("del")}">🗑</button></span></div>`;
}

function plansBlock(plans, todayIso) {
  const groups = [[t("overdue"), plans.filter((p) => p.day < todayIso), "late"],
    [t("today"), plans.filter((p) => p.day === todayIso), ""],
    [t("tomorrow"), plans.filter((p) => p.day === addDays(todayIso, 1)), ""],
    [t("day_after") + " · " + dayLabel(addDays(todayIso, 2), { weekday: "short", day: "numeric", month: "short" }),
      plans.filter((p) => p.day === addDays(todayIso, 2)), ""]];
  const shown = groups.filter(([, ps]) => ps.length);
  if (!shown.length) return `<p class="muted">${t("no_plans")}</p>`;
  return shown.map(([title, ps, cls]) => `<div class="pgroup ${cls}"><h5>${title}</h5>${ps.map(planItem).join("")}</div>`).join("");
}

function dashHtml(d) {
  const m = d.moon;
  const now = new Date();
  return `<div class="dash-hello"><span>${greeting()}</span> · <span class="muted">${esc(now.toLocaleDateString(loc(), { weekday: "long", day: "numeric", month: "long" }))}</span></div>
  <div class="dash">
    <div class="tile moon-tile" id="tMoon" title="${t("calendar")}">
      ${moonSvg(m.illum, m.waxing, 104, "dm")}
      <div class="moon-txt">
        <div class="tile-cap">${t("calendar")} · ${esc(d.city)}</div>
        <div class="moon-big">${t("lunar_day_n", m.lunar_day)}</div>
        <div class="moon-line">${t("ph_" + m.phase)} · ${t("illum", Math.round(m.illum))}</div>
        <div class="moon-line">${SIGN_GLYPH[m.sign]} ${t("moon_in", signIn(m.sign))}
          <span class="muted">— ${t("until_then", shortTime(m.sign_until, d.date), signName(m.next_sign))}</span></div>
        <div class="moon-line muted">${t("lunar_day_n", m.lunar_day)}: ${t("from_to", shortTime(m.day_start, d.date), shortTime(m.day_end, d.date))}</div>
        <div class="moon-next"><span>🌕 ${t("next_full")}: ${dayLabel(m.next_full)}</span><span>🌑 ${t("next_new")}: ${dayLabel(m.next_new)}</span></div>
        <div class="moon-hint">${phaseHint(m)}</div>
      </div>
    </div>
    <div class="tile plans-tile">
      <div class="tile-head"><span class="tile-cap">${t("plans_title")}</span><button class="btn small" id="addPlan">＋ ${t("add_plan")}</button></div>
      <div id="plansBox">${plansBlock(d.plans, d.date)}</div>
    </div>
    <div class="dash-col">${clientsTile(d)}
    ${d.moon_entries.length ? `<div class="tile">
      <div class="tile-head"><span class="tile-cap">${t("for_moon")}</span></div>
      ${d.moon_entries.map((e) => { const f = folderById(e.folder_id); return `<a class="mlink" data-e2="${e.id}">${esc(f ? f.icon : "✦")} ${esc(e.title || t("untitled"))}</a>`; }).join("")}
    </div>` : ""}</div>
  </div>`;
}

function bindPlanList(root, reload) {
  root.querySelectorAll("[data-pdone]").forEach((c) => (c.onchange = async () => { await api("/api/plans", { json: { id: c.dataset.pdone, done: c.checked } }); reload(); }));
  root.querySelectorAll("[data-pdel]").forEach((b) => (b.onclick = async (e) => {
    e.preventDefault(); e.stopPropagation();
    const p = PLANS[b.dataset.pdel] || {};
    if (!confirm(t("delete_plan_q", p.text || ""))) return;
    await api(`/api/plans/${b.dataset.pdel}`, { method: "DELETE" }); toast(t("deleted")); reload(); }));
  root.querySelectorAll("[data-pedit]").forEach((b) => (b.onclick = (e) => {
    if (e.target.closest("[data-pe]")) return;
    e.preventDefault(); e.stopPropagation();
    const p = PLANS[b.dataset.pedit]; if (p) planDialog({ ...p }, reload); }));
  root.querySelectorAll("[data-pe]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); go({ name: "entry", id: a.dataset.pe }); }));
}

function clientsTile(d) {
  const c = d.clients || { sessions: [], followups: [] };
  const dayName = (iso) => iso === d.date ? t("today") : iso === addDays(d.date, 1) ? t("tomorrow") : dayLabel(iso, { weekday: "short", day: "numeric", month: "short" });
  const items = c.sessions.map((s) => `<a class="mlink" data-cl="${s.client_id}"><b>${esc(dayName(s.day))}${s.time ? " · " + esc(s.time) : ""}</b> — ${esc(s.client_name || "")}
      ${s.request ? `<span class="muted"> · ${esc(s.request.slice(0, 50))}</span>` : ""}</a>`).join("");
  const fol = c.followups.map((f) => `<a class="mlink" data-cl="${f.client_id}">↻ ${esc(f.client_name || "")} <span class="muted">· ${esc(dayLabel(f.followup, { day: "numeric", month: "short" }))}${f.work ? " · " + esc(f.work.slice(0, 40)) : ""}</span></a>`).join("");
  const bd = (c.birthdays || []).map((b) => `<a class="mlink" data-cl="${b.id}">🎂 ${esc(b.name || "")} <span class="muted">· ${b.in_days === 0 ? t("today") : b.in_days === 1 ? t("tomorrow") : esc(dayLabel(b.day, { day: "numeric", month: "short" }))} · ${t("turns_age", b.age)}</span></a>`).join("");
  return `<div class="tile"><div class="tile-head"><span class="tile-cap">${t("clients_soon")}</span><button class="btn small" id="dNewSes">＋ ${t("new_session")}</button></div>
    ${items || `<p class="muted">${t("no_clients_soon")}</p>`}
    ${fol ? `<div class="pgroup"><h5>${t("followups")}</h5>${fol}</div>` : ""}
    ${bd ? `<div class="pgroup"><h5>${t("birthdays")}</h5>${bd}</div>` : ""}</div>`;
}

function bindDash(v, d) {
  v.querySelectorAll("[data-cl]").forEach((a) => (a.onclick = () => go({ name: "client", id: a.dataset.cl })));
  if ($("#dNewSes", v)) $("#dNewSes", v).onclick = () => sessionDialog({ day: d.date, status: "planned" }, () => viewHome());
  $("#tMoon", v).onclick = () => go({ name: "calendar" });
  $("#addPlan", v).onclick = () => planDialog({ day: d.date }, () => viewHome());
  v.querySelectorAll("[data-e2]").forEach((a) => (a.onclick = () => go({ name: "entry", id: a.dataset.e2 })));
  bindPlanList(v, () => viewHome());
}

// разбор «завтра в 9», «послезавтра», «в 18:30» из надиктованного
function parseWhen(text, baseIso) {
  const low = text.toLowerCase();
  let day = null, time = null;
  if (/послезавтра|післязавтра|day after tomorrow/.test(low)) day = addDays(baseIso, 2);
  else if (/завтра|tomorrow/.test(low)) day = addDays(baseIso, 1);
  else if (/сегодня|сьогодні|today/.test(low)) day = baseIso;
  const tm = low.match(/(?:^|\s)(?:в|о|at)\s*(\d{1,2})(?:[:.](\d{2}))?(?!\d)/);
  if (tm && +tm[1] < 24) time = `${String(tm[1]).padStart(2, "0")}:${tm[2] || "00"}`;
  return { day, time };
}

async function planDialog(p, onDone) {
  const all = await api("/api/entries");
  const m = modal(`<h2>${p.id ? t("edit_plan") : t("new_plan")}</h2><div class="form">
    <div class="field"><label>${t("plan_text")} <button type="button" class="mic-btn" data-mic="pText">🎙 ${t("dictate")}</button></label><input id="pText" value="${esc(p.text || "")}"></div>
    <div class="row2"><div class="field"><label>${t("plan_day")}</label><input type="date" id="pDay" value="${p.day}"></div>
      <div class="field"><label>${t("plan_time")}</label><input type="time" id="pTime" value="${esc(p.time || "")}"></div></div>
    <div class="field"><label>${t("plan_entry")}</label><select id="pEntry"><option value="">${t("no_entry")}</option>
      ${all.map((e) => `<option value="${e.id}" ${e.id === p.entry_id ? "selected" : ""}>${esc((folderById(e.folder_id) || {}).icon || "✦")} ${esc(e.title || t("untitled"))}</option>`).join("")}</select></div>
    <div id="pMoon"></div>
    </div><div class="btns">${p.id ? `<button class="btn danger" data-del style="margin-right:auto">🗑 ${t("del")}</button>` : ""}<button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`);
  const inp = $("#pText", m);
  const pm = () => moonHint($("#pMoon", m), [$("#pEntry", m).value], (d) => { $("#pDay", m).value = d; toast(t("mh_done")); });
  $("#pEntry", m).addEventListener("change", pm); pm();
  if (p.id) $("[data-del]", m).onclick = async () => {
    if (!confirm(t("delete_plan_q", p.text || ""))) return;
    await api(`/api/plans/${p.id}`, { method: "DELETE" }); closeModal(); toast(t("deleted")); onDone && onDone(); };
  inp.focus();
  let dayTouched = false, timeTouched = false;
  $("#pDay", m).oninput = () => (dayTouched = true);
  $("#pTime", m).oninput = () => (timeTouched = true);
  inp.addEventListener("input", () => {
    const w = parseWhen(inp.value, isoDay(new Date()));
    if (w.day && !dayTouched) $("#pDay", m).value = w.day;
    if (w.time && !timeTouched) $("#pTime", m).value = w.time;
  });
  $("[data-mic]", m).onclick = () => {
    const saved = { text: inp.value, day: $("#pDay", m).value, time: $("#pTime", m).value, entry_id: $("#pEntry", m).value };
    startDictation({ onText: (txt) => planDialog({ ...saved, text: (saved.text ? saved.text + " " : "") + txt }, onDone), onCancel: () => planDialog(saved, onDone) });
  };
  const ok = async () => {
    const text = inp.value.trim();
    if (!text) return inp.focus();
    await api("/api/plans", { json: { id: p.id, text, day: $("#pDay", m).value, time: $("#pTime", m).value, entry_id: $("#pEntry", m).value || null } });
    closeModal();
    toast(t("saved"));
    onDone && onDone();
  };
  $("[data-ok]", m).onclick = ok;
  $("[data-x]", m).onclick = closeModal;
  inp.onkeydown = (e) => { if (e.key === "Enter") ok(); };
}

// ───── лунный календарь ─────
async function viewCalendar(y, mo, sel) {
  const now = new Date();
  y = y || now.getFullYear(); mo = mo || now.getMonth() + 1;
  const todayIso = isoDay(now);
  sel = sel || (y === now.getFullYear() && mo === now.getMonth() + 1 ? todayIso : `${y}-${String(mo).padStart(2, "0")}-01`);
  const data = await api(`/api/moon/month?y=${y}&m=${mo}`);
  if (S.route.name !== "calendar") return;
  const title = new Date(y, mo - 1, 15).toLocaleDateString(loc(), { month: "long", year: "numeric" });
  const first = new Date(y, mo - 1, 1);
  const lead = (first.getDay() + 6) % 7;
  const wd = [...Array(7)].map((_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(loc(), { weekday: "short" }));
  const plansBy = {};
  data.plans.forEach((p) => (plansBy[p.day] = (plansBy[p.day] || 0) + 1));
  (data.sessions || []).forEach((p) => (plansBy[p.day] = (plansBy[p.day] || 0) + 1));
  const evIco = { new: "🌑", full: "🌕", first_quarter: "🌓", last_quarter: "🌗" };
  const cells = [...Array(lead)].map(() => `<div class="cal-cell empty"></div>`).concat(data.days.map((d, i) =>
    `<div class="cal-cell ${d.date === todayIso ? "today" : ""} ${d.date === sel ? "sel" : ""}" data-day="${d.date}">
      <div class="cal-top"><span class="cal-num">${+d.date.slice(8)}</span>${plansBy[d.date] ? `<span class="cal-dot">${plansBy[d.date]}</span>` : ""}</div>
      ${moonSvg(d.illum, d.waxing, 30, "c" + i)}
      <div class="cal-ld">${d.lunar_day} ${t("ld_short")}</div>
      <div class="cal-sign">${SIGN_GLYPH[d.sign]} ${signName(d.sign)}</div>
      ${d.events.map((e) => `<div class="cal-ev">${evIco[e.key]} ${t("ph_" + e.key)} ${e.time}</div>`).join("")}
    </div>`)).join("");
  const v = $("#view");
  v.innerHTML = `<div class="view-head"><span class="big-ico">☾</span><h1>${esc(cap(title.replace(/\s?г\.$/, "")))}</h1>
      <span class="sub">${esc(data.city)}</span><span class="spacer"></span>
      <button class="btn small" id="cPrev">‹</button><button class="btn small" id="cToday">${t("cal_today")}</button><button class="btn small" id="cNext">›</button></div>
    <div class="cal-wrap"><div class="cal"><div class="cal-grid">${wd.map((w) => `<div class="cal-wd">${esc(w)}</div>`).join("")}${cells}</div></div>
      <div class="cal-side tile" id="cSide"><div class="spinner"></div></div></div>`;
  const prev = mo === 1 ? [y - 1, 12] : [y, mo - 1], next = mo === 12 ? [y + 1, 1] : [y, mo + 1];
  $("#cPrev").onclick = () => go({ name: "calendar", y: prev[0], m: prev[1] });
  $("#cNext").onclick = () => go({ name: "calendar", y: next[0], m: next[1] });
  $("#cToday").onclick = () => go({ name: "calendar" });
  v.querySelectorAll("[data-day]").forEach((c) => (c.onclick = () => {
    v.querySelectorAll(".cal-cell.sel").forEach((x) => x.classList.remove("sel"));
    c.classList.add("sel");
    S.route.d = c.dataset.day;
    calSide(c.dataset.day, data);
  }));
  calSide(sel, data);
}

async function calSide(day, monthData) {
  const box = $("#cSide");
  const r = await api(`/api/moon/day?d=${day}`);
  const m = r.moon;
  const dInfo = monthData.days.find((x) => x.date === day) || {};
  box.innerHTML = `<div class="side-date">${esc(cap(dayLabel(day, { weekday: "long", day: "numeric", month: "long" })))}</div>
    <div class="side-moon">${moonSvg(m.illum, m.waxing, 84, "sd")}<div>
      <div class="moon-big">${t("lunar_day_n", m.lunar_day)}</div>
      <div class="moon-line">${t("ph_" + m.phase)} · ${t("illum", Math.round(m.illum))}</div>
      <div class="moon-line">${SIGN_GLYPH[m.sign]} ${t("moon_in", signIn(m.sign))}</div>
      ${dInfo.rise ? `<div class="moon-line muted">${t("moon_rise", dInfo.rise)}</div>` : ""}</div></div>
    <div class="moon-hint">${phaseHint(m)}</div>
    <div class="tile-head" style="margin-top:14px"><span class="tile-cap">${t("day_plans")}</span><button class="btn small" id="cAdd">＋ ${t("add_plan")}</button></div>
    <div>${(r.sessions || []).map((x) => `<a class="mlink" data-cl="${x.client_id}">👤 ${x.time ? esc(x.time) + " · " : ""}${esc(x.client_name || "")}${x.request ? ` <span class="muted">· ${esc(x.request.slice(0, 40))}</span>` : ""}</a>`).join("")}
    ${r.plans.length ? r.plans.map(planItem).join("") : (r.sessions || []).length ? "" : `<p class="muted">—</p>`}</div>`;
  box.querySelectorAll("[data-cl]").forEach((a) => (a.onclick = () => go({ name: "client", id: a.dataset.cl })));
  const reload = () => { const rt = S.route; viewCalendar(rt.y, rt.m, day); };
  $("#cAdd").onclick = () => planDialog({ day }, reload);
  bindPlanList(box, reload);
}

async function viewGrimoire() {
  const list = await api("/api/entries");
  if (S.route.name !== "grimoire") return;
  const top = children(null);
  const v = $("#view");
  v.innerHTML = `<div class="view-head"><span class="big-ico">📖</span><h1>${t("grimoire")}</h1><span class="spacer"></span>
      <button class="btn" id="gFolder">＋ ${t("new_folder")}</button><button class="btn" id="gNew">＋ ${t("new_entry")}</button>
      <button class="btn primary" id="gDict">🎙 ${t("dictate")}</button></div>
    <div class="folder-grid">${top.map((f) => `<div class="card folder-card" data-f="${f.id}"><span class="fc-ico">${esc(f.icon || "📁")}</span>
      <div><h3>${esc(f.name)}</h3><div class="where">${f.count ? t("n_entries", f.count) : t("empty_folder")}${children(f.id).length ? ` · 📁 ${children(f.id).length}` : ""}</div></div></div>`).join("")}</div>
    ${list.length ? `<h2 class="sub-h">${t("recent")}</h2><div class="cards">${list.slice(0, 30).map((e) => cardHtml(e, true)).join("")}</div>` :
      `<div class="empty"><div class="glyph">☾</div><p>${t("empty_all")}</p></div>`}`;
  v.querySelectorAll("[data-f]").forEach((a) => (a.onclick = () => { S.open[a.dataset.f] = true; saveOpen(); go({ name: "folder", id: a.dataset.f }); }));
  bindCards(v);
  $("#gFolder").onclick = () => folderDialog({ icon: "📁" });
  $("#gNew").onclick = () => newEntry();
  $("#gDict").onclick = () => startDictation();
}

async function viewPlans() {
  const today = isoDay(new Date());
  const [plans, done] = await Promise.all([
    api(`/api/plans?frm=${today}&to=${addDays(today, 365)}&overdue=1`),
    api(`/api/plans?frm=${addDays(today, -7)}&to=${addDays(today, -1)}`)]);
  if (S.route.name !== "plans") return;
  const open = plans.filter((p) => !(p.done && p.day < today));
  const groups = {};
  open.forEach((p) => { const k = p.day < today ? "late" : p.day; (groups[k] = groups[k] || []).push(p); });
  const keys = Object.keys(groups).sort((a, b) => (a === "late" ? -1 : b === "late" ? 1 : a.localeCompare(b)));
  const title = (k) => k === "late" ? t("overdue") : k === today ? `${t("today")} · ${dayLabel(k, { day: "numeric", month: "long" })}`
    : k === addDays(today, 1) ? `${t("tomorrow")} · ${dayLabel(k, { day: "numeric", month: "long" })}` : cap(dayLabel(k, { weekday: "long", day: "numeric", month: "long" }));
  const doneOld = done.filter((p) => p.done);
  const v = $("#view");
  v.innerHTML = `<div class="view-head"><span class="big-ico">✓</span><h1>${t("plans_title")}</h1><span class="spacer"></span>
      <button class="btn primary" id="pAdd">＋ ${t("add_plan")}</button></div>
    ${keys.length ? `<div class="plans-page">${keys.map((k) => `<div class="tile pgroup ${k === "late" ? "late" : ""}"><h5>${esc(title(k))}</h5>${groups[k].map(planItem).join("")}</div>`).join("")}</div>`
      : `<div class="empty"><div class="glyph">✓</div><p>${t("plans_empty")}</p></div>`}
    ${doneOld.length ? `<details class="done-box"><summary>${t("done_week")} (${doneOld.length})</summary><div class="tile">${doneOld.map(planItem).join("")}</div></details>` : ""}`;
  $("#pAdd").onclick = () => planDialog({ day: today }, () => viewPlans());
  bindPlanList(v, () => viewPlans());
}

async function viewFolder(id) {
  const f = folderById(id);
  if (!f) return go({ name: "grimoire" });
  const list = await api(`/api/entries?folder=${id}`);
  const subs = children(id);
  const path = folderPath(id).slice(0, -1);
  const v = $("#view");
  v.innerHTML = `<div class="crumbs"><a data-g>📖 ${t("grimoire")}</a>${path.map((p) => ` › <a data-f="${p.id}">${esc(p.icon)} ${esc(p.name)}</a>`).join("")}</div>
    <div class="view-head"><span class="big-ico">${esc(f.icon)}</span><h1>${esc(f.name)}</h1>
      <span class="sub">${list.length ? t("n_entries", list.length) : ""}</span><span class="spacer"></span>
      <button class="btn small" id="fMore">⋯</button></div>
    ${subs.length ? `<div class="cards" style="margin-bottom:18px">${subs.map((s) =>
      `<div class="card" data-f="${s.id}" style="min-height:0"><h3>${esc(s.icon)} ${esc(s.name)}</h3><div class="where">${s.count ? t("n_entries", s.count) : ""}</div></div>`).join("")}</div>` : ""}
    ${list.length ? `<div class="cards">${list.map((e) => cardHtml(e, false)).join("")}</div>` :
      `<div class="empty"><div class="glyph">${esc(f.icon)}</div><h2>${t("empty_folder")}</h2><p>${t("empty_hint")}</p>
       <p><button class="btn primary" id="emDict">🎙 ${t("dictate")}</button> <button class="btn" id="emNew">＋ ${t("new_entry")}</button></p></div>`}`;
  bindCards(v);
  v.querySelectorAll("[data-f]").forEach((a) => (a.onclick = () => go({ name: "folder", id: a.dataset.f })));
  v.querySelectorAll("[data-g]").forEach((a) => (a.onclick = () => go({ name: "grimoire" })));
  $("#fMore").onclick = (e) => { e.stopPropagation(); folderMenu(id, e.currentTarget); };
  if ($("#emDict")) $("#emDict").onclick = () => startDictation();
  if ($("#emNew")) $("#emNew").onclick = () => newEntry();
}

async function viewEntry(id) {
  let e;
  try { e = await api(`/api/entries/${id}`); } catch (err) { return go({ name: "grimoire" }); }
  const f = folderById(e.folder_id);
  const block = (key, val, cls = "") => val && val.trim() ? `<div class="block ${cls}"><h4>${t(key)}</h4><div class="txt">${esc(val)}</div></div>` : "";
  const v = $("#view");
  v.innerHTML = `<div class="page"><div class="page-art"></div>
    <div class="crumbs"><a data-g>📖 ${t("grimoire")}</a>${folderPath(e.folder_id).map((p) => ` › <a data-f="${p.id}">${esc(p.icon)} ${esc(p.name)}</a>`).join("")}</div>
    <h1>${esc(e.title || t("untitled"))}</h1>
    <div class="meta">${(e.tags || []).map((x) => `<span class="chip">${esc(x)}</span>`).join("")}
      <span>${t("updated")}: ${fmtDate(e.updated_at)}</span></div>
    <div id="eUse"></div>
    ${block("timing", e.timing)}<div id="eMoon"></div>${block("materials", e.materials)}${e.body && e.body.trim() ? `<div class="block body"><h4>${t("body")}</h4><div class="txt rich">${RICH.toHtml(e.body)}</div></div>` : ""}${block("notes", e.notes)}
    ${e.photos.length ? `<div class="block"><h4>${t("photos")}</h4><div class="gallery">${e.photos.map((p) => `<img src="${p.url}" alt="">`).join("")}</div></div>` : ""}
    <div class="print-foot">${t("print_footer", fmtDate(new Date().toISOString()))}</div>
    <div class="actions"><button class="btn" id="eBack">← ${t("back")}</button><span class="spacer"></span>
      <button class="btn" id="eDown">${MOBILE ? "📤 " + t("share") : "⬇ " + t("download")}</button><button class="btn" id="eSecret">🗝 ${t("to_secret")}</button>${MOBILE ? "" : `<button class="btn" id="ePrint">🖨 ${t("print")}</button>`}<button class="btn danger" id="eDel">🗑 ${t("del")}</button>
      <button class="btn primary" id="eEdit">✎ ${t("edit")}</button></div></div>`;
  v.querySelectorAll("[data-f]").forEach((a) => (a.onclick = () => go({ name: "folder", id: a.dataset.f })));
  v.querySelectorAll(".gallery img").forEach((img) => (img.onclick = () => lightbox(img.src)));
  v.querySelectorAll("[data-g]").forEach((a) => (a.onclick = () => go({ name: "grimoire" })));
  $("#eBack").onclick = () => go(f ? { name: "folder", id: f.id } : { name: "grimoire" });
  if (!MOBILE) $("#ePrint").onclick = () => window.print();
  $("#eDown").onclick = (ev) => downloadMenu(ev, `/api/entries/${id}/export`);
  api(`/api/entries/${id}/usage`).then((u) => {
    if (!u.total && !u.planned) return;
    const st = { planned: "⏳", done: "✓", cancelled: "✕" };
    $("#eUse").innerHTML = `<details class="usage"><summary>📊 ${u.total ? t("use_done", u.total, u.clients) : ""}${u.total && u.planned ? " · " : ""}${u.planned ? t("use_planned", u.planned) : ""}${u.last ? ` <span class="muted">· ${t("use_last", dayLabel(u.last, { day: "numeric", month: "long", year: "numeric" }))}</span>` : ""}</summary>
      ${u.items.map((x) => `<a class="use-i" data-cl="${x.client_id}"><b>${st[x.status] || ""} ${esc(dayLabel(x.day, { day: "numeric", month: "short", year: "numeric" }))}</b> · ${esc(x.client_name || "—")}${x.result ? ` <span class="muted">— ${esc(x.result.slice(0, 90))}</span>` : ""}</a>`).join("")}</details>`;
    $("#eUse").querySelectorAll("[data-cl]").forEach((a) => (a.onclick = () => a.dataset.cl && go({ name: "client", id: a.dataset.cl })));
  }).catch(() => {});
  moonHint($("#eMoon"), [id], (d) => planDialog({ day: d, text: e.title || "", entry_id: id }, () => toast(t("saved"))), t("mh_plan"));
  $("#eSecret").onclick = () => moveToSecret(e, f);
  $("#eEdit").onclick = () => go({ name: "edit", entry: e });
  $("#eDel").onclick = async () => {
    if (!confirm(t("delete_entry_q", e.title || t("untitled")))) return;
    await api(`/api/entries/${id}`, { method: "DELETE" });
    await refreshFolders();
    toast(t("deleted"));
    go(f ? { name: "folder", id: f.id } : { name: "grimoire" });
  };
}

// На телефоне вместо файлов — «Поделиться» (Вайбер, Телеграм, почта, копировать)
async function shareExport(url, payload) {
  try { await api(url, { json: { ...payload, fmt: "share" } }); }
  catch (err) { toast(t("error", err.message)); }
}
function downloadMenu(ev, url, above = true) {
  ev.stopPropagation();
  closeMenu();
  if (MOBILE) return shareExport(url, {});
  const mn = document.createElement("div");
  mn.className = "menu";
  mn.innerHTML = `<button data-f="pdf">📄 ${t("dl_pdf")}</button><button data-f="docx">📝 ${t("dl_word")}</button><button data-f="txt">🗒 ${t("dl_txt")}</button>`;
  document.body.appendChild(mn);
  const r = ev.currentTarget.getBoundingClientRect();
  const z = menuZoom();
  mn.style.left = Math.min(r.left, innerWidth - 300 * z) / z + "px";
  mn.style.top = (above ? Math.max(10, r.top - 140 * z) : r.bottom + 6) / z + "px";
  mn.style.zIndex = 90;
  mn.onclick = async (e2) => {
    e2.stopPropagation();
    const f = e2.target.closest("[data-f]")?.dataset.f;
    closeMenu();
    if (!f) return;
    try {
      const res = await api(url, { json: { fmt: f } });
      if (!res.cancelled) toast(t("downloaded"), () => api("/api/reveal", { json: { path: res.path } }));
    } catch (err) { toast(t("error", err.message)); }
  };
  setTimeout(() => document.addEventListener("click", closeMenu, { once: true }), 0);
}

async function moveToSecret(e, f) {
  if (!confirm(t("to_secret_q", e.title || t("untitled")))) return;
  try {
    await api(`/api/entries/${e.id}/to-secret`, { method: "POST" });
  } catch (err) {
    toast(t("secret_open_first"));
    return go({ name: "secret" });
  }
  await refreshFolders();
  toast(t("moved_to_secret"), () => go({ name: "secret" }));
  go(f ? { name: "folder", id: f.id } : { name: "grimoire" });
}

function toGrimoireDialog(n, onDone) {
  const opts = flatFolders();
  const m = modal(`<h2>📖 ${t("to_grimoire")}</h2>
    <p class="muted">${t("to_grimoire_hint", esc(n.title || t("untitled")))}</p>
    <div class="field"><label>${t("folder")}</label><select id="gFold">${opts.map((o) =>
      `<option value="${o.id}">${"   ".repeat(o.depth)}${esc(o.icon)} ${esc(o.name)}</option>`).join("")}</select></div>
    <div class="btns"><button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>📖 ${t("move")}</button></div>`);
  $("[data-x]", m).onclick = () => noteDialog(n, onDone);
  $("[data-ok]", m).onclick = async () => {
    const fid = $("#gFold", m).value;
    try {
      const r = await api(`/api/secret/notes/${n.id}/to-grimoire`, { json: { folder_id: fid } });
      closeModal();
      await refreshFolders();
      toast(t("moved_to_grimoire"), () => go({ name: "entry", id: r.id }));
      onDone && onDone();
    } catch (err) { closeModal(); viewSecret(); }
  };
}

function lightbox(src) {
  const lb = $("#lightbox");
  $("img", lb).src = src;
  lb.hidden = false;
  lb.onclick = () => (lb.hidden = true);
}

// ───── загрузка готовых файлов в гримуар ─────
async function importFiles(files) {
  if (!files.length) return;
  const fid = S.route.name === "folder" ? S.route.id : "";
  const hasScan = files.some((f) => /\.(jpe?g|png|webp|bmp|tiff?|pdf)$/i.test(f.name));
  const m = modal(`<h2>📂 ${t("import_title")}</h2><div class="import-wait"><div class="spinner"></div>
    <p>${t("import_working", files.length)}</p>${hasScan ? `<p class="muted">${t("import_ocr_note")}</p>` : ""}</div>`);
  $("#modal").dataset.locked = "1";
  const fd = new FormData();
  files.forEach((f) => fd.append("files", f));
  fd.append("folder_id", fid);
  let res;
  try { res = (await api("/api/import", { method: "POST", body: fd })).results; }
  catch (err) { closeModal(); return toast(t("error", err.message)); }
  await refreshFolders();
  const ok = res.filter((r) => r.ok), bad = res.filter((r) => !r.ok);
  if (ok.length === 1 && !bad.length) {
    closeModal();
    toast(ok[0].chars ? t("import_one_done") : t("import_empty"));
    const e = await api(`/api/entries/${ok[0].id}`);
    return go({ name: "edit", entry: { ...e, _imported: true } });
  }
  m.innerHTML = `<h2>📂 ${t("import_title")}</h2>
    ${ok.length ? `<p>${t("import_done_n", ok.length)}</p><div class="import-list">${ok.map((r) => { const f = folderById(r.folder_id);
      return `<a class="mlink" data-ie="${r.id}">✓ <b>${esc(r.title || r.file)}</b> <span class="muted">→ ${esc(f ? f.icon + " " + f.name : "")}${r.ocr ? " · " + t("import_ocr_mark") : ""}${!r.chars ? " · " + t("import_no_text") : ""}</span></a>`; }).join("")}</div>` : ""}
    ${bad.length ? `<div class="import-bad">${bad.map((r) => `<div>✕ <b>${esc(r.file)}</b> — ${t("import_err_" + r.error)}</div>`).join("")}</div>` : ""}
    <div class="btns"><button class="btn primary" data-x>${t("close")}</button></div>`;
  m.querySelectorAll("[data-ie]").forEach((a) => (a.onclick = () => { closeModal(); go({ name: "entry", id: a.dataset.ie }); }));
  $("[data-x]", m).onclick = () => { closeModal(); rerender(); };
}

function newEntry(prefill = {}) {
  const fid = S.route.name === "folder" ? S.route.id : undefined;
  go({ name: "edit", entry: { folder_id: fid, title: "", body: "", materials: "", timing: "", notes: "", tags: [], photos: [], ...prefill } });
}

function viewEdit(e) {
  const pending = [];   // фото, выбранные до первого сохранения
  const opts = flatFolders();
  const fieldMic = (k) => `<button type="button" class="mic-btn" data-mic="${k}" title="${t("add_to_field")}">🎙 ${t("dictate")}</button>`;
  const v = $("#view");
  v.innerHTML = `<div class="page"><div class="form">
    ${e._suggested ? `<div class="note">✨ ${t("suggested_note")}</div>` : ""}
    <div class="field"><label>${t("title")}</label><input class="title-in" id="fTitle" value="${esc(e.title)}"></div>
    <div class="row2">
      <div class="field"><label>${t("folder")}</label><select id="fFolder">${opts.map((o) =>
        `<option value="${o.id}" ${o.id === e.folder_id ? "selected" : ""}>${"   ".repeat(o.depth)}${esc(o.icon)} ${esc(o.name)}</option>`).join("")}</select></div>
      <div class="field"><label>${t("tags")}</label><input id="fTags" value="${esc((e.tags || []).join(", "))}" placeholder="${t("tags_ph")}"></div>
    </div>
    ${e._imported ? `<div class="note">📂 ${t("imported_note")}</div>` : ""}
    <div class="field"><label>${t("body")} <span class="lbl-btns"><button type="button" class="btn small" id="fOcr" title="${t("ocr_tip")}">📷 ${t("ocr_btn")}</button>${fieldMic("fBody")}</span></label>
      <input type="file" id="fOcrIn" accept=".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.pdf" multiple hidden><textarea class="big" id="fBody" placeholder="${t("body_ph")}">${esc(e.body)}</textarea></div>
    <div class="row2">
      <div class="field"><label>${t("materials")} ${fieldMic("fMat")}</label><textarea id="fMat" placeholder="${t("materials_ph")}">${esc(e.materials)}</textarea></div>
      <div class="field"><label>${t("timing")} ${fieldMic("fTime")}</label><textarea id="fTime" placeholder="${t("timing_ph")}">${esc(e.timing)}</textarea>
        <div class="tokens moon-chips">${["waxing", "waning", "full", "new"].map((k) => `<button type="button" class="chip tk" data-mt="${k}">${{ full: "🌕", new: "🌑", waxing: "🌒", waning: "🌘" }[k]} ${t("mt_" + k)}</button>`).join("")}</div></div>
    </div>
    <div class="field"><label>${t("notes")} ${fieldMic("fNotes")}</label><textarea id="fNotes" placeholder="${t("notes_ph")}">${esc(e.notes)}</textarea></div>
    <div class="field"><label>${t("photos")}</label><div class="drop" id="drop">
      <span id="phs"></span>
      <button class="btn small" id="addPh">📷 ${t("add_photos")}</button><span class="hint">${t("drop_photos")}</span>
      <input type="file" id="phIn" accept="image/*" multiple hidden></div></div>
    <div class="actions"><button class="btn" id="fCancel">${t("cancel")}</button><span class="spacer"></span>
      <button class="btn primary" id="fSave">✓ ${t("save")}</button></div>
  </div></div>`;
  $("#fOcr").onclick = () => $("#fOcrIn").click();
  $("#fOcrIn").onchange = async (ev) => {
    const fs = [...ev.target.files]; ev.target.value = "";
    if (!fs.length) return;
    const b = $("#fOcr"), old = b.innerHTML;
    b.disabled = true; b.innerHTML = `⏳ ${t("ocr_working")}`;
    try {
      const fd = new FormData(); fs.forEach((f) => fd.append("files", f));
      const r = await api("/api/ocr", { method: "POST", body: fd });
      const ta = $("#fBody");
      if (r.text.trim()) { ta.value = (ta.value.trim() ? ta.value.trimEnd() + "\n\n" : "") + r.text; ta.dispatchEvent(new Event("input")); S.dirty = true; toast(t("ocr_done")); }
      else toast(t("ocr_nothing"));
    } catch (err) { toast(["ocr_missing", "ocr_download"].includes(err.message) ? t("import_err_" + err.message) : t("error", err.message)); }
    b.disabled = false; b.innerHTML = old;
  };
  v.querySelectorAll("[data-mt]").forEach((b) => (b.onclick = () => {
    const ta = $("#fTime"), txt = t("mt_" + b.dataset.mt);
    if (ta.value.toLowerCase().includes(txt.toLowerCase())) return;
    ta.value = ta.value.trim() ? ta.value.trimEnd() + ", " + txt.toLowerCase() : txt;
    S.dirty = true;
  }));
  const photos = [...(e.photos || [])];
  const drawPhotos = () => {
    $("#phs").innerHTML = [...photos.map((p) => `<span class="ph"><img src="${p.url}"><button data-del="${p.id}">✕</button></span>`),
      ...pending.map((p, i) => `<span class="ph"><img src="${p.url}"><button data-pend="${i}">✕</button></span>`)].join("");
  };
  drawPhotos();
  v.querySelectorAll("input, textarea, select").forEach((el) => el.addEventListener("input", () => (S.dirty = true)));
  const addFiles = (files) => {
    [...files].filter((f) => f.type.startsWith("image/")).forEach((file) => pending.push({ file, url: URL.createObjectURL(file) }));
    S.dirty = true;
    drawPhotos();
  };
  $("#addPh").onclick = () => $("#phIn").click();
  $("#phIn").onchange = (ev) => addFiles(ev.target.files);
  const drop = $("#drop");
  drop.ondragover = (ev) => { ev.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (ev) => { ev.preventDefault(); drop.classList.remove("over"); addFiles(ev.dataTransfer.files); };
  $("#phs").onclick = async (ev) => {
    const d = ev.target.closest("[data-del]"), p = ev.target.closest("[data-pend]");
    if (d && confirm(t("delete_photo_q"))) {
      await api(`/api/photos/${d.dataset.del}`, { method: "DELETE" });
      photos.splice(photos.findIndex((x) => x.id === d.dataset.del), 1);
      drawPhotos();
    }
    if (p) { pending.splice(+p.dataset.pend, 1); drawPhotos(); }
  };
  v.querySelectorAll("[data-mic]").forEach((b) => (b.onclick = () => startDictation({ field: b.dataset.mic })));
  $("#fCancel").onclick = () => {
    if (S.dirty && !confirm(t("leave_q"))) return;
    S.dirty = false;
    go(e.id ? { name: "entry", id: e.id } : e.folder_id ? { name: "folder", id: e.folder_id } : { name: "grimoire" });
  };
  $("#fSave").onclick = async () => {
    const btn = $("#fSave");
    btn.disabled = true;
    try {
      const body = {
        id: e.id, folder_id: $("#fFolder").value, title: $("#fTitle").value.trim(),
        body: $("#fBody").value, materials: $("#fMat").value, timing: $("#fTime").value,
        notes: $("#fNotes").value, tags: $("#fTags").value.split(",").map((x) => x.trim()).filter(Boolean),
      };
      if (!body.title) body.title = (body.body.trim().split(/\n|[.!?]/)[0] || t("untitled")).slice(0, 60);
      const saved = await api("/api/entries", { json: body });
      if (pending.length) {
        const fd = new FormData();
        pending.forEach((p) => fd.append("files", p.file, p.file.name));
        await api(`/api/entries/${saved.id}/photos`, { method: "POST", body: fd });
      }
      S.dirty = false;
      await refreshFolders();
      toast(t("saved"));
      go({ name: "entry", id: saved.id });
    } catch (err) {
      toast(t("error", err.message));
      btn.disabled = false;
    }
  };
  const bodyEd = RICH.attach($("#fBody"), t);
  if (!e.id && !e.body) bodyEd.focus();
}

async function viewSearch(q) {
  const v = $("#view");
  v.innerHTML = `<div class="spinner"></div>`;
  const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
  if (S.route.name !== "search" || S.route.q !== q) return;
  if (r.results.length === 1 && S.route.auto) return go({ name: "entry", id: r.results[0].id });
  v.innerHTML = `<div class="view-head"><span class="big-ico">⌕</span><h1>${esc(q)}</h1><span class="sub">${t("results", r.results.length)}</span></div>
    ${!r.semantic ? `<p class="muted">${t("semantic_off")}</p>` : ""}
    ${r.results.length ? `<div class="list">${r.results.map((x) => `<div class="card result" data-e="${x.id}"><span class="ri">${esc(x.icon || "✦")}</span>
       <div><h3>${esc(x.title || t("untitled"))}</h3><div class="where">${esc(x.folder)}</div><div class="snip">${esc(x.snippet)}</div></div></div>`).join("")}</div>`
      : (r.secret || []).length || (r.readings || []).length ? "" : `<div class="empty"><div class="glyph">⌕</div><p>${t("no_results", esc(q))}</p></div>`}
    ${(r.secret || []).length ? `<h2 class="sub-h">🗝 ${t("secret_found")}</h2><div class="list">${r.secret.map((x) => `<div class="card result" data-sn="${x.id}"><span class="ri">🗝</span>
       <div><h3>${esc(x.title || t("untitled"))}</h3><div class="snip">${esc(x.snippet)}</div></div></div>`).join("")}</div>` : ""}
    ${(r.readings || []).length ? `<h2 class="sub-h">🃏 ${t("readings")}</h2><div class="list">${r.readings.map((x) => `<div class="card result" data-rd="${x.id}"><span class="ri">🃏</span>
       <div><h3>${esc(dayLabel(x.day, { day: "numeric", month: "long", year: "numeric" }))}${x.client ? " · " + esc(x.client) : ""}</h3>
       <div class="snip">${esc(x.question)}${x.cards ? " — " + esc(x.cards) : ""}</div></div></div>`).join("")}</div>` : ""}`;
  v.querySelectorAll("[data-rd]").forEach((c) => (c.onclick = () => go({ name: "reading", id: c.dataset.rd })));
  bindCards(v);
  v.querySelectorAll("[data-sn]").forEach((c) => (c.onclick = () => go({ name: "secret", open: c.dataset.sn })));
}

function viewSoon(sec) {
  $("#view").innerHTML = `<div class="empty"><div class="glyph">${{ clients: "👤", finances: "₴", secret: "🗝", calendar: "☾" }[sec] || "✦"}</div>
    <h2>${t(sec)}</h2><p>${t("soon_text")}</p></div>`;
  document.querySelectorAll(".sec").forEach((b) => b.classList.toggle("active", b.dataset.sec === sec));
}

function secOf(r) {
  if (r.name === "home") return "desk";
  if (r.name === "plans") return "plans";
  if (r.name === "soon") return r.sec;
  if (r.name === "calendar") return "calendar";
  if (r.name === "clients" || r.name === "client" || r.name === "memos") return "clients";
  if (r.name === "finances") return "finances";
  if (r.name === "readings" || r.name === "reading") return "readings";
  if (r.name === "reference") return "reference";
  if (r.name === "secret") return "secret";
  return "grimoire";
}

// ───── верхняя панель ─────
function bindTop() {
  bindTree();
  $(".brand").onclick = () => go({ name: "home" });
  $(".brand").style.cursor = "pointer";
  $("#btnNew").onclick = () => newEntry();
  $("#btnImport").onclick = () => $("#importIn").click();
  $("#importIn").onchange = (e) => { const fs = [...e.target.files]; e.target.value = ""; importFiles(fs); };
  // файлы можно просто перетащить в окно программы
  const main = document.querySelector(".main");
  main.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("Files") && $("#modal").hidden && !["client", "edit", "secret", "reading"].includes(S.route.name)) { e.preventDefault(); main.classList.add("file-over"); } });
  main.addEventListener("dragleave", (e) => { if (e.target === main || !main.contains(e.relatedTarget)) main.classList.remove("file-over"); });
  main.addEventListener("drop", (e) => {
    main.classList.remove("file-over");
    if (!e.dataTransfer.files.length || !$("#modal").hidden) return;
    if (["client", "edit", "secret", "reading"].includes(S.route.name)) return;   // там свои загрузки фото
    e.preventDefault();
    importFiles([...e.dataTransfer.files]);
  });
  $("#btnDictate").onclick = () => (S.route.name === "secret" && $("#bD") ? secretDictate() : startDictation());
  $("#btnNewFolder").onclick = () => folderDialog({ icon: "📁" });
  $("#btnSettings").onclick = () => settingsDialog();
  const q = $("#q");
  let timer;
  q.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { if (q.value.trim().length >= 2) go({ name: "search", q: q.value.trim() }); }, 400);
  };
  q.onkeydown = (e) => {
    if (e.key === "Enter" && q.value.trim()) { clearTimeout(timer); go({ name: "search", q: q.value.trim(), auto: true }); }
    if (e.key === "Escape") { q.value = ""; go({ name: "home" }); }
  };
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey && e.key.toLowerCase() === "f") { e.preventDefault(); q.focus(); q.select(); }
    if (e.key === "Escape") { closeMenu(); $("#lightbox").hidden = true; }
  });
  setInterval(() => { document.querySelectorAll(".sec").forEach((b) => b.classList.toggle("active",
    b.dataset.sec === secOf(S.route))); }, 400);
}

// ───── диктовка ─────
async function startDictation(opts = {}) {
  try {
    await api("/api/rec/start", { method: "POST" });
  } catch (err) {
    toast(t("mic_error", err.message));
    return;
  }
  const m = modal(`<div class="dict"><h2>${t("listening")}</h2><div class="orb" id="orb">🎙</div>
      <div class="timer" id="tm">0:00</div><div class="meter"><i id="lv"></i></div>
      <p class="muted">${t("speak_hint")}</p>${opts.field || opts.onText ? "" : `<p class="muted" style="font-size:12px">💡 ${t("dict_tip")}</p>`}
      <div class="btns" style="justify-content:center"><button class="btn" data-x>${t("cancel")}</button>
      <button class="btn primary" data-ok>✓ ${t("done")}</button></div></div>`);
  $("#modal").dataset.locked = "1";
  let live = true;
  const poll = async () => {
    if (!live) return;
    try {
      const l = await api("/api/rec/level");
      const lvl = Math.min(1, l.level * 4);
      $("#lv", m).style.width = lvl * 100 + "%";
      $("#orb", m).style.transform = `scale(${1 + lvl * 0.25})`;
      const s = Math.floor(l.seconds);
      $("#tm", m).textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    } catch (e) { /* ничего */ }
    setTimeout(poll, 120);
  };
  poll();
  $("[data-x]", m).onclick = async () => { live = false; await api("/api/rec/cancel", { method: "POST" }); closeModal(); opts.onCancel && opts.onCancel(); };
  $("[data-ok]", m).onclick = async () => {
    live = false;
    const { job } = await api("/api/rec/stop", { method: "POST" });
    m.innerHTML = `<div class="dict"><h2>${t("recognizing")}</h2><div class="spinner"></div><p class="muted" id="st"></p>
      <div class="bar" id="bar" hidden><i id="barI"></i></div></div>`;
    const wait = async () => {
      const j = await api(`/api/rec/job/${job}`);
      if (j.state === "working") {
        const w = j.whisper;
        if (w.state === "downloading") {
          $("#st", m).textContent = t("first_download", w.mb, w.total);
          $("#bar", m).hidden = false;
          $("#barI", m).style.width = Math.min(100, (w.mb / w.total) * 100) + "%";
        } else if (w.state === "loading") $("#st", m).textContent = w.testing ? t("gpu_testing") : t("loading_model");
        else $("#st", m).textContent = "";
        return setTimeout(wait, 500);
      }
      closeModal();
      if (j.state === "error") { toast(t("error", j.error)); return opts.onCancel && opts.onCancel(); }
      if (!j.text) { toast(j.quiet ? t("too_quiet") : t("nothing_heard")); return opts.onCancel && opts.onCancel(); }
      if (opts.onText) return opts.onText(j.text);
      if (opts.field) {
        const el = document.getElementById(opts.field);
        if (el) { el.value = (el.value.trim() ? el.value.trimEnd() + "\n" : "") + j.text; el.dispatchEvent(new Event("input")); el.focus(); }
        return;
      }
      const sg = j.suggest || {};
      go({ name: "edit", entry: { folder_id: sg.folder_id, title: sg.title || "", body: j.text, materials: "", timing: "",
        notes: "", tags: sg.tags || [], photos: [], _suggested: true } });
      S.dirty = true;
    };
    wait();
  };
}

// ───── настройки ─────
async function settingsDialog() {
  const s = S.settings;
  const mics = MOBILE ? [] : (await api("/api/mics")).mics || [];
  const cres = await api("/api/cities");
  const cities = cres.cities || [], cnames = cres.names || {};
  const themes = [["angel", ["#fdf8ee", "#e9eff6", "#e3b867"]], ["night", ["#110e1c", "#2a2342", "#e3b85c"]], ["vintage", ["#2b2016", "#f1e4c6", "#8d2e23"]]];
  const m = modal(`<h2>⚙ ${t("settings")}</h2>
    <div class="set-sec"><h3>${t("personal")}</h3><div class="set-row"><span>${t("owner_label")}</span>
      <input id="sOwner" class="set-input" value="${esc(s.owner || "")}" placeholder="${t("owner_ph")}" maxlength="60"></div>
      <p class="muted">${t("owner_hint")}</p></div>
    <div class="set-sec"><h3>${t("font_size")}</h3>
      <div class="set-row col"><span>${t("text_size")}</span><div class="fonts" id="sText">${TEXT_SIZES.map(([v, k]) =>
        `<button class="font-opt ${Math.abs(v - (parseFloat(s.text_font) || 1)) < 0.01 ? "on" : ""}" data-tz="${v}"><span class="aa" style="font-size:${Math.round(16 * v)}px">${t("aa")}</span><span class="nm">${t(k)}</span></button>`).join("")}</div></div>
      <p class="muted">${t("text_hint")}</p>
      <div class="set-row col"><span>${t("ui_size")}</span><div class="fonts" id="sUi">${FONT_SIZES.map(([v, k]) =>
        `<button class="font-opt ${Math.abs(v - (parseFloat(s.font) || 1)) < 0.01 ? "on" : ""}" data-fz="${v}"><span class="aa" style="font-size:${Math.round(15 * v)}px">${t("aa")}</span><span class="nm">${t(k)}</span></button>`).join("")}</div></div>
      <p class="muted">${t("font_hint")}</p></div>
    <div class="set-sec"><h3>${t("theme")}</h3><div class="themes">${themes.map(([k, c]) =>
      `<button class="theme-opt ${k === s.theme ? "on" : ""}" data-th="${k}"><div class="sw">${c.map((x) => `<span style="background:${x}"></span>`).join("")}</div>
       <div class="nm">${t("theme_" + k)}</div></button>`).join("")}</div></div>
    <div class="set-sec"><h3>${t("language")}</h3><div class="set-row"><span>${t("language")}</span><select id="sLang">
      ${["ru", "uk", "en"].map((l) => `<option value="${l}" ${l === s.lang ? "selected" : ""}>${t("lang_" + l)}</option>`).join("")}</select></div></div>
    <div class="set-sec"><h3>${t("calendar")}</h3><div class="set-row"><span>${t("city")}</span><select id="sCity">
      ${cities.map((c) => `<option value="${esc(c)}" ${c === s.city ? "selected" : ""}>${esc(cnames[c] || c)}</option>`).join("")}</select></div></div>
    <div class="set-sec"><h3>${t("speech")}</h3>
      <div class="set-row"><span>${t("speech_lang")}</span><select id="sSpeech">
        <option value="">${t("speech_auto")}</option>${["ru", "uk", "en"].map((l) => `<option value="${l}" ${l === s.speech_lang ? "selected" : ""}>${t("lang_" + l)}</option>`).join("")}</select></div>
${MOBILE ? "" : `      <div class="set-row"><span>${t("speech_model")}</span><select id="sSize">
        <option value="small" ${s.whisper_size === "small" ? "selected" : ""}>${t("whisper_small")}</option>
        <option value="large-v3-turbo" ${s.whisper_size === "large-v3-turbo" ? "selected" : ""}>${t("whisper_turbo")}</option>
        <option value="base" ${s.whisper_size === "base" ? "selected" : ""}>${t("whisper_base")}</option></select></div>
      <div class="set-row"><span>${t("speech_device")}</span><select id="sDev">
        <option value="auto" ${s.whisper_device !== "cpu" ? "selected" : ""}>${t("dev_auto")}</option>
        <option value="cpu" ${s.whisper_device === "cpu" ? "selected" : ""}>${t("dev_cpu")}</option></select></div>
      <div class="set-row"><span>${t("mic")}</span><select id="sMic"><option value="">${t("mic_default")}</option>
        ${mics.map((x) => `<option ${x === s.mic ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></div>`}</div>
${MOBILE ? "" : `    <div class="set-sec"><h3>${t("models")}</h3>
      <div class="set-row"><span>${t("model_voice")}</span><span class="status" id="stV">…</span></div>
      <div class="set-row"><span>${t("model_search")}</span><span class="status" id="stS">…</span></div>
      <p class="muted">${t("prepare_hint")}</p><button class="btn small" id="sPrep">⬇ ${t("prepare")}</button></div>`}
${MOBILE ? `<div class="set-sec" id="sSync"><h3>💻 ${t("pc_title")}</h3><div id="sSyncBody"></div></div>` : `    <div class="set-sec" id="sSync"><h3>📱 ${t("sync_title")}</h3>
      <label class="set-row toggle"><span>${t("sync_on")}</span><input type="checkbox" id="sSyncOn" ${s.sync_on ? "checked" : ""}></label>
      <p class="muted">${t("sync_hint")}</p><div id="sSyncBody"></div></div>`}
${MOBILE ? "" : `    <div class="set-sec"><h3>${t("backup_title")}</h3><p class="muted">${t("backup_hint")}</p>
      <p class="status" id="bLast"></p>
      <button class="btn small primary" id="bSave">💾 ${t("backup_save")}</button>
      <button class="btn small" id="bRest">♻ ${t("backup_restore")}</button>
      <input type="file" id="bFile" accept=".magicroom,.zip" hidden></div>
    <div class="set-sec"><h3>${t("data")}</h3><p class="muted">${t("data_hint")}</p><button class="btn small" id="sData">📂 ${t("open_folder")}</button></div>`}
    <div class="btns"><button class="btn primary" data-x>${t("close")}</button></div>`, "wide");
  const save = async (patch) => {
    S.settings = await api("/api/settings", { json: patch });
    document.body.dataset.theme = S.settings.theme;
  };
  $("#sUi", m).onclick = async (e) => {
    const b = e.target.closest("[data-fz]");
    if (!b) return;
    await save({ font: parseFloat(b.dataset.fz) });
    applyFont();
    m.querySelectorAll("[data-fz]").forEach((x) => x.classList.toggle("on", x === b));
  };
  $("#sText", m).onclick = async (e) => {
    const b = e.target.closest("[data-tz]");
    if (!b) return;
    await save({ text_font: parseFloat(b.dataset.tz) });
    applyFont();
    m.querySelectorAll("[data-tz]").forEach((x) => x.classList.toggle("on", x === b));
  };
  $(".themes", m).onclick = async (e) => {
    const b = e.target.closest("[data-th]");
    if (!b) return;
    await save({ theme: b.dataset.th });
    m.querySelectorAll(".theme-opt").forEach((x) => x.classList.toggle("on", x === b));
  };
  $("#sLang", m).onchange = async (e) => { await save({ lang: e.target.value }); closeModal(); translatePage(); renderSections(); renderTree(); rerender(); settingsDialog(); };
  $("#sSpeech", m).onchange = (e) => save({ speech_lang: e.target.value });
  $("#sCity", m).onchange = (e) => save({ city: e.target.value });
  $("#sOwner", m).oninput = (e) => { S.settings.owner = e.target.value; showOwner(); };
  $("#sOwner", m).onchange = (e) => save({ owner: e.target.value.trim() });
  if (MOBILE) {   // телефон: вместо QR-кода — связь с компьютером
    window.MR_MOBILE.renderSync($("#sSyncBody", m));
    $("[data-x]", m).onclick = closeModal;
    return;
  }
  $("#sSize", m).onchange = (e) => save({ whisper_size: e.target.value });
  $("#sMic", m).onchange = (e) => save({ mic: e.target.value });
  $("#sDev", m).onchange = (e) => save({ whisper_device: e.target.value });
  const drawSync = async () => {
    const box = $("#sSyncBody", m);
    if (!$("#sSyncOn", m).checked) { box.innerHTML = ""; return; }
    let d;
    try { d = await api("/api/sync"); } catch (e) { box.innerHTML = `<p class="muted">${t("error", e.message)}</p>`; return; }
    const ago = (iso) => iso ? new Date(iso).toLocaleString(S.settings.lang === "en" ? "en-GB" : S.settings.lang, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
    box.innerHTML = `${d.firewall === "missing" ? `<div class="fw-warn"><b>⚠ ${t("fw_title")}</b><p>${t("fw_text")}</p>
        <button class="btn primary small" id="sFw">🛡 ${t("fw_btn")}</button></div>` : ""}
      <div class="sync-pair"><div class="sync-qr">${d.qr}</div>
        <div class="sync-steps"><b>${t("sync_how")}</b><ol><li>${t("sync_s1")}</li><li>${t("sync_s2")}</li><li>${t("sync_s3")}</li></ol>
        <p class="muted">${t("sync_addr")}: <code>${esc((d.ips || []).join(", "))}:${d.port}</code></p>
        <details class="sync-link"><summary class="muted">${t("sync_link")}</summary><code id="sLinkTxt">${esc(d.link || "")}</code>
          <button class="btn small" id="sLinkCopy">📋 ${t("sync_copy")}</button></details>
        <p class="muted">${t("sync_firewall")}</p></div></div>
      ${d.devices.length ? `<div class="sync-devs"><b>${t("sync_devices")}</b>${d.devices.map((x) => `<div class="sync-dev">📱 ${esc(x.name || "—")}
        <span class="muted">· ${t("sync_last", ago(x.last))}</span><button class="btn small" data-forget="${x.id}">${t("sync_forget")}</button></div>`).join("")}</div>` : ""}
      <button class="btn small" id="sSyncReset">🔑 ${t("sync_reset")}</button>`;
    box.querySelectorAll("[data-forget]").forEach((b) => (b.onclick = async () => { await api("/api/sync/forget", { json: { id: b.dataset.forget } }); drawSync(); }));
    if ($("#sFw", box)) $("#sFw", box).onclick = async () => {
      await api("/api/sync/firewall", { method: "POST" });
      toast(t("fw_wait"));
      for (let i = 0; i < 20; i++) {
        await new Promise((ok) => setTimeout(ok, 1500));
        const x = await api("/api/sync");
        if (x.firewall === "ok") { toast("✅ " + t("fw_done")); return drawSync(); }
      }
    };
    $("#sLinkCopy", box).onclick = async () => {
      try { await navigator.clipboard.writeText(d.link); } catch (e) { const r = document.createRange(); r.selectNode($("#sLinkTxt", box)); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand("copy"); }
      toast(t("sync_copied"));
    };
    $("#sSyncReset", box).onclick = async () => { if (!confirm(t("sync_reset_q"))) return; await api("/api/sync/reset", { method: "POST" }); drawSync(); };
  };
  $("#sSyncOn", m).onchange = async (e) => { await save({ sync_on: e.target.checked }); drawSync(); };
  drawSync();
  $("#sData", m).onclick = () => api("/api/open-data", { method: "POST" });
  $("#sPrep", m).onclick = async () => { await api("/api/ai/prepare", { method: "POST" }); };
  const showLast = async () => {
    const b = (await api("/api/backup")).last;
    $("#bLast", m).textContent = b ? t("backup_last", fmtDate(b.at), b.path) : t("backup_never");
  };
  showLast();
  $("#bSave", m).onclick = async () => {
    const btn = $("#bSave", m);
    btn.disabled = true; btn.textContent = t("backup_working");
    try {
      const r = await api("/api/backup/export", { method: "POST" });
      if (!r.cancelled) toast(t("backup_saved", r.path));
      showLast();
    } catch (err) { toast(t("error", err.message)); }
    btn.disabled = false; btn.textContent = "💾 " + t("backup_save");
  };
  $("#bRest", m).onclick = () => $("#bFile", m).click();
  $("#bFile", m).onchange = async (ev) => {
    const file = ev.target.files[0];
    ev.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file, file.name);
    let info;
    try { info = await api("/api/backup/check", { method: "POST", body: fd }); }
    catch (err) { return toast(t("backup_bad")); }
    if (!confirm(t("backup_confirm", fmtDate(info.created), info.entries, info.folders, info.photos))) return;
    try {
      const r = await api("/api/backup/restore", { json: { token: info.token } });
      toast(t("restored", r.entries));
      setTimeout(() => location.reload(), 900);
    } catch (err) { toast(t("error", err.message)); }
  };
  $("[data-x]", m).onclick = closeModal;
  const st = (x) => {
    if (x.state === "downloading") return t("st_downloading", x.mb, x.total || "…");
    if (x.testing) return t("gpu_testing");
    return t("st_" + x.state) + (x.device ? ` · ${t(x.device === "gpu" ? "on_gpu" : "on_cpu")}` : "") + (x.error ? ` — ${x.error.slice(0, 80)}` : "");
  };
  const refresh = async () => {
    if ($("#modal").hidden || !$("#stV")) return;
    const a = await api("/api/ai/status");
    $("#stV").textContent = st(a.whisper);
    $("#stV").classList.toggle("ok", a.whisper.state === "ready" || a.whisper.state === "downloaded");
    const sr = a.search.state === "loading" && a.search.mb ? { state: "downloading", mb: a.search.mb, total: 250 } : a.search;
    $("#stS").textContent = st(sr);
    $("#stS").classList.toggle("ok", a.search.state === "ready");
    setTimeout(refresh, 1000);
  };
  refresh();
}

// ───── клиенты ─────
const money = (v) => (Math.round((+v || 0) * 100) / 100).toLocaleString(loc()) + " ₴";

async function viewClients() {
  const v = $("#view");
  v.innerHTML = `<div class="view-head"><span class="big-ico">👤</span><h1>${t("clients")}</h1><span class="spacer"></span>
      <input class="mini-search" id="cq" placeholder="${t("clients_search")}">
      <button class="btn" id="cMemos">📄 ${t("memos")}</button><button class="btn" id="cSes">＋ ${t("new_session")}</button><button class="btn primary" id="cNew">＋ ${t("new_client")}</button></div><div id="cList"></div>`;
  const draw = async () => {
    const list = await api(`/api/clients?q=${encodeURIComponent($("#cq").value.trim())}`);
    $("#cList").innerHTML = list.length ? `<div class="cards">${list.map((c) => `<div class="card client-card" data-c="${c.id}">
        <div class="cl-head">${avatarHtml(c.name, c.avatar_url || (c.avatar ? "/media/" + c.avatar : ""))}<h3>${esc(c.name || "—")}</h3></div>
        <div class="where">${[c.phone, c.messenger].filter(Boolean).map(esc).join(" · ")}</div>
        <div class="foot">${c.next_day ? `<span class="chip next">${t("next_visit", dayLabel(c.next_day, { day: "numeric", month: "short" }))}</span>` : ""}
          ${c.last_day ? `<span class="chip">${t("last_visit", dayLabel(c.last_day, { day: "numeric", month: "short" }))}</span>` : ""}
          ${c.n_sessions ? `<span class="chip">${t("n_sessions", c.n_sessions)}</span>` : ""}
          ${c.debt > 0 ? `<span class="chip debt">${t("debt", money(c.debt))}</span>` : ""}</div></div>`).join("")}</div>`
      : `<div class="empty"><div class="glyph">👤</div><p>${t("no_clients")}</p></div>`;
    $("#cList").querySelectorAll("[data-c]").forEach((c) => (c.onclick = () => go({ name: "client", id: c.dataset.c })));
  };
  let tm;
  $("#cq").oninput = () => { clearTimeout(tm); tm = setTimeout(draw, 250); };
  $("#cNew").onclick = () => clientDialog({}, (id) => go({ name: "client", id }));
  $("#cSes").onclick = () => sessionDialog({ day: isoDay(new Date()), status: "planned" }, draw);
  $("#cMemos").onclick = () => go({ name: "memos" });
  draw();
}

// ───── справочник соответствий (редактируемый) ─────
async function viewReference(cat) {
  let data = await api("/api/ref");
  if (!data.seeded) { await api("/api/ref/seed", { json: { cats: REFERENCE_BY_LANG[S.settings.lang] || REFERENCE_RU } }); data = await api("/api/ref"); }
  if (S.route.name !== "reference") return;
  const cats = data.cats;
  cat = cats.some((c) => c.id === (cat || S.refCat)) ? (cat || S.refCat) : (cats[0] || {}).id;
  const v = $("#view");
  v.innerHTML = `<div class="view-head"><span class="big-ico">📚</span><h1>${t("reference")}</h1><span class="spacer"></span>
      <input class="mini-search" id="refq" placeholder="${t("ref_search")}"></div>
    <div class="ref-tabs">${cats.map((c) => `<button class="chip ref-tab ${c.id === cat ? "on" : ""}" data-cat="${c.id}">${esc(c.icon)} ${esc(c.title)}</button>`).join("")}
      <button class="chip ref-tab add" id="refAddCat">＋ ${t("ref_new_cat")}</button></div>
    <div id="refBody"></div>`;
  const reload = (keep) => { S.refCat = keep || cat; viewReference(S.refCat); };
  const draw = () => {
    const q = $("#refq").value.trim().toLowerCase();
    const shown = q ? cats : cats.filter((c) => c.id === cat);
    let html = shown.map((c) => {
      const items = c.items.filter((it) => !q || (it.name + " " + it.keys + " " + it.body).toLowerCase().includes(q));
      if (q && !items.length) return "";
      return `${q ? `<h2 class="sub-h">${esc(c.icon)} ${esc(c.title)}</h2>` : `<div class="ref-cat-head">
          ${c.note ? `<div class="ref-note">⚠ ${esc(c.note)}</div>` : `<span class="spacer"></span>`}
          <button class="btn small" data-ecat="${c.id}">✎ ${t("ref_edit_cat")}</button></div>`}
        <div class="ref-grid">${items.map((it) => `<div class="card ref-item"><h3>${esc(it.name)}</h3>${it.keys ? `<div class="ref-k">${esc(it.keys)}</div>` : ""}
          <div class="ref-d">${esc(it.body)}</div>
          <div class="ref-acts"><button class="btn small ref-add" data-gi="${it.id}" data-c="${c.id}">＋ ${t("ref_to_grimoire")}</button><span class="spacer"></span>
            <button class="pbtn" data-ei="${it.id}" data-c="${c.id}" title="${t("edit")}">✎</button><button class="pbtn danger" data-di="${it.id}" title="${t("del")}">🗑</button></div></div>`).join("")}
          ${q ? "" : `<button class="card ref-new" data-ni="${c.id}">＋ ${t("ref_new_item")}</button>`}</div>`;
    }).join("");
    if (!cats.length) html = `<div class="empty"><div class="glyph">📚</div><p>${t("ref_empty")}</p></div>`;
    $("#refBody").innerHTML = html || `<div class="empty"><div class="glyph">📚</div><p>${t("no_results", esc(q))}</p></div>`;
    const find = (id) => { for (const c of cats) { const it = c.items.find((x) => x.id === id); if (it) return [c, it]; } return []; };
    $("#refBody").querySelectorAll("[data-gi]").forEach((b) => (b.onclick = () => {
      const [c, it] = find(b.dataset.gi);
      const herbs = /трав|свеч|камн|трав|herb|candle|stone/i.test(c.title) ? S.folders.find((f) => /трав|herb/i.test(f.name)) : null;
      newEntry({ title: it.name, body: it.body, ...(herbs ? { folder_id: herbs.id } : {}) });
    }));
    $("#refBody").querySelectorAll("[data-ei]").forEach((b) => (b.onclick = () => refItemDialog(find(b.dataset.ei)[1], cats, () => reload(b.dataset.c))));
    $("#refBody").querySelectorAll("[data-ni]").forEach((b) => (b.onclick = () => refItemDialog({ cat_id: b.dataset.ni }, cats, () => reload(b.dataset.ni))));
    $("#refBody").querySelectorAll("[data-di]").forEach((b) => (b.onclick = async () => {
      const [, it] = find(b.dataset.di);
      if (!confirm(t("ref_del_item_q", it.name))) return;
      await api(`/api/ref/items/${it.id}`, { method: "DELETE" }); toast(t("deleted")); reload();
    }));
    $("#refBody").querySelectorAll("[data-ecat]").forEach((b) => (b.onclick = () => refCatDialog(cats.find((c) => c.id === b.dataset.ecat), (id) => reload(id))));
  };
  v.querySelectorAll(".ref-tab[data-cat]").forEach((b) => (b.onclick = () => { S.refCat = b.dataset.cat; viewReference(b.dataset.cat); }));
  $("#refAddCat").onclick = () => refCatDialog({}, (id) => reload(id));
  $("#refq").oninput = draw;
  draw();
}

function refItemDialog(it, cats, onDone) {
  const m = modal(`<h2>📚 ${it.id ? t("ref_edit_item") : t("ref_new_item")}</h2><div class="form">
    <div class="row2"><div class="field"><label>${t("ref_name")}</label><input id="riN" value="${esc(it.name || "")}" placeholder="${t("ref_name_ph")}"></div>
      <div class="field"><label>${t("ref_cat")}</label><select id="riC">${cats.map((c) => `<option value="${c.id}" ${c.id === it.cat_id ? "selected" : ""}>${esc(c.icon)} ${esc(c.title)}</option>`).join("")}</select></div></div>
    <div class="field"><label>${t("ref_keys")}</label><input id="riK" value="${esc(it.keys || "")}" placeholder="${t("ref_keys_ph")}"></div>
    <div class="field"><label>${t("ref_body")} <button type="button" class="mic-btn" data-mic>🎙 ${t("dictate")}</button></label><textarea class="big" id="riB" placeholder="${t("ref_body_ph")}">${esc(it.body || "")}</textarea></div></div>
    <div class="btns">${it.id ? `<button class="btn danger" data-del>🗑 ${t("del")}</button>` : ""}<span style="flex:1"></span>
      <button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`, "wide");
  $("#modal").dataset.locked = "1";
  const collect = () => ({ ...it, name: $("#riN", m).value.trim(), cat_id: $("#riC", m).value, keys: $("#riK", m).value.trim(), body: $("#riB", m).value });
  $("[data-mic]", m).onclick = () => { const saved = collect(); startDictation({ onText: (txt) => refItemDialog({ ...saved, body: (saved.body ? saved.body.trimEnd() + "\n" : "") + txt }, cats, onDone), onCancel: () => refItemDialog(saved, cats, onDone) }); };
  $("[data-ok]", m).onclick = async () => {
    const d = collect();
    if (!d.name) return $("#riN", m).focus();
    await api("/api/ref/items", { json: d }); closeModal(); toast(t("saved")); onDone && onDone();
  };
  if (it.id) $("[data-del]", m).onclick = async () => { if (!confirm(t("ref_del_item_q", it.name))) return; await api(`/api/ref/items/${it.id}`, { method: "DELETE" }); closeModal(); onDone && onDone(); };
  $("[data-x]", m).onclick = closeModal;
  if (!it.id) $("#riN", m).focus();
}

function refCatDialog(c, onDone) {
  const icons = ["📚", "🕯", "📅", "🌙", "🌿", "💎", "🜂", "♈", "🔮", "🃏", "🧿", "🪬", "🕸", "🌹", "🔥", "💧", "🧂", "📿", "⛤", "✦"];
  const m = modal(`<h2>📚 ${c.id ? t("ref_edit_cat") : t("ref_new_cat")}</h2><div class="form">
    <div class="field"><label>${t("ref_cat_title")}</label><input id="rcT" value="${esc(c.title || "")}" placeholder="${t("ref_cat_ph")}"></div>
    <div class="field"><label>${t("ref_cat_icon")}</label><div class="icon-pick">${icons.map((i) => `<button type="button" class="ip ${i === (c.icon || "📚") ? "on" : ""}" data-ic="${i}">${i}</button>`).join("")}</div></div>
    <div class="field"><label>${t("ref_cat_note")}</label><textarea id="rcN" placeholder="${t("ref_cat_note_ph")}">${esc(c.note || "")}</textarea></div></div>
    <div class="btns">${c.id ? `<button class="btn danger" data-del>🗑 ${t("ref_del_cat")}</button>` : ""}<span style="flex:1"></span>
      <button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`);
  let icon = c.icon || "📚";
  m.querySelectorAll("[data-ic]").forEach((b) => (b.onclick = () => { icon = b.dataset.ic; m.querySelectorAll(".ip").forEach((x) => x.classList.toggle("on", x === b)); }));
  $("[data-ok]", m).onclick = async () => {
    const title = $("#rcT", m).value.trim();
    if (!title) return $("#rcT", m).focus();
    const r = await api("/api/ref/cats", { json: { ...c, items: undefined, title, icon, note: $("#rcN", m).value.trim() } });
    closeModal(); toast(t("saved")); onDone && onDone(r.id);
  };
  if (c.id) $("[data-del]", m).onclick = async () => {
    if (!confirm(t("ref_del_cat_q", c.title, (c.items || []).length))) return;
    await api(`/api/ref/cats/${c.id}`, { method: "DELETE" }); closeModal(); toast(t("deleted")); onDone && onDone(null);
  };
  $("[data-x]", m).onclick = closeModal;
  if (!c.id) $("#rcT", m).focus();
}

// ───── журнал раскладов ─────
const cardChip = (c) => `<span class="tcard ${c.reversed ? "rev" : ""}" title="${esc(c.pos || "")}">${esc(c.card || "?")}${c.reversed ? ` <i>${t("reversed_short")}</i>` : ""}</span>`;

async function viewReadings(client) {
  const v = $("#view");
  v.innerHTML = `<div class="view-head"><span class="big-ico">🃏</span><h1>${t("readings")}</h1><span class="spacer"></span>
      <input class="mini-search" id="rq" placeholder="${t("readings_search")}">
      <button class="btn primary" id="rNew">＋ ${t("reading_new")}</button></div>
    <div id="rStats"></div><div id="rList"></div>`;
  const draw = async () => {
    const list = await api(`/api/readings?q=${encodeURIComponent($("#rq").value.trim())}${client ? "&client=" + client : ""}`);
    if (S.route.name !== "readings") return;
    $("#rList").innerHTML = list.length ? `<div class="list">${list.map((r) => `<div class="card reading" data-r="${r.id}">
        ${r.photos[0] ? `<img class="thumb side-thumb" src="${r.photos[0].url}" alt="">` : ""}
        <div class="ses-head"><b>${esc(dayLabel(r.day, { day: "numeric", month: "long", year: "numeric" }))}</b>
          ${r.client_name ? `<span class="chip">👤 ${esc(r.client_name)}</span>` : ""}${r.spread ? `<span class="chip">${esc(r.spread)}</span>` : ""}</div>
        ${r.question ? `<div class="rq">❓ ${esc(r.question)}</div>` : ""}
        <div class="tcards">${r.cards.map(cardChip).join("")}</div>
        ${r.outcome ? `<div class="muted">✓ ${esc(r.outcome.slice(0, 140))}</div>` : ""}</div>`).join("")}</div>`
      : `<div class="empty"><div class="glyph">🃏</div><p>${t("readings_empty")}</p></div>`;
    $("#rList").querySelectorAll("[data-r]").forEach((c) => (c.onclick = () => go({ name: "reading", id: c.dataset.r })));
  };
  api("/api/readings/stats").then((st) => {
    if (st.cards.length >= 3 && $("#rStats")) $("#rStats").innerHTML = `<div class="tile r-stats"><span class="tile-cap">${t("cards_often")}</span>
      <div class="tcards">${st.cards.map(([n, k]) => `<span class="tcard">${esc(n)} <b>×${k}</b></span>`).join("")}</div></div>`;
  }).catch(() => {});
  let tm;
  $("#rq").oninput = () => { clearTimeout(tm); tm = setTimeout(draw, 250); };
  $("#rNew").onclick = () => readingDialog({ day: isoDay(new Date()), client_id: client || "" }, (id) => go({ name: "reading", id }));
  draw();
}

async function viewReading(id) {
  let r;
  try { r = await api(`/api/readings/${id}`); } catch (e) { return go({ name: "readings" }); }
  const v = $("#view");
  const block = (key, val) => val && val.trim() ? `<div class="block"><h4>${t(key)}</h4><div class="txt">${esc(val)}</div></div>` : "";
  v.innerHTML = `<div class="page"><div class="crumbs"><a id="rBack">🃏 ${t("readings")}</a></div>
    <h1>${esc(r.spread || t("reading"))}</h1>
    <div class="meta"><span>${esc(dayLabel(r.day, { day: "numeric", month: "long", year: "numeric" }))}</span>
      ${r.client_name ? `<a class="chip" id="rCl">👤 ${esc(r.client_name)}</a>` : ""}</div>
    ${block("r_question", r.question)}
    <div class="block"><h4>${t("r_cards")}</h4><div class="spread">${r.cards.map((c, i) => `<div class="scard ${c.reversed ? "rev" : ""}">
        <div class="sc-n">${i + 1}</div><div class="sc-face">${esc(c.card || "?")}</div>
        ${c.reversed ? `<div class="sc-rev">${t("reversed")}</div>` : ""}<div class="sc-pos">${esc(c.pos || "")}</div></div>`).join("")}</div></div>
    ${block("r_meaning", r.meaning)}${block("r_outcome", r.outcome)}${block("r_notes", r.notes)}
    ${r.photos.length ? `<div class="block"><h4>${t("photos")}</h4><div class="gallery">${r.photos.map((p) => `<img src="${p.url}" alt="">`).join("")}</div></div>` : ""}
    <div class="actions"><button class="btn" id="rBack2">← ${t("back")}</button><span class="spacer"></span>
      <button class="btn" id="rDown">${MOBILE ? "📤 " + t("share") : "⬇ " + t("download")}</button><button class="btn danger" id="rDel">🗑 ${t("del")}</button>
      <button class="btn primary" id="rEdit">✎ ${t("edit")}</button></div></div>`;
  $("#rBack").onclick = $("#rBack2").onclick = () => go({ name: "readings" });
  if ($("#rCl")) $("#rCl").onclick = () => go({ name: "client", id: r.client_id });
  v.querySelectorAll(".gallery img").forEach((img) => (img.onclick = () => lightbox(img.src)));
  $("#rEdit").onclick = () => readingDialog(r, () => viewReading(id));
  $("#rDel").onclick = async () => { if (!confirm(t("reading_del_q"))) return; await api(`/api/readings/${id}`, { method: "DELETE" }); toast(t("deleted")); go({ name: "readings" }); };
  $("#rDown").onclick = (ev) => {
    const lines = [];
    if (r.question) lines.push(`${t("r_question")}: ${r.question}`, "");
    r.cards.forEach((c, i) => lines.push(`${i + 1}. ${c.pos ? c.pos + " — " : ""}${c.card}${c.reversed ? " (" + t("reversed") + ")" : ""}`));
    if (r.meaning) lines.push("", t("r_meaning").toUpperCase(), r.meaning);
    if (r.outcome) lines.push("", t("r_outcome").toUpperCase(), r.outcome);
    readingDownload(ev, { title: (r.spread || t("reading")) + " · " + dayLabel(r.day, { day: "numeric", month: "long", year: "numeric" }), body: lines.join("\n"), client: r.client_name || "" });
  };
}

function readingDownload(ev, payload) {
  ev.stopPropagation(); closeMenu();
  if (MOBILE) return shareExport("/api/memos/export", payload);
  const mn = document.createElement("div");
  mn.className = "menu";
  mn.innerHTML = `<button data-f="pdf">📄 ${t("dl_pdf")}</button><button data-f="docx">📝 ${t("dl_word")}</button><button data-f="txt">🗒 ${t("dl_txt")}</button>`;
  document.body.appendChild(mn);
  const rr = ev.currentTarget.getBoundingClientRect(), z = menuZoom();
  mn.style.left = Math.min(rr.left, innerWidth - 300 * z) / z + "px";
  mn.style.top = Math.max(10, rr.top - 140 * z) / z + "px";
  mn.onclick = async (e2) => {
    const f = e2.target.closest("[data-f]")?.dataset.f; closeMenu(); if (!f) return;
    try { const res = await api("/api/memos/export", { json: { ...payload, fmt: f } }); if (!res.cancelled) toast(t("downloaded"), () => api("/api/reveal", { json: { path: res.path } })); }
    catch (err) { toast(t("error", err.message)); }
  };
  setTimeout(() => document.addEventListener("click", closeMenu, { once: true }), 0);
}

async function readingDialog(r, onDone) {
  const clients = await api("/api/clients");
  const T = TAROT[S.settings.lang] || TAROT.ru;
  const deck = tarotDeck(S.settings.lang);
  let cards = (r.cards || []).map((c) => ({ ...c }));
  const pending = [];
  const m = modal(`<h2>🃏 ${r.id ? t("reading_edit") : t("reading_new")}</h2><div class="form">
    <div class="row3"><div class="field"><label>${t("s_day")}</label><input type="date" id="rDay" value="${esc(r.day || isoDay(new Date()))}"></div>
      <div class="field"><label>${t("s_client")}</label><select id="rClient"><option value="">${t("r_for_self")}</option>
        ${clients.map((c) => `<option value="${c.id}" ${c.id === r.client_id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
      <div class="field"><label>${t("r_spread")}</label><select id="rSpread">${T.spreads.map(([n]) => `<option ${n === r.spread ? "selected" : ""}>${esc(n)}</option>`).join("")}
        ${r.spread && !T.spreads.some(([n]) => n === r.spread) ? `<option selected>${esc(r.spread)}</option>` : ""}</select></div></div>
    <div class="field"><label>${t("r_question")} <button type="button" class="mic-btn" data-mic="rQ">🎙 ${t("dictate")}</button></label><input id="rQ" value="${esc(r.question || "")}" placeholder="${t("r_question_ph")}"></div>
    <div class="field"><label>${t("r_cards")} <span class="muted lc">${t("r_cards_hint")}</span></label><div id="rCards" class="rcards"></div>
      <button type="button" class="btn small" id="rAddCard">＋ ${t("r_add_card")}</button></div>
    <datalist id="deckList">${deck.map((c) => `<option value="${esc(c)}">`).join("")}</datalist>
    <div class="field"><label>${t("r_meaning")} <button type="button" class="mic-btn" data-mic="rM">🎙 ${t("dictate")}</button></label><textarea class="big" id="rM" placeholder="${t("r_meaning_ph")}">${esc(r.meaning || "")}</textarea></div>
    <div class="row2"><div class="field"><label>${t("r_outcome")} <button type="button" class="mic-btn" data-mic="rO">🎙 ${t("dictate")}</button></label><textarea id="rO" placeholder="${t("r_outcome_ph")}">${esc(r.outcome || "")}</textarea></div>
      <div class="field"><label>${t("r_notes")}</label><textarea id="rN">${esc(r.notes || "")}</textarea></div></div>
    <div class="field"><label>${t("photos")}</label><div class="drop"><span id="rPh"></span>
      <button type="button" class="btn small" id="rPhAdd">📷 ${t("r_photo")}</button><input type="file" id="rPhIn" accept="image/*" multiple hidden></div></div>
    </div><div class="btns">${r.id ? `<button class="btn danger" data-del>🗑</button>` : ""}<span style="flex:1"></span>
      <button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`, "wide");
  $("#modal").dataset.locked = "1";
  const readCards = () => { cards = [...m.querySelectorAll(".rc")].map((row) => ({ pos: $(".rc-pos", row).value.trim(), card: $(".rc-card", row).value.trim(), reversed: $(".rc-rev", row).checked })); };
  const drawCards = () => {
    $("#rCards", m).innerHTML = cards.map((c, i) => `<div class="rc"><span class="rc-n">${i + 1}</span>
      <input class="rc-pos" value="${esc(c.pos || "")}" placeholder="${t("r_pos")}">
      <input class="rc-card" list="deckList" value="${esc(c.card || "")}" placeholder="${t("r_card_ph")}">
      <label class="rc-r"><input type="checkbox" class="rc-rev" ${c.reversed ? "checked" : ""}> ${t("reversed")}</label>
      <button type="button" class="pbtn danger" data-rm="${i}" title="${t("del")}">✕</button></div>`).join("");
    m.querySelectorAll("[data-rm]").forEach((b) => (b.onclick = () => { readCards(); cards.splice(+b.dataset.rm, 1); drawCards(); }));
    noAutofill(m);
  };
  const applySpread = () => {
    readCards();
    const sp = T.spreads.find(([n]) => n === $("#rSpread", m).value);
    if (!sp || !sp[1].length) { if (!cards.length) cards = [{}, {}, {}]; return drawCards(); }
    cards = sp[1].map((pos, i) => ({ ...(cards[i] || {}), pos }));
    drawCards();
  };
  if (!cards.length) applySpread(); else drawCards();
  $("#rSpread", m).onchange = applySpread;
  $("#rAddCard", m).onclick = () => { readCards(); cards.push({}); drawCards(); const ins = m.querySelectorAll(".rc-card"); ins[ins.length - 1].focus(); };
  const photos = [...(r.photos || [])];
  const drawPh = () => { $("#rPh", m).innerHTML = [...photos.map((p) => `<span class="ph"><img src="${p.url}"><button type="button" data-pdel="${p.id}">✕</button></span>`),
    ...pending.map((f, i) => `<span class="ph"><img src="${URL.createObjectURL(f)}"><button type="button" data-pend="${i}">✕</button></span>`)].join("");
    m.querySelectorAll("[data-pdel]").forEach((b) => (b.onclick = async () => { if (!confirm(t("delete_photo_q"))) return; await api(`/api/photos/${b.dataset.pdel}`, { method: "DELETE" }); photos.splice(photos.findIndex((x) => x.id === b.dataset.pdel), 1); drawPh(); }));
    m.querySelectorAll("[data-pend]").forEach((b) => (b.onclick = () => { pending.splice(+b.dataset.pend, 1); drawPh(); }));
  };
  drawPh();
  $("#rPhAdd", m).onclick = () => $("#rPhIn", m).click();
  $("#rPhIn", m).onchange = (e) => { pending.push(...[...e.target.files].filter((f) => f.type.startsWith("image/"))); drawPh(); };
  const collect = () => { readCards(); return { ...r, day: $("#rDay", m).value, client_id: $("#rClient", m).value, spread: $("#rSpread", m).value,
    question: $("#rQ", m).value, cards: cards.filter((c) => c.card || c.pos), meaning: $("#rM", m).value, outcome: $("#rO", m).value, notes: $("#rN", m).value }; };
  m.querySelectorAll("[data-mic]").forEach((b) => (b.onclick = () => {
    const saved = collect(), k = b.dataset.mic;
    const key = { rQ: "question", rM: "meaning", rO: "outcome" }[k];
    startDictation({ onText: (txt) => readingDialog({ ...saved, cards: saved.cards, [key]: (saved[key] ? saved[key].trimEnd() + (key === "question" ? " " : "\n") : "") + txt }, onDone),
      onCancel: () => readingDialog(saved, onDone) });
  }));
  $("[data-ok]", m).onclick = async () => {
    const d = collect();
    const res = await api("/api/readings", { json: d });
    if (pending.length) { const fd = new FormData(); pending.forEach((f) => fd.append("files", f)); await api(`/api/readings/${res.id}/photos`, { method: "POST", body: fd }); }
    closeModal(); toast(t("saved")); onDone && onDone(res.id);
  };
  if (r.id) $("[data-del]", m).onclick = async () => { if (!confirm(t("reading_del_q"))) return; await api(`/api/readings/${r.id}`, { method: "DELETE" }); closeModal(); go({ name: "readings" }); };
  $("[data-x]", m).onclick = closeModal;
}

// ───── памятки клиенту ─────
function memoFill(body, o) {
  const fmt = (iso) => iso ? dayLabel(iso, { day: "numeric", month: "long", year: "numeric" }) : "";
  const nx = o.next ? fmt(o.next) : t("memo_no_next");
  return body.replace(/\{(имя|ім'я|name)\}/g, o.name || "").replace(/\{(дата|date)\}/g, fmt(o.day)).replace(/\{(повтор|next)\}/g, nx);
}

async function memoGive(o, onClose) {
  const list = await api("/api/memos");
  if (!list.length) { toast(t("memos_empty")); return go({ name: "memos" }); }
  const m = modal(`<h2>📄 ${t("memo_give")}${o.name ? " · " + esc(o.name) : ""}</h2><div class="form">
    <div class="field"><label>${t("memo_pick")}</label><select id="mmT">${list.map((x) => `<option value="${x.id}">${esc(x.title)}</option>`).join("")}</select></div>
    <div class="field"><label>${t("memo_text")} <span class="muted lc">${t("memo_edit_hint")}</span></label><textarea class="big" id="mmB"></textarea></div></div>
    <div class="btns"><button class="btn" data-copy>📋 ${t("memo_copy")}</button>${MOBILE ? `<button class="btn primary" data-f="share">📤 ${t("share")}</button>` : `<button class="btn" data-f="docx">📝 Word</button><button class="btn primary" data-f="pdf">📄 PDF</button>`}
      <span style="flex:1"></span><button class="btn" data-x>${t("close")}</button></div>`, "wide");
  $("#modal").dataset.locked = "1";
  const fillNow = () => { const x = list.find((y) => y.id === $("#mmT", m).value); $("#mmB", m).value = memoFill(x.body, o); };
  fillNow();
  $("#mmT", m).onchange = fillNow;
  const title = () => list.find((y) => y.id === $("#mmT", m).value).title;
  $("[data-copy]", m).onclick = async () => {
    const txt = title() + "\n\n" + $("#mmB", m).value + (S.settings.memo_sign ? "\n\n" + S.settings.memo_sign : "");
    try { await navigator.clipboard.writeText(txt); }
    catch (e) { const ta = $("#mmB", m); const old = ta.value; ta.value = txt; ta.select(); document.execCommand("copy"); ta.value = old; }
    toast(t("memo_copied"));
  };
  m.querySelectorAll("[data-f]").forEach((b) => (b.onclick = async () => {
    try {
      const r = await api("/api/memos/export", { json: { fmt: b.dataset.f, title: title(), body: $("#mmB", m).value, client: o.name || "" } });
      if (r.path) toast(t("downloaded"), () => api("/api/reveal", { json: { path: r.path } }));
    } catch (err) { toast(t("error", err.message)); }
  }));
  $("[data-x]", m).onclick = () => { closeModal(); onClose && onClose(); };
}

async function viewMemos() {
  const list = await api("/api/memos");
  if (S.route.name !== "memos") return;
  const v = $("#view");
  v.innerHTML = `<div class="crumbs"><a id="mBack">👤 ${t("clients")}</a></div>
    <div class="view-head"><span class="big-ico">📄</span><h1>${t("memos")}</h1><span class="spacer"></span>
      <button class="btn primary" id="mNew">＋ ${t("memo_new")}</button></div>
    <p class="muted">${t("memos_hint")}</p>
    <div class="tile memo-sign"><div class="field"><label>${t("memo_sign")}</label>
      <textarea id="mSign" rows="2" placeholder="${t("memo_sign_ph")}">${esc(S.settings.memo_sign || "")}</textarea></div></div>
    ${list.length ? `<div class="cards">${list.map((x) => `<div class="card" data-m="${x.id}"><h3>📄 ${esc(x.title)}</h3><div class="snip">${esc(x.body.slice(0, 260))}</div></div>`).join("")}</div>`
      : `<div class="empty"><div class="glyph">📄</div><p>${t("memos_empty")}</p></div>`}`;
  $("#mBack").onclick = () => go({ name: "clients" });
  $("#mNew").onclick = () => memoDialog({}, viewMemos);
  let tm;
  $("#mSign").oninput = (e) => { clearTimeout(tm); tm = setTimeout(async () => { S.settings = await api("/api/settings", { json: { memo_sign: e.target.value } }); toast(t("saved")); }, 600); };
  v.querySelectorAll("[data-m]").forEach((c) => (c.onclick = () => memoDialog(list.find((x) => x.id === c.dataset.m), viewMemos)));
}

function memoDialog(x, onDone) {
  const m = modal(`<h2>📄 ${x.id ? t("memo_edit") : t("memo_new")}</h2><div class="form">
    <div class="field"><label>${t("memo_title")}</label><input id="mdT" value="${esc(x.title || "")}" placeholder="${t("memo_title_ph")}"></div>
    <div class="field"><label>${t("memo_text")} <button type="button" class="mic-btn" data-mic>🎙 ${t("dictate")}</button></label><textarea class="big" id="mdB">${esc(x.body || "")}</textarea></div>
    <p class="muted">${t("memo_tokens")}</p>
    <div class="tokens">${t("memo_token_list").map((tk) => `<button type="button" class="chip tk" data-tk="${esc(tk)}">${esc(tk)}</button>`).join("")}</div></div>
    <div class="btns">${x.id ? `<button class="btn danger" data-del>🗑 ${t("del")}</button>` : ""}<span style="flex:1"></span>
      <button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`, "wide");
  $("#modal").dataset.locked = "1";
  const ta = $("#mdB", m);
  const collect = () => ({ ...x, title: $("#mdT", m).value.trim(), body: ta.value });
  m.querySelectorAll("[data-tk]").forEach((b) => (b.onclick = () => {
    const p = ta.selectionStart ?? ta.value.length;
    ta.value = ta.value.slice(0, p) + b.dataset.tk + ta.value.slice(ta.selectionEnd ?? p);
    ta.focus(); ta.selectionStart = ta.selectionEnd = p + b.dataset.tk.length;
  }));
  $("[data-mic]", m).onclick = () => { const saved = collect(); startDictation({ onText: (txt) => memoDialog({ ...saved, body: (saved.body ? saved.body.trimEnd() + "\n" : "") + txt }, onDone), onCancel: () => memoDialog(saved, onDone) }); };
  $("[data-ok]", m).onclick = async () => {
    const d = collect();
    if (!d.title) return $("#mdT", m).focus();
    await api("/api/memos", { json: d }); closeModal(); toast(t("saved")); onDone && onDone();
  };
  if (x.id) $("[data-del]", m).onclick = async () => { if (!confirm(t("memo_del_q", x.title))) return; await api(`/api/memos/${x.id}`, { method: "DELETE" }); closeModal(); onDone && onDone(); };
  $("[data-x]", m).onclick = closeModal;
  if (!x.id) $("#mdT", m).focus();
}

async function clientDialog(c, onDone) {
  if (!S.cities) { try { const cr = await api("/api/cities"); S.cities = cr.cities.map((k) => cr.names[k] || k); } catch (e) { S.cities = []; } }
  const f = (k, label, ph = "", type = "text") => `<div class="field"><label>${t(label)}</label><input id="c_${k}" type="${type}" value="${esc(c[k] || "")}" placeholder="${ph}"></div>`;
  const m = modal(`<h2>${c.id ? t("edit_client") : t("new_client")}</h2><div class="form">
    ${f("name", "client_name")}<div class="row2">${f("phone", "phone", "+380…", "tel")}${f("messenger", "messenger", "@…")}</div>
    <div class="row3">${f("birth_date", "birth_date", "", "date")}${f("birth_time", "birth_time", "", "time")}
      <div class="field"><label>${t("birth_place")}</label><input id="c_birth_place" list="cityList" value="${esc(c.birth_place || "")}" placeholder="${t("birth_place_ph")}"></div></div>
    <datalist id="cityList">${(S.cities || []).map((x) => `<option value="${esc(x)}">`).join("")}</datalist>
    <p class="muted small-note">${t("birth_hint")}</p>
    ${f("source", "source", t("source_ph"))}
    <div class="field"><label>${t("client_notes")} <button type="button" class="mic-btn" data-mic="c_notes">🎙 ${t("dictate")}</button></label><textarea id="c_notes">${esc(c.notes || "")}</textarea></div></div>
    <div class="btns"><button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`, "wide");
  $("#c_name", m).focus();
  $("[data-mic]", m).onclick = () => {
    const saved = collect();
    startDictation({ onText: (txt) => clientDialog({ ...saved, notes: (saved.notes ? saved.notes + "\n" : "") + txt }, onDone), onCancel: () => clientDialog(saved, onDone) });
  };
  const collect = () => ({ id: c.id, name: $("#c_name", m).value.trim(), phone: $("#c_phone", m).value.trim(), messenger: $("#c_messenger", m).value.trim(),
    birth_date: $("#c_birth_date", m).value, birth_time: $("#c_birth_time", m).value, birth_place: $("#c_birth_place", m).value.trim(), source: $("#c_source", m).value.trim(), notes: $("#c_notes", m).value });
  $("[data-ok]", m).onclick = async () => {
    const data = collect();
    if (!data.name) return $("#c_name", m).focus();
    const r = await api("/api/clients", { json: data });
    closeModal(); toast(t("saved"));
    onDone && onDone(r.id);
  };
  $("[data-x]", m).onclick = closeModal;
}

function avatarHtml(name, url, cls = "") {
  return url ? `<img class="avatar ${cls}" src="${url}" alt="">`
    : `<span class="avatar ${cls} noimg">${esc(((name || "?").trim()[0] || "?").toUpperCase())}</span>`;
}

function natalHtml(c) {
  const n = c.natal;
  if (!n) return "";
  const sg = (k) => `${SIGN_GLYPH[k]} ${signIn(k)}`;
  const items = [
    `☉ ${t("nat_sun")} ${sg(n.sun)}`,
    `☽ ${t("nat_moon")} ${sg(n.moon)}${n.moon_sure ? "" : ` <span class="muted" title="${t("nat_need_time")}">?</span>`}`,
    n.lunar_day ? `🌙 ${t("lunar_day_n", n.lunar_day)}${n.lunar_day_sure ? "" : ` <span class="muted" title="${t("nat_need_time")}">≈</span>`}` : "",
    `✦ ${t("nat_destiny")} <b>${n.destiny}</b>`,
    `🐉 ${t("nat_east", t("elements")[n.element], t("animals")[n.animal])}`,
    `${t("nat_age", n.age)}`,
  ].filter(Boolean);
  return `<div class="natal">${items.map((x) => `<span class="nat-i">${x}</span>`).join("")}</div>
    ${!c.birth_time ? `<div class="muted small-note">${t("nat_hint_time")}</div>` : ""}`;
}

async function viewClient(id) {
  let c;
  try { c = await api(`/api/clients/${id}`); } catch (e) { return go({ name: "clients" }); }
  const v = $("#view");
  const stName = { planned: t("st_planned"), done: t("st_done"), cancelled: t("st_cancelled") };
  const row = (k, val) => val ? `<div><span class="muted">${t(k)}:</span> ${esc(val)}</div>` : "";
  v.innerHTML = `<div class="crumbs"><a id="cBack">👤 ${t("clients")}</a></div>
    <div class="view-head">${avatarHtml(c.name, c.photos[0] && c.photos[0].url, "big")}<h1>${esc(c.name)}</h1><span class="spacer"></span>
      <button class="btn" id="cMemo">📄 ${t("memo_give")}</button><button class="btn" id="cEdit">✎ ${t("edit_client")}</button><button class="btn primary" id="cAdd">＋ ${t("new_session")}</button></div>
    <div class="client-top tile">
      <div class="client-info">${row("phone", c.phone)}${row("messenger", c.messenger)}${row("birth_date", c.birth_date ? dayLabel(c.birth_date, { day: "numeric", month: "long", year: "numeric" }) : "")}${row("source", c.source)}
        ${natalHtml(c)}
        ${c.notes ? `<div class="client-notes">${esc(c.notes)}</div>` : ""}</div>
      <div class="client-sum"><div><span class="muted">${t("sessions_n")}</span><b>${c.sessions.length}</b></div>
        <div><span class="muted">${t("total_paid", "")}</span><b>${money(c.total)}</b></div>
        ${c.debt > 0 ? `<div class="debt"><span>${t("debts")}</span><b>${money(c.debt)}</b></div>` : ""}</div></div>
    <div class="tile client-photos"><div class="tile-head"><span class="tile-cap">${t("photos")}</span>
        <button class="btn primary small" id="cPhAdd">📷 ${t("add_photos")}</button></div>
      <input type="file" id="cPhFile" accept="image/*" multiple hidden>
      ${c.photos.length ? `<div class="gallery">${c.photos.map((p) => `<span class="ph"><img src="${p.url}" alt=""><button class="ph-del" data-phdel="${p.id}" title="${t("del")}">🗑</button></span>`).join("")}</div>`
        : `<p class="muted">${t("client_photos_hint")}</p>`}</div>
    <div id="cReadings"></div>
    <h2 class="sub-h">${t("sessions_title")}</h2>
    ${c.sessions.length ? `<div class="list">${c.sessions.map((s) => `<div class="card session st-${s.status}" data-s="${s.id}">
        <div class="ses-head"><b>${esc(dayLabel(s.day, { day: "numeric", month: "long", year: "numeric" }))}${s.time ? " · " + esc(s.time) : ""}</b>
          <span class="chip st">${stName[s.status] || s.status}</span>
          ${s.amount ? `<span class="chip ${s.paid < s.amount && s.status === "done" ? "debt" : ""}">${money(s.paid)} / ${money(s.amount)}</span>` : ""}</div>
        ${s.request ? `<div><span class="muted">${t("request")}:</span> ${esc(s.request)}</div>` : ""}
        ${s.work ? `<div><span class="muted">${t("work")}:</span> ${esc(s.work)}</div>` : ""}
        ${s.entries.length ? `<div>${s.entries.map((e) => `<a class="plink" data-e3="${e.id}">✦ ${esc(e.title)}</a>`).join(" ")}</div>` : ""}
        ${s.result ? `<div><span class="muted">${t("result")}:</span> ${esc(s.result)}</div>` : ""}
        ${s.followup ? `<div class="muted">↻ ${t("followup")}: ${esc(dayLabel(s.followup, { day: "numeric", month: "long" }))}</div>` : ""}
        ${s.notes ? `<div class="muted">${esc(s.notes)}</div>` : ""}</div>`).join("")}</div>` : `<p class="muted">${t("no_sessions")}</p>`}
    <div class="actions"><button class="btn danger" id="cDel">🗑 ${t("del")}</button></div>`;
  $("#cBack").onclick = () => go({ name: "clients" });
  $("#cPhAdd").onclick = () => $("#cPhFile").click();
  const upload = async (files) => {
    files = [...files].filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    const fd = new FormData(); files.forEach((f) => fd.append("files", f));
    await api(`/api/clients/${id}/photos`, { method: "POST", body: fd });
    toast(t("saved")); viewClient(id);
  };
  $("#cPhFile").onchange = (e) => upload(e.target.files);
  const box = v.querySelector(".client-photos");
  box.ondragover = (e) => { e.preventDefault(); box.classList.add("over"); };
  box.ondragleave = () => box.classList.remove("over");
  box.ondrop = (e) => { e.preventDefault(); box.classList.remove("over"); upload(e.dataTransfer.files); };
  box.querySelectorAll(".gallery img").forEach((img) => (img.onclick = () => lightbox(img.src)));
  box.querySelectorAll("[data-phdel]").forEach((b) => (b.onclick = async () => {
    if (!confirm(t("delete_photo_q"))) return;
    await api(`/api/photos/${b.dataset.phdel}`, { method: "DELETE" }); viewClient(id); }));
  $("#cEdit").onclick = () => clientDialog(c, () => viewClient(id));
  api(`/api/readings?client=${id}`).then((rs) => {
    $("#cReadings").innerHTML = `<div class="tile c-read"><div class="tile-head"><span class="tile-cap">🃏 ${t("readings")}${rs.length ? ` (${rs.length})` : ""}</span>
      <button class="btn small" id="cRNew">＋ ${t("reading_new")}</button></div>
      ${rs.slice(0, 5).map((r) => `<a class="mlink" data-rd="${r.id}"><b>${esc(dayLabel(r.day, { day: "numeric", month: "short", year: "numeric" }))}</b>${r.question ? " — " + esc(r.question.slice(0, 70)) : ""}
        <div class="tcards">${r.cards.slice(0, 6).map(cardChip).join("")}</div></a>`).join("") || `<p class="muted">${t("readings_none_client")}</p>`}</div>`;
    $("#cReadings").querySelectorAll("[data-rd]").forEach((a) => (a.onclick = () => go({ name: "reading", id: a.dataset.rd })));
    $("#cRNew").onclick = () => readingDialog({ day: isoDay(new Date()), client_id: id }, (rid) => go({ name: "reading", id: rid }));
  }).catch(() => {});
  $("#cMemo").onclick = () => {
    const last = c.sessions.find((x) => x.status === "done") || c.sessions[0] || {};
    const next = c.sessions.filter((x) => x.status === "planned" && x.day >= isoDay(new Date())).map((x) => x.day).sort()[0] || last.followup || "";
    memoGive({ name: c.name, day: last.day || isoDay(new Date()), next });
  };
  $("#cAdd").onclick = () => sessionDialog({ client_id: id, day: isoDay(new Date()), status: "planned" }, () => viewClient(id));
  $("#cDel").onclick = async () => { if (confirm(t("delete_client_q", c.name))) { await api(`/api/clients/${id}`, { method: "DELETE" }); toast(t("deleted")); go({ name: "clients" }); } };
  v.querySelectorAll("[data-s]").forEach((el) => (el.onclick = (e) => {
    if (e.target.closest("[data-e3]")) return go({ name: "entry", id: e.target.closest("[data-e3]").dataset.e3 });
    sessionDialog(c.sessions.find((x) => x.id === el.dataset.s), () => viewClient(id));
  }));
}

async function sessionDialog(sx, onDone) {
  const [clients, entries] = await Promise.all([api("/api/clients"), api("/api/entries")]);
  const sel = new Set(sx.entry_ids || []);
  const m = modal(`<h2>${sx.id ? t("sessions_title") : t("new_session")}</h2><div class="form">
    <div class="row2"><div class="field"><label>${t("s_client")}</label><select id="sClient"><option value="">${t("choose_client")}</option>
      ${clients.map((c) => `<option value="${c.id}" ${c.id === sx.client_id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
      <option value="__new">＋ ${t("new_client")}…</option></select></div>
      <div class="field"><label>${t("s_status")}</label><select id="sStatus">${["planned", "done", "cancelled"].map((k) => `<option value="${k}" ${k === (sx.status || "planned") ? "selected" : ""}>${t("st_" + k)}</option>`).join("")}</select></div></div>
    <div class="row2"><div class="field"><label>${t("s_day")}</label><input type="date" id="sDay" value="${esc(sx.day || isoDay(new Date()))}"></div>
      <div class="field"><label>${t("s_time")}</label><input type="time" id="sTime" value="${esc(sx.time || "")}"></div></div>
    <div class="field"><label>${t("request")} <button type="button" class="mic-btn" data-mic="sReq">🎙 ${t("dictate")}</button></label><textarea id="sReq" placeholder="${t("request_ph")}">${esc(sx.request || "")}</textarea></div>
    <div class="field"><label>${t("work")} <button type="button" class="mic-btn" data-mic="sWork">🎙 ${t("dictate")}</button></label><textarea id="sWork" placeholder="${t("work_ph")}">${esc(sx.work || "")}</textarea></div>
    <div class="field"><label>${t("used_entries")} <input class="mini-search" id="sFilt" placeholder="${t("filter_entries")}"></label>
      <div class="pick" id="sPick">${entries.map((e) => `<label class="pick-i" data-t="${esc((e.title || "").toLowerCase())}"><input type="checkbox" value="${e.id}" ${sel.has(e.id) ? "checked" : ""}> ${esc((folderById(e.folder_id) || {}).icon || "✦")} ${esc(e.title || t("untitled"))}</label>`).join("")}</div><div id="sMoon"></div></div>
    <div class="row2"><div class="field"><label>${t("amount")}</label><input id="sAmount" inputmode="decimal" value="${sx.amount || ""}"></div>
      <div class="field"><label>${t("paid")} <button class="fmic" id="sFull">✓ ${t("paid_full")}</button></label><input id="sPaid" inputmode="decimal" value="${sx.paid || ""}"></div></div>
    <div class="field"><label>${t("result")} <button type="button" class="mic-btn" data-mic="sRes">🎙 ${t("dictate")}</button></label><textarea id="sRes">${esc(sx.result || "")}</textarea></div>
    <div class="row2"><div class="field"><label>${t("followup")}</label><input type="date" id="sFol" value="${esc(sx.followup || "")}">
        <div class="quick">${[7, 14, 21, 40].map((n) => `<button class="fmic" data-plus="${n}">${t("in_days", n)}</button>`).join("")}</div></div>
      <div class="field"><label>${t("s_notes")}</label><textarea id="sNotes">${esc(sx.notes || "")}</textarea></div></div>
    </div><div class="btns">${sx.id ? `<button class="btn danger" data-del>🗑</button>` : ""}<button class="btn" data-memo>📄 ${t("memo_give")}</button><span style="flex:1"></span><button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`, "wide");
  $("#modal").dataset.locked = "1";
  const collect = () => ({ ...sx, client_id: $("#sClient", m).value, status: $("#sStatus", m).value, day: $("#sDay", m).value, time: $("#sTime", m).value,
    request: $("#sReq", m).value, work: $("#sWork", m).value, entry_ids: [...m.querySelectorAll("#sPick input:checked")].map((x) => x.value),
    amount: $("#sAmount", m).value, paid: $("#sPaid", m).value, result: $("#sRes", m).value, followup: $("#sFol", m).value, notes: $("#sNotes", m).value });
  $("#sClient", m).onchange = (e) => {
    if (e.target.value !== "__new") return;
    const saved = collect();
    clientDialog({}, (cid) => sessionDialog({ ...saved, client_id: cid }, onDone));
  };
  const sm = () => moonHint($("#sMoon", m), [...m.querySelectorAll("#sPick input:checked")].map((x) => x.value),
    (d) => { $("#sDay", m).value = d; toast(t("mh_done")); });
  $("#sPick", m).addEventListener("change", sm); sm();
  $("[data-memo]", m).onclick = () => {
    const saved = collect();
    const cl = clients.find((x) => x.id === saved.client_id);
    memoGive({ name: cl ? cl.name : "", day: saved.day, next: saved.followup }, () => sessionDialog(saved, onDone));
  };
  $("#sFilt", m).oninput = (e) => { const q = e.target.value.toLowerCase(); m.querySelectorAll(".pick-i").forEach((x) => (x.hidden = q && !x.dataset.t.includes(q))); };
  $("#sFull", m).onclick = (e) => { e.preventDefault(); $("#sPaid", m).value = $("#sAmount", m).value; if ($("#sStatus", m).value === "planned") $("#sStatus", m).value = "done"; };
  m.querySelectorAll("[data-plus]").forEach((b) => (b.onclick = (e) => { e.preventDefault(); $("#sFol", m).value = addDays($("#sDay", m).value || isoDay(new Date()), +b.dataset.plus); }));
  m.querySelectorAll("[data-mic]").forEach((b) => (b.onclick = (e) => {
    e.preventDefault();
    const saved = collect(), field = b.dataset.mic, key = { sReq: "request", sWork: "work", sRes: "result" }[field];
    startDictation({ onText: (txt) => sessionDialog({ ...saved, [key]: (saved[key] ? saved[key].trimEnd() + "\n" : "") + txt }, onDone), onCancel: () => sessionDialog(saved, onDone) });
  }));
  $("[data-ok]", m).onclick = async () => {
    const data = collect();
    if (!data.client_id || data.client_id === "__new") return $("#sClient", m).focus();
    await api("/api/sessions", { json: data });
    closeModal(); toast(t("saved")); onDone && onDone();
  };
  if ($("[data-del]", m)) $("[data-del]", m).onclick = async () => { if (confirm(t("delete_session_q"))) { await api(`/api/sessions/${sx.id}`, { method: "DELETE" }); closeModal(); onDone && onDone(); } };
  $("[data-x]", m).onclick = closeModal;
}

// ───── финансы ─────
const CATS = { expense: ["materials", "ads", "rent", "study", "other"], income: ["session", "sale", "other"] };
async function viewFinances(period) {
  const d = await api(`/api/money?period=${period}`);
  if (S.route.name !== "finances") return;
  const v = $("#view");
  const max = Math.max(1, ...d.months.map((x) => Math.max(x.income, x.expense)));
  const mName = (k) => new Date(k + "-15").toLocaleDateString(loc(), { month: "short" });
  const catName = (c) => (c ? t("cat_" + c) : "");
  v.innerHTML = `<div class="view-head"><span class="big-ico">₴</span><h1>${t("finances")}</h1><span class="spacer"></span>
      <div class="seg">${["week", "month", "year", "all"].map((p) => `<button class="${p === period ? "on" : ""}" data-p="${p}">${t("p_" + p)}</button>`).join("")}</div></div>
    <div class="kpis">
      <div class="tile kpi"><span class="tile-cap">${t("income")}</span><b class="pos">${money(d.income)}</b></div>
      <div class="tile kpi"><span class="tile-cap">${t("expense")}</span><b class="neg">${money(d.expense)}</b></div>
      <div class="tile kpi"><span class="tile-cap">${t("balance")}</span><b>${money(d.balance)}</b></div>
      <div class="tile kpi"><span class="tile-cap">${t("sessions_n")} · ${t("avg_check")}</span><b>${d.sessions} · ${money(d.avg)}</b></div></div>
    <div class="fin-grid">
      <div class="tile"><div class="tile-head"><span class="tile-cap">${t("operations")}</span>
          <span><button class="btn small" id="fInc">＋ ${t("add_income")}</button> <button class="btn small" id="fExp">＋ ${t("add_expense")}</button></span></div>
        ${d.rows.length ? `<div class="ops">${d.rows.map((r) => `<div class="op" data-m="${r.id}" data-linked="${r.session_id ? 1 : 0}">
            <span class="op-day">${esc(dayLabel(r.day, { day: "numeric", month: "short" }))}</span>
            <span class="op-txt">${esc(r.note || catName(r.category))}${r.client_name && !(r.note || "").startsWith(r.client_name) ? ` <span class="muted">· ${esc(r.client_name)}</span>` : ""}
              ${r.category && r.note ? `<span class="muted"> · ${esc(catName(r.category))}</span>` : ""}</span>
            <b class="${r.kind === "income" ? "pos" : "neg"}">${r.kind === "income" ? "+" : "−"}${money(r.amount)}</b></div>`).join("")}</div>`
          : `<p class="muted">${t("no_money")}</p>`}
        <p style="margin-top:14px"><button class="btn small" id="fCsv">⬇ ${t("export_csv")}</button></p></div>
      <div class="fin-side">
        <div class="tile"><span class="tile-cap">${t("debts")}</span>${d.debts.length ? d.debts.map((s) => `<a class="mlink" data-cl="${s.client_id}">${esc(s.client_name || "")}
            <span class="muted">· ${esc(dayLabel(s.day, { day: "numeric", month: "short" }))}</span> <b class="neg" style="float:right">${money(s.amount - s.paid)}</b></a>`).join("") : `<p class="muted">${t("no_debts")}</p>`}</div>
        <div class="tile"><span class="tile-cap">${t("by_month")}</span><div class="bars">${d.months.map((x) => `<div class="bar-col" title="${mName(x.month)}: +${money(x.income)} / −${money(x.expense)}">
            <div class="bar-pair"><i class="b-in" style="height:${(x.income / max) * 100}%"></i><i class="b-ex" style="height:${(x.expense / max) * 100}%"></i></div><span>${mName(x.month)}</span></div>`).join("")}</div>
          <div class="legend"><span><i class="b-in"></i> ${t("income")}</span><span><i class="b-ex"></i> ${t("expense")}</span></div></div>
      </div></div>`;
  v.querySelectorAll("[data-p]").forEach((b) => (b.onclick = () => go({ name: "finances", period: b.dataset.p })));
  v.querySelectorAll("[data-cl]").forEach((a) => (a.onclick = () => go({ name: "client", id: a.dataset.cl })));
  const reload = () => viewFinances(period);
  $("#fInc").onclick = () => moneyDialog({ kind: "income", category: "sale" }, reload);
  $("#fExp").onclick = () => moneyDialog({ kind: "expense", category: "materials" }, reload);
  $("#fCsv").onclick = async () => { const r = await api("/api/money/export", { json: { period } }); if (!r.cancelled) toast(t("downloaded"), () => api("/api/reveal", { json: { path: r.path } })); };
  v.querySelectorAll("[data-m]").forEach((el) => (el.onclick = () => {
    if (el.dataset.linked === "1") return toast(t("linked_session"));
    moneyDialog(d.rows.find((r) => r.id === el.dataset.m), reload);
  }));
}

function moneyDialog(mx, onDone) {
  const m = modal(`<h2>${mx.kind === "income" ? t("add_income") : t("add_expense")}</h2><div class="form">
    <div class="field"><label>${t("m_note")} <button type="button" class="mic-btn" data-mic>🎙 ${t("dictate")}</button></label><input id="mNote" value="${esc(mx.note || "")}" placeholder="${t("m_note_ph")}"></div>
    <div class="row2"><div class="field"><label>${t("m_amount")}</label><input id="mAmount" inputmode="decimal" value="${mx.amount || ""}"></div>
      <div class="field"><label>${t("m_day")}</label><input type="date" id="mDay" value="${esc(mx.day || isoDay(new Date()))}"></div></div>
    <div class="field"><label>${t("m_cat")}</label><select id="mCat">${CATS[mx.kind].map((c) => `<option value="${c}" ${c === mx.category ? "selected" : ""}>${t("cat_" + c)}</option>`).join("")}</select></div></div>
    <div class="btns">${mx.id ? `<button class="btn danger" data-del>🗑</button><span style="flex:1"></span>` : ""}<button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`);
  $("#mNote", m).focus();
  const collect = () => ({ ...mx, note: $("#mNote", m).value.trim(), amount: $("#mAmount", m).value, day: $("#mDay", m).value, category: $("#mCat", m).value });
  const fillAmount = async () => { if (!$("#mAmount", m).value) { const r = await api("/api/parse-amount", { json: { text: $("#mNote", m).value } }); if (r.amount) $("#mAmount", m).value = r.amount; } };
  $("#mNote", m).onblur = fillAmount;
  $("[data-mic]", m).onclick = () => {
    const saved = collect();
    startDictation({ onText: async (txt) => { const r = await api("/api/parse-amount", { json: { text: txt } }); moneyDialog({ ...saved, note: txt, amount: saved.amount || r.amount || "" }, onDone); }, onCancel: () => moneyDialog(saved, onDone) });
  };
  $("[data-ok]", m).onclick = async () => {
    await fillAmount();
    const data = collect();
    if (!(parseFloat(String(data.amount).replace(",", ".")) > 0)) return $("#mAmount", m).focus();
    await api("/api/money", { json: data });
    closeModal(); toast(t("saved")); onDone && onDone();
  };
  if ($("[data-del]", m)) $("[data-del]", m).onclick = async () => { await api(`/api/money/${mx.id}`, { method: "DELETE" }); closeModal(); onDone && onDone(); };
  $("[data-x]", m).onclick = closeModal;
}

// ───── тайная комната ─────
async function viewSecret(openId) {
  const st = await api("/api/secret");
  if (S.route.name !== "secret") return;
  const v = $("#view");
  const head = (extra = "") => `<div class="view-head"><span class="big-ico">🗝</span><h1>${t("secret")}</h1><span class="spacer"></span>${extra}</div>`;
  if (st.state === "new") {
    v.innerHTML = `${head()}<div class="tile secret-box"><p>${t("secret_intro")}</p>${pwFormHtml()}
      <div class="actions"><button class="btn primary" id="sWith" disabled>🔒 ${t("with_pw")}</button><button class="btn" id="sWithout">${t("without_pw")}</button></div></div>`;
    const ok = bindPwForm(v, $("#sWith"));
    $("#sWith").onclick = async () => {
      if (!ok()) return toast(t("pw_weak"));
      await api("/api/secret/setup", { json: { password: $("#p1").value, hint: $("#pHint").value } });
      viewSecret();
    };
    $("#sWithout").onclick = async () => { await api("/api/secret/setup", { json: {} }); viewSecret(); };
    return;
  }
  if (st.state === "locked") {
    v.innerHTML = `${head()}<div class="tile secret-box locked"><div class="lock-ico">🔒</div><h2>${t("locked")}</h2>
      <div class="form" style="max-width:360px;margin:0 auto"><div class="field"><input type="password" id="pU" placeholder="${t("pw")}" autocomplete="current-password"></div>
      <button class="btn primary" id="bU">${t("unlock")}</button>
      ${st.hint ? `<p class="muted">💡 ${t("hint_show", esc(st.hint))}</p>` : ""}</div></div>`;
    const go1 = async () => {
      const r = await api("/api/secret/unlock", { json: { password: $("#pU").value } });
      if (r.ok) viewSecret(openId); else { toast(t("wrong_pw")); $("#pU").select(); }
    };
    $("#bU").onclick = go1;
    $("#pU").onkeydown = (e) => { if (e.key === "Enter") go1(); };
    $("#pU").focus();
    return;
  }
  let notes;
  try { notes = await api("/api/secret/notes"); } catch (e) { return viewSecret(openId); }
  v.innerHTML = `${head(`${st.mode === "password" ? `<button class="btn" id="bPw">🔑 ${t("change_pw")}</button><button class="btn" id="bL">🔒 ${t("lock_btn")}</button>` : `<button class="btn" id="bPw">🔑 ${t("with_pw")}</button>`}
      <button class="btn" id="bN">＋ ${t("new_note")}</button><button class="btn primary" id="bD">🎙 ${t("dictate")}</button>`)}
    ${st.mode === "password" ? `<p class="muted">${t("autolock")}</p>` : ""}
    ${notes.length ? `<div class="cards">${notes.map((n) => `<div class="card secret-note" data-n="${n.id}">${n.photos && n.photos[0] ? `<img class="thumb" src="${n.photos[0].url}" alt="">` : ""}<h3>${esc(n.title || t("untitled"))}</h3>
        <div class="snip">${esc(RICH.strip(n.body || "").slice(0, 300))}</div><div class="foot"><span class="where">${fmtDate(n.updated_at)}</span></div></div>`).join("")}</div>`
      : `<div class="empty"><div class="glyph">🗝</div><p>${t("no_notes")}</p></div>`}`;
  if ($("#bL")) $("#bL").onclick = async () => { await api("/api/secret/lock", { method: "POST" }); viewSecret(); };
  $("#bN").onclick = () => noteDialog({}, () => viewSecret());
  $("#bD").onclick = () => secretDictate();
  $("#bPw").onclick = () => passwordDialog(st.mode);
  v.querySelectorAll("[data-n]").forEach((c) => (c.onclick = () => noteDialog(notes.find((n) => n.id === c.dataset.n), () => viewSecret())));
  if (openId) { const n = notes.find((x) => x.id === openId); if (n) noteDialog(n, () => viewSecret()); }
}

const PW_RULES = [["len", (p) => p.length >= 8], ["upper", (p) => /\p{Lu}/u.test(p)], ["lower", (p) => /\p{Ll}/u.test(p)],
  ["digit", (p) => /\d/.test(p)], ["special", (p) => /[^\p{L}\d\s]/u.test(p)]];

function pwFormHtml() {
  return `<div class="form pw-form"><div class="row2"><div class="field"><label>${t("pw")} <a class="link-a" data-show>${t("show_pw")}</a></label><input type="password" id="p1" autocomplete="new-password"></div>
    <div class="field"><label>${t("pw2")}</label><input type="password" id="p2" autocomplete="new-password"></div></div>
    <ul class="pw-rules">${PW_RULES.map(([k]) => `<li data-r="${k}">${t("rule_" + k)}</li>`).join("")}</ul>
    <div class="field"><label>${t("pw_hint")}</label><input id="pHint" placeholder="${t("pw_hint_ph")}" maxlength="120"></div>
    <p class="note">⚠ ${t("pw_forget_warn")}</p></div>`;
}

function bindPwForm(root, btn) {
  const ok = () => {
    const a = $("#p1", root).value, b = $("#p2", root).value;
    let all = true;
    PW_RULES.forEach(([k, f]) => { const pass = f(a); all = all && pass; root.querySelector(`[data-r="${k}"]`).classList.toggle("ok", pass); });
    const same = a && a === b;
    $("#p2", root).classList.toggle("bad", !!b && !same);
    btn.disabled = !(all && same);
    return all && same;
  };
  $("#p1", root).oninput = ok;
  $("#p2", root).oninput = ok;
  root.querySelector("[data-show]").onclick = () => ["#p1", "#p2"].forEach((s) => { const el = $(s, root); el.type = el.type === "password" ? "text" : "password"; });
  return ok;
}

function passwordDialog(mode) {
  const m = modal(`<h2>🔑 ${mode === "password" ? t("change_pw") : t("with_pw")}</h2>${pwFormHtml()}
    ${mode === "password" ? `<p class="muted">${t("change_pw_hint")}</p>` : ""}
    <div class="btns">${mode === "password" ? `<button class="btn" data-off>${t("without_pw")}</button><span style="flex:1"></span>` : ""}
    <button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok disabled>✓ ${t("save")}</button></div>`, "wide");
  const ok = bindPwForm(m, $("[data-ok]", m));
  $("[data-x]", m).onclick = closeModal;
  if ($("[data-off]", m)) $("[data-off]", m).onclick = async () => { await api("/api/secret/password", { json: { password: "" } }); closeModal(); toast(t("saved")); viewSecret(); };
  $("[data-ok]", m).onclick = async () => {
    if (!ok()) return toast(t("pw_weak"));
    await api("/api/secret/password", { json: { password: $("#p1", m).value, hint: $("#pHint", m).value } });
    closeModal(); toast(t("saved")); viewSecret();
  };
}

function secretDictate() {
  startDictation({ onText: (txt) => noteDialog({ body: txt, title: txt.trim().split(/\n|[.!?]/)[0].slice(0, 60) }, () => viewSecret()) });
}

function noteDialog(n, onDone) {
  const extra = [["materials", "nMat"], ["timing", "nTim"], ["notes", "nNot"]].filter(([k]) => (n[k] || "").trim());
  const photos = n.photos || [];
  const m = modal(`<h2>🗝 ${n.id ? esc(n.title || t("untitled")) : t("new_note")}</h2><div class="form">
    <div class="field"><label>${t("note_title")}</label><input id="nT" value="${esc(n.title || "")}"></div>
    <div class="field"><label>${t("note_body")} <button type="button" class="mic-btn" data-mic>🎙 ${t("dictate")}</button></label><textarea class="big" id="nB">${esc(n.body || "")}</textarea></div>
    ${extra.map(([k, idf]) => `<div class="field"><label>${t(k)}</label><textarea id="${idf}">${esc(n[k])}</textarea></div>`).join("")}
    ${photos.length ? `<div class="field"><label>${t("photos")}</label><div class="gallery">${photos.map((p) => `<img src="${p.url}" alt="">`).join("")}</div></div>` : ""}
    </div>
    <div class="btns">${n.id ? `<button class="btn danger" data-del title="${t("del")}">🗑</button>
      <button class="btn" data-dl>${MOBILE ? "📤 " + t("share") : "⬇ " + t("download")}</button><button class="btn" data-tog>📖 ${t("to_grimoire")}</button><span style="flex:1"></span>` : ""}
      <button class="btn" data-x>${t("cancel")}</button><button class="btn primary" data-ok>✓ ${t("save")}</button></div>`, "wide");
  $("#modal").dataset.locked = "1";
  const collect = () => {
    const d = { ...n, title: $("#nT", m).value.trim(), body: $("#nB", m).value };
    extra.forEach(([k, idf]) => (d[k] = $("#" + idf, m).value));
    return d;
  };
  const store = async () => {
    const d = collect();
    if (!d.title && !d.body.trim()) return null;
    if (!d.title) d.title = d.body.trim().split(/\n|[.!?]/)[0].slice(0, 60);
    const r = await api("/api/secret/notes", { json: d });
    return { ...d, id: r.id };
  };
  m.querySelectorAll(".gallery img").forEach((img) => (img.onclick = () => lightbox(img.src)));
  RICH.attach($("#nB", m), t);
  $("[data-mic]", m).onclick = () => { const saved = collect(); startDictation({ onText: (txt) => noteDialog({ ...saved, body: (saved.body ? saved.body.trimEnd() + "\n" : "") + txt }, onDone), onCancel: () => noteDialog(saved, onDone) }); };
  $("[data-ok]", m).onclick = async () => {
    try { if (!(await store())) return; } catch (e) { closeModal(); return viewSecret(); }
    closeModal(); toast(t("saved")); onDone && onDone();
  };
  if (n.id) {
    $("[data-dl]", m).onclick = async (ev) => {
      const btn = ev.currentTarget;
      try { await store(); } catch (e) { closeModal(); return viewSecret(); }
      downloadMenu({ currentTarget: btn, stopPropagation() {} }, `/api/secret/notes/${n.id}/export`);
    };
    $("[data-tog]", m).onclick = async () => {
      let d;
      try { d = await store(); } catch (e) { closeModal(); return viewSecret(); }
      toGrimoireDialog(d || n, onDone);
    };
    $("[data-del]", m).onclick = async () => { if (confirm(t("delete_note_q"))) { await api(`/api/secret/notes/${n.id}`, { method: "DELETE" }); closeModal(); onDone && onDone(); } };
  }
  $("[data-x]", m).onclick = closeModal;
  if (!n.id) $("#nT", m).focus();
}

// сворачивание окна — комната закрывается
document.addEventListener("visibilitychange", () => {
  if (document.hidden) api("/api/secret/lock", { method: "POST" }).then(() => { if (S.route.name === "secret") { closeModal(); viewSecret(); } }).catch(() => {});
});

boot().catch((e) => { document.body.innerHTML = `<p style="padding:30px">${esc(e.message)}</p>`; });
