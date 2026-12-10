// Оформление текста записей: жирный, курсив, выделение, блок «заговор», подзаголовки, списки, разделители.
// В базе текст хранится простой разметкой — его видно и без программы, он ищется и выгружается:
//   **жирный**   *курсив*   ==выделено==
//   ## Подзаголовок      > строка заговора      - пункт списка      ---  (разделитель)
const RICH = (() => {
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

  function inline(s) {
    let h = esc(s);
    h = h.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    h = h.replace(/==(.+?)==/g, "<mark>$1</mark>");
    h = h.replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, "$1<i>$2</i>");
    return h;
  }

  const DIV = `<div class="r-div" contenteditable="false">✦ ✦ ✦</div>`;
  const LINE_POP = false;   // панелька на пустой строке — выключена: верхняя панель и так всегда на виду

  // разметка → HTML (для просмотра и для редактора)
  function toHtml(text, forEditor) {
    const lines = String(text || "").replace(/\r/g, "").split("\n");
    const out = [];
    for (let i = 0; i < lines.length; i++) {
      const ln = lines[i];
      if (/^\s*(---+|\*\*\*+|✦ ✦ ✦)\s*$/.test(ln)) { out.push(DIV); continue; }
      if (/^## /.test(ln)) { out.push(`<h4 class="r-h">${inline(ln.slice(3)) || "<br>"}</h4>`); continue; }
      if (/^> ?/.test(ln)) {
        const block = [];
        while (i < lines.length && /^> ?/.test(lines[i])) { block.push(lines[i].replace(/^> ?/, "")); i++; }
        i--;
        out.push(`<div class="r-spell">${block.map((b) => `<div>${inline(b) || "<br>"}</div>`).join("")}</div>`);
        continue;
      }
      if (/^[-•] /.test(ln)) {
        const items = [];
        while (i < lines.length && /^[-•] /.test(lines[i])) { items.push(lines[i].slice(2)); i++; }
        i--;
        out.push(`<ul class="r-ul">${items.map((x) => `<li>${inline(x) || "<br>"}</li>`).join("")}</ul>`);
        continue;
      }
      out.push(ln.trim() || forEditor ? `<div>${inline(ln) || "<br>"}</div>` : `<div class="r-gap"></div>`);
    }
    if (forEditor && !out.length) out.push("<div><br></div>");
    return out.join("");
  }

  // текст без разметки — для коротких превью
  function strip(text) {
    return String(text || "")
      .replace(/^\s*(---+|\*\*\*+)\s*$/gm, "· · ·")
      .replace(/^(## |> ?|[-•] )/gm, "")
      .replace(/\*\*(.+?)\*\*/g, "$1").replace(/==(.+?)==/g, "$1").replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, "$1$2");
  }

  // HTML редактора → разметка
  function fromEditor(root) {
    const lines = [];
    const inl = (node) => {
      let s = "";
      node.childNodes.forEach((n) => {
        if (n.nodeType === 3) { s += n.nodeValue.replace(/ /g, " ").replace(/\n/g, " "); return; }
        if (n.nodeType !== 1) return;
        const tag = n.tagName;
        if (tag === "BR") { s += "\n"; return; }
        let inner = inl(n);
        const st = n.style || {};
        const bold = tag === "B" || tag === "STRONG" || /^(bold|[6-9]00)$/.test(st.fontWeight || "");
        const ital = tag === "I" || tag === "EM" || st.fontStyle === "italic";
        const mark = tag === "MARK" || (st.backgroundColor && st.backgroundColor !== "transparent");
        const wrap = (t, a) => t.split("\n").map((p) => (p.trim() ? a + p + a : p)).join("\n");
        if (mark) inner = wrap(inner, "==");
        if (ital) inner = wrap(inner, "*");
        if (bold) inner = wrap(inner, "**");
        if (["DIV", "P", "LI", "H1", "H2", "H3", "H4", "UL", "OL"].includes(tag)) inner = "\n" + inner + "\n";
        s += inner;
      });
      return s;
    };
    const pushText = (txt, prefix) => {
      txt.replace(/\n{2,}/g, "\n").replace(/^\n|\n$/g, "").split("\n").forEach((l) => lines.push(prefix + l.replace(/\s+$/, "")));
    };
    const block = (n, prefix) => {
      if (n.nodeType === 3) { if (n.nodeValue.trim() || prefix) pushText(n.nodeValue, prefix); else if (n.nodeValue) pushText(n.nodeValue, prefix); return; }
      if (n.nodeType !== 1) return;
      const cls = n.classList;
      if (cls.contains("r-div") || n.tagName === "HR") { lines.push("---"); return; }
      if (cls.contains("r-spell")) { [...n.childNodes].forEach((c) => block(c, "> ")); if (!n.childNodes.length) lines.push("> "); return; }
      if (n.tagName === "H4" || cls.contains("r-h") || /^H[1-3]$/.test(n.tagName)) { pushText(inl(n) || "", "## "); return; }
      if (n.tagName === "UL" || n.tagName === "OL") { [...n.children].forEach((li) => pushText(inl(li) || "", prefix + "- ")); return; }
      if (n.tagName === "BR") { lines.push(prefix); return; }
      if (n.tagName === "DIV" || n.tagName === "P") {
        // внутри может быть вложенный блок (заговор/список) — разбираем по детям
        if ([...n.children].some((c) => /^(DIV|P|UL|OL|H4)$/.test(c.tagName))) { [...n.childNodes].forEach((c) => block(c, prefix)); return; }
        const t = inl(n);
        if (!t.replace(/\n/g, "").length) { lines.push(prefix); return; }
        pushText(t, prefix);
        return;
      }
      pushText(inl({ childNodes: [n] }), prefix);
    };
    [...root.childNodes].forEach((n) => block(n, ""));
    while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
    return lines.join("\n");
  }

  // ── сам редактор ──
  function topBlock(root, node) {
    while (node && node.parentNode !== root) node = node.parentNode;
    return node && node.parentNode === root ? node : null;
  }
  function selBlocks(root) {
    const sel = getSelection();
    if (!sel.rangeCount || !root.contains(sel.anchorNode)) return [];
    const a = topBlock(root, sel.getRangeAt(0).startContainer), b = topBlock(root, sel.getRangeAt(0).endContainer);
    if (!a) return [];
    const out = [];
    for (let n = a; n; n = n.nextSibling) { out.push(n); if (n === b) break; }
    return out;
  }
  function placeCaret(node, end) {
    const r = document.createRange();
    r.selectNodeContents(node);
    r.collapse(!end);
    const s = getSelection(); s.removeAllRanges(); s.addRange(r);
  }

  function attach(ta, T) {
    const wrap = document.createElement("div");
    wrap.className = "rich-wrap";
    const btns = [
      ["bold", "<b>Ж</b>", T("rt_bold")], ["italic", "<i>К</i>", T("rt_italic")], ["mark", "🖍", T("rt_mark")],
      ["|"], ["spell", "❦ " + T("rt_spell"), T("rt_spell_tip")], ["head", "H", T("rt_head")], ["list", "•≡", T("rt_list")],
      ["div", "✦", T("rt_div")], ["|"], ["clear", "⌫", T("rt_clear")],
    ];
    wrap.innerHTML = `<div class="rich-bar">${btns.map(([k, label, tip]) => k === "|" ? `<span class="rb-sep"></span>`
      : `<button type="button" class="rb ${k === "spell" ? "rb-spell" : ""}" data-rb="${k}" title="${esc(tip)}">${label}</button>`).join("")}</div>
      <div class="rich-ed ${ta.className}" contenteditable="true" spellcheck="true" data-ph="${esc(ta.placeholder || "")}"></div>`;
    ta.after(wrap);
    ta.hidden = true;
    const ed = wrap.querySelector(".rich-ed");
    let own = false;
    const load = () => { ed.innerHTML = toHtml(ta.value, true); ed.classList.toggle("empty", !ta.value.trim()); };
    const save = () => {
      own = true;
      ta.value = fromEditor(ed);
      ed.classList.toggle("empty", !ta.value.trim());
      ta.dispatchEvent(new Event("input", { bubbles: true }));
      own = false;
    };
    load();
    // текст поменяли снаружи (диктовка, распознавание фото) — перерисовать
    ta.addEventListener("input", () => { if (!own) { load(); placeCaret(ed, true); } });
    ed.addEventListener("input", save);
    ed.addEventListener("paste", (e) => {
      e.preventDefault();
      const txt = (e.clipboardData || window.clipboardData).getData("text/plain");
      document.execCommand("insertText", false, txt);
    });
    ed.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        const sel = getSelection();
        const blk = sel.rangeCount && topBlock(ed, sel.anchorNode);
        if (blk && blk.nodeType === 1 && /^\s*(-{3,}|—+|\*{3,})\s*$/.test(blk.textContent)) {
          e.preventDefault();
          const d = document.createElement("div"); d.innerHTML = DIV;
          const dv = d.firstChild, line = document.createElement("div"); line.innerHTML = "<br>";
          blk.replaceWith(dv); dv.after(line); placeCaret(line); save();
          return;
        }
      }
      if (e.ctrlKey && !e.shiftKey && (e.key === "b" || e.key === "и")) { e.preventDefault(); cmd("bold"); }
      if (e.ctrlKey && !e.shiftKey && (e.key === "i" || e.key === "ш")) { e.preventDefault(); cmd("italic"); }
    });
    const cmd = (k) => {
      ed.focus();
      document.execCommand("styleWithCSS", false, false);
      if (k === "bold" || k === "italic") document.execCommand(k);
      else if (k === "mark") {
        const sel = getSelection();
        if (!sel.rangeCount || sel.isCollapsed) return;
        const inMark = sel.anchorNode && (sel.anchorNode.parentElement || {}).closest && sel.anchorNode.parentElement.closest("mark");
        if (inMark) { inMark.replaceWith(...inMark.childNodes); }
        else {
          const r = sel.getRangeAt(0), m = document.createElement("mark");
          try { r.surroundContents(m); } catch (err) { m.appendChild(r.extractContents()); r.insertNode(m); }
        }
      } else if (k === "list") document.execCommand("insertUnorderedList");
      else if (k === "div") {
        const blocks = selBlocks(ed);
        const after = blocks[blocks.length - 1];
        const d = document.createElement("div"); d.innerHTML = DIV;
        const line = document.createElement("div"); line.innerHTML = "<br>";
        const dv = d.firstChild;
        const emptyLine = after && after.nodeType === 1 && !after.textContent.trim() && !after.classList.contains("r-div");
        if (emptyLine) { after.replaceWith(dv); dv.after(line); }          // пустую строку заменяем разделителем
        else if (after) { after.after(dv); dv.after(line); } else { ed.append(dv, line); }
        placeCaret(line);
      } else if (k === "spell" || k === "head" || k === "clear") {
        let blocks = selBlocks(ed);
        if (!blocks.length) { const l = document.createElement("div"); l.innerHTML = "<br>"; ed.append(l); blocks = [l]; }
        const inSpell = blocks.length === 1 && blocks[0].classList && blocks[0].classList.contains("r-spell");
        const isHead = blocks.every((b) => b.tagName === "H4");
        if (k === "clear") document.execCommand("removeFormat");
        // разобрать выбранные строки обратно в простые строки
        const plain = [];
        blocks.forEach((b) => {
          if (b.nodeType === 3) { const d = document.createElement("div"); d.textContent = b.nodeValue; plain.push(d); return; }
          if (b.classList.contains("r-spell") || b.tagName === "UL") { [...b.children].forEach((c) => { const d = document.createElement("div"); d.innerHTML = c.innerHTML || "<br>"; plain.push(d); }); return; }
          if (b.classList.contains("r-div")) return;
          const d = document.createElement("div"); d.innerHTML = b.innerHTML || "<br>"; plain.push(d);
        });
        const anchor = blocks[0];
        let result;
        if (k === "spell" && !inSpell) {
          result = document.createElement("div"); result.className = "r-spell"; plain.forEach((p) => result.append(p));
          anchor.before(result);
        } else if (k === "head" && !isHead) {
          result = plain.map((p) => { const h = document.createElement("h4"); h.className = "r-h"; h.innerHTML = p.innerHTML; return h; });
          anchor.before(...result); result = result[result.length - 1];
        } else {
          anchor.before(...plain); result = plain[plain.length - 1];
          if (k === "clear") plain.forEach((p) => p.querySelectorAll("mark,b,i,strong,em").forEach((x) => x.replaceWith(...x.childNodes)));
        }
        blocks.forEach((b) => b.remove());
        if (result) placeCaret(result, true);
      }
      save();
    };
    // всплывающая панелька рядом с выделенным текстом
    const pop = document.createElement("div");
    pop.className = "rich-pop"; pop.hidden = true;
    const popBtn = ([k, label, tip, grp]) => `<button type="button" class="rb ${k === "spell" ? "rb-spell" : ""}" data-rb="${k}" data-grp="${grp}" title="${esc(tip)}">${label}</button>`;
    pop.innerHTML = [["bold", "<b>Ж</b>", T("rt_bold"), "sel"], ["italic", "<i>К</i>", T("rt_italic"), "sel"], ["mark", "🖍", T("rt_mark"), "sel"],
      ["spell", "❦ " + T("rt_spell"), T("rt_spell_tip"), "both"], ["head", "H", T("rt_head"), "both"],
      ["div", "✦ " + T("rt_div_short"), T("rt_div"), "line"], ["list", "•≡", T("rt_list"), "line"]].map(popBtn).join("");
    document.body.appendChild(pop);
    const zoom = () => parseFloat(document.body.style.zoom) || 1;
    const showPop = () => {
      const sel = getSelection();
      if (!sel.rangeCount || !ed.contains(sel.anchorNode) || !document.body.contains(ed) || document.activeElement !== ed) { pop.hidden = true; return; }
      let r, mode;
      if (!sel.isCollapsed) {
        mode = "sel";
        r = sel.getRangeAt(0).getBoundingClientRect();
      } else if (!LINE_POP) { pop.hidden = true; return;
      } else {
        // курсор на пустой строке — предлагаем вставить разделитель, подзаголовок, заговор, список
        const blk = topBlock(ed, sel.anchorNode) || sel.anchorNode;
        const el = blk && blk.nodeType === 1 ? blk : null;
        if (!el || el.textContent.trim() || el.classList.contains("r-div")) { pop.hidden = true; return; }
        mode = "line";
        r = el.getBoundingClientRect();
        r = { top: r.top, bottom: r.bottom, left: r.left, width: 0, height: r.height, line: true };
      }
      if (!r.width && !r.height) { pop.hidden = true; return; }
      pop.querySelectorAll("[data-grp]").forEach((b) => (b.hidden = !(b.dataset.grp === "both" || b.dataset.grp === mode)));
      pop.hidden = false;
      const z = zoom(), w = pop.offsetWidth * z, h = pop.offsetHeight * z;
      let top, left;
      if (r.line) {        // пустая строка: панелька прямо на ней, ничего не закрывает
        top = r.top + r.height / 2 - h / 2;
        left = Math.max(8, Math.min(innerWidth - w - 8, r.left + 18));
      } else {
        top = r.top - h - 8;
        if (top < 70) top = r.bottom + 8;
        left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2));
      }
      pop.style.left = left / z + "px"; pop.style.top = top / z + "px";
    };
    document.addEventListener("selectionchange", () => { clearTimeout(pop._t); pop._t = setTimeout(showPop, 150); });
    ed.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== ed) pop.hidden = true; }, 150));
    ed.closest("#view, .modal, body").addEventListener("scroll", () => (pop.hidden = true), true);
    // панелька живёт, пока жив редактор
    const gone = new MutationObserver(() => { if (!document.body.contains(ed)) { pop.remove(); gone.disconnect(); } });
    gone.observe(document.body, { childList: true, subtree: true });
    [...wrap.querySelectorAll("[data-rb]"), ...pop.querySelectorAll("[data-rb]")].forEach((b) => {
      b.addEventListener("mousedown", (e) => e.preventDefault());   // не терять выделение
      b.addEventListener("click", () => { cmd(b.dataset.rb); setTimeout(showPop, 50); });
    });
    return ed;
  }

  return { toHtml, strip, fromEditor, attach };
})();
