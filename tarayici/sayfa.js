// These functions run inside the page the user looks at. They keep their numbers in the extension's own world, the page cannot read them.

// Handlers that are set as properties (el.onclick = …) can only be seen from the page's own side: they are marked for a moment.
function handlersOut() {
  for (const el of document.querySelectorAll("body *"))
    if (el.onclick || el.onmousedown || el.onpointerdown || el.ondblclick) el.setAttribute("data-ajan-basilir", "");
}

function look(limits) {
  const most = limits.oge || 160, letters = limits.harf || 5000;
  const world = (globalThis.__ajan ??= { count: 0, el: new Map(), no: new WeakMap() });
  world.again = () => look(limits);
  world.fields ??= new WeakMap();
  world.version ??= 0;
  world.field = (el) => /^(INPUT|TEXTAREA)$/.test(el.tagName) || el.isContentEditable ? el : el.querySelector?.("input,textarea,[contenteditable]");
  world.focused = (el) => (el.getRootNode?.() || document).activeElement === el;
  world.value = (el) => el.isContentEditable ? el.innerText : el.value;
  const clean = (t) => (t || "").replace(/\s+/g, " ").trim();
  const secret = /parola|şifre|sifre|password|passcode|\bpin\b|cvv|cvc|güvenlik kod|security code|kart (no|num)|card num|iban|kimlik no|doğrulama kod|one.?time|\botp\b/i;
  const marked = new Set(document.querySelectorAll("[data-ajan-basilir]"));
  for (const el of marked) el.removeAttribute("data-ajan-basilir");
  const items = [], texts = [];
  const W = innerWidth, H = innerHeight;
  const role = (el) => {
    const r = el.getAttribute("role"), t = el.tagName;
    if (r) return r;
    if (t === "A" && el.href) return "bağlantı";
    if (t === "BUTTON" || (t === "INPUT" && /^(button|submit|reset|image)$/.test(el.type))) return "düğme";
    if (t === "INPUT" && /^(checkbox|radio)$/.test(el.type)) return el.type === "radio" ? "seçenek" : "kutucuk";
    if (t === "SELECT") return "liste";
    if (t === "INPUT" || t === "TEXTAREA" || el.isContentEditable) return "alan";
    if (t === "SUMMARY") return "aç/kapa";
    return "";
  };
  // What a person reads as the name of a field: its label, or the words just before it.
  const before = (el) => {
    for (let n = el, up = 0; n && up < 3; n = n.parentElement, up++)
      for (let p = n.previousSibling; p; p = p.previousSibling) {
        const t = clean(p.textContent);
        if (t && t.length < 60) return t;
        if (t) return "";
      }
    return "";
  };
  // Buttons that carry only a sign, on pages that did not name them.
  const signs = { "❚❚": "duraklat", "⏸": "duraklat", "▶": "oynat", "►": "oynat", "⏵": "oynat", "⏯": "oynat ya da duraklat", "⏭": "sonraki", "⏮": "önceki", "🔊": "ses", "🔉": "ses", "🔇": "ses kapalı", "☰": "menü", "🔍": "ara", "⌕": "ara", "⛶": "tam ekran" };
  const name = (el, kind) => { const n = named(el, kind), sign = signs[n.replace(/\uFE0F/g, "")]; if (sign) return `${sign} ${n}`; const tip = n.length < 3 && clean(el.title || el.getAttribute("data-tooltip")); return tip && tip !== n ? `${n} (${tip})`.slice(0, 60) : n; };
  const named = (el, kind) => {
    const by = el.getAttribute("aria-labelledby");
    const own = clean(el.getAttribute("aria-label")) || (by && clean(by.split(/\s+/).map((i) => document.getElementById(i)?.textContent || "").join(" "))) || "";
    if (own) return own;
    if (/alan|liste|kutucuk|seçenek/.test(kind)) return clean(el.labels?.[0]?.textContent) || clean(el.placeholder) || clean(el.title) || (/kutucuk|seçenek/.test(kind) ? clean(el.nextSibling?.textContent) : "") || before(el) || clean(el.name);
    return clean(el.innerText).slice(0, 90) || clean(el.value) || clean(el.title) || clean(el.alt) || clean(el.querySelector("img[alt],[title],[aria-label]")?.getAttribute("alt") || el.querySelector("[title]")?.title || el.querySelector("[aria-label]")?.getAttribute("aria-label"));
  };
  const protectedInput = (el) => el.type === "password" || /(?:^|\s)(?:cc-\S+|one-time-code|\S+-password)(?:\s|$)/i.test(el.getAttribute("autocomplete") || el.autocomplete);
  // Check even the descendants of a dialog or other control whose contents walk() skips.
  const privacy = (el) => {
    if ((el.tagName === "INPUT" || el.autocomplete) && protectedInput(el) && (world.focused(el) || el.value)) {
      const b = el.getBoundingClientRect(), css = getComputedStyle(el);
      if (b.width > 2 && b.height > 2 && b.right > 0 && (b.left < W || wide(el)) && css.visibility !== "hidden" && +css.opacity !== 0) return true;
    }
    if (el.shadowRoot && privacy(el.shadowRoot)) return true;
    for (const child of el.children || []) if (privacy(child)) return true;
    return false;
  };
  // A role such as textbox must not turn a field's value into its name.
  const sensitive = (el) => protectedInput(el) || ((/^(INPUT|TEXTAREA)$/.test(el.tagName) || el.isContentEditable || el.getAttribute("role") === "textbox") &&
    (secret.test([el.name || el.getAttribute("name"), el.id, el.autocomplete, el.placeholder, el.getAttribute("aria-label")].join(" ")) || secret.test(named(el, "alan"))));
  const number = (el) => {
    let n = world.no.get(el);
    if (!n) { n = ++world.count; world.no.set(el, n); }
    world.el.set(n, new WeakRef(el));
    return n;
  };
  // One of several alike that is drawn with another frame than all the rest: the chosen colour, the chosen tab.
  const framed = (el) => {
    const like = [...(el.parentElement?.children || [])].filter((c) => c.tagName === el.tagName);
    if (like.length < 3) return false;
    const frame = (c) => { const v = getComputedStyle(c); return [v.outlineStyle === "none" ? "" : v.outlineWidth + v.outlineColor, v.boxShadow, v.borderTopWidth, v.borderTopColor, v.borderBottomWidth, v.borderBottomColor].join("|"); };
    const own = frame(el), rest = new Set(like.filter((c) => c !== el).map(frame));
    return rest.size === 1 && !rest.has(own);
  };
  world.called = (el) => sensitive(el) ? "" : name(el, role(el)).slice(0, 90);
  const boxes = new Map();
  const floor = (el) => {
    let low = H;
    for (let p = el.parentElement, up = 0; p && up < 12; p = p.parentElement, up++) {
      if (!boxes.has(p)) boxes.set(p, /auto|scroll/.test(getComputedStyle(p).overflowY) && p.scrollHeight > p.clientHeight + 20 ? p.getBoundingClientRect().bottom : H);
      low = Math.min(low, boxes.get(p));
    }
    return low;
  };
  // Beyond the right edge: only where one can scroll there; menus that wait outside the page are not on it.
  const wide = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement)
      if (p.scrollWidth > p.clientWidth + 20 && (p === document.documentElement || p === document.body || /auto|scroll/.test(getComputedStyle(p).overflowX))) return getComputedStyle(p).overflowX !== "hidden";
    return false;
  };
  const walk = (el, inside) => {
    if (items.length + texts.length > 900) return;
    const css = getComputedStyle(el);
    if (css.display === "none" || css.visibility === "hidden" || +css.opacity === 0 || el.getAttribute("aria-hidden") === "true") return;
    const box = el.getBoundingClientRect();
    // What lies below or above the visible part counts too, after the rest: it is a scroll away.
    const seen = box.width > 2 && box.height > 2 && box.right > 0 && (box.left < W || wide(el)), off = seen && (box.top >= floor(el) || box.bottom <= 0 || box.left >= W);
    const kind = role(el);
    let press = "";
    if (/^T[DH]$/.test(el.tagName) && !kind && (marked.has(el) || css.cursor === "pointer") && el.tagName === "TH") press = el.cellIndex === 0 ? "satır başı" : "sütun başı";
    else if (kind) press = kind;
    else if (marked.has(el) || el.hasAttribute("onclick")) press = "basılır";
    else if (css.cursor === "pointer" && !inside && (!el.parentElement || getComputedStyle(el.parentElement).cursor !== "pointer")) press = "basılır";
    else if (el.draggable && el.tagName !== "IMG" && el.tagName !== "A") press = "taşınır";
    if (press && seen) {
      const x = Math.min(W - 1, Math.max(0, box.left + box.width / 2)), y = Math.min(H - 1, Math.max(0, box.top + box.height / 2));
      const top = document.elementFromPoint(x, y);
      const covered = !off && top && !el.contains(top) && !top.contains(el) && !(el.labels && [...el.labels].some((l) => l.contains(top)));
      if (!covered) {
        const field = world.field(el);
        const hush = sensitive(el) || (field && field !== el && sensitive(field));
        const it = { no: number(el), tur: press, ad: hush ? "" : name(el, kind).slice(0, 90), kutu: [box.left, box.top, box.width, box.height].map(Math.round) };
        if (field && !hush) {
          // Keep the full value here, including spaces and everything beyond the preview.
          const value = world.value(field), focus = world.focused(field), old = world.fields.get(field);
          if (!old || old.value !== value) world.fields.set(field, { value, focus, version: ++world.version });
          else old.focus = focus;
          it.surum = world.fields.get(field).version;
          if (kind === "alan") it.deger = clean(value).slice(0, 300);
        }
        if (kind === "liste" && !hush) { it.deger = clean(el.selectedOptions?.[0]?.text); it.secenekler = [...el.options].slice(0, 25).map((o) => clean(o.text)); }
        const s = [];
        if (el.checked || el.getAttribute("aria-checked") === "true") s.push("işaretli");
        if (el.getAttribute("aria-selected") === "true" || el.getAttribute("aria-current") || el.getAttribute("aria-pressed") === "true" || /\b(on|active|selected|current)\b/.test(el.className?.baseVal ?? el.className)) s.push("seçili");
        else if (/düğme|basılır|taşınır/.test(press) && el !== document.activeElement && framed(el)) s.push("seçili görünüyor");
        if (/^T[DH]$/.test(el.tagName) && +css.fontWeight >= 600) s.push("kalın yazılı");
        if (el.getAttribute("aria-expanded")) s.push(el.getAttribute("aria-expanded") === "true" ? "açık" : "kapalı");
        if (el.disabled || el.getAttribute("aria-disabled") === "true") s.push("pasif");
        if (el === document.activeElement || field && world.focused(field)) s.push("imleç burada");
        if (hush) s.push("gizli alan, dokunma");
        if (el.draggable && el.tagName !== "IMG" && el.tagName !== "A") s.push("taşınabilir");
        if (s.length) it.hal = s.join(", ");
        it.y = box.top; it.x = box.left; it.off = off; it.el = el;
        items.push(it);
        if (kind && kind !== "bağlantı" && kind !== "row" && kind !== "option") return;       // its words are its name
      }
    }
    // Words that belong to nothing pressable: they can be named by number as well, a page may listen anywhere.
    if (seen && !(press && !kind)) {
      const own = clean([...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" "));
      if (own.length > 0 && !/^(SCRIPT|STYLE|NOSCRIPT|OPTION)$/.test(el.tagName)) {
        const big = /^H[1-6]$/.test(el.tagName);
        if (!inside) texts.push({ no: own.length < 60 ? number(el) : 0, soz: name(el, "").slice(0, 90), kutu: [box.left, box.top, box.width, box.height].map(Math.round), ad: (big ? "# " : "") + clean(el.innerText || own).slice(0, 400), y: box.top, x: box.left, off, kalin: +css.fontWeight >= 600 && !big && !!el.closest("[contenteditable],td,th") });
        if (own.length > 30) return;
      }
    }
    for (const c of el.shadowRoot ? [...el.shadowRoot.children, ...el.children] : el.children) walk(c, inside || !!press);
  };
  const hidden = !!document.body && privacy(document.body);
  if (document.body && !hidden) walk(document.body, false);
  // What stands side by side comes in one line, so that a table or a toolbar can be read as one.
  const lines = [];
  let used = 0, rowY = -1e9, dropped = false;
  // "Add to cart" nine times: what each belongs to stands in the smallest box around it that holds none of the others.
  const groups = {};
  for (const i of items) if (i.ad) (groups[i.tur + i.ad] ??= []).push(i);
  for (const g of Object.values(groups)) if (g.length > 1 && g.length < 60)
    for (const i of g) {
      let box = i.el;
      while (box.parentElement && box.parentElement !== document.body && !g.some((o) => o !== i && box.parentElement.contains(o.el))) box = box.parentElement;
      const words = box === i.el ? "" : clean(box.innerText).replace(i.ad, "").trim();
      if (words) i.yer = words.slice(0, 50);
    }
  // The same long words over and over say nothing new.
  // Nor do words that only repeat the name of the control beside them.
  const beside = (t) => items.some((i) => Math.abs(i.y - t.y) < 60 && Math.abs(i.x - t.x) < 500 && (i.ad === t.ad || i.yer?.startsWith(t.ad)) && !(i.tur === "alan" && i.ad !== t.ad));
  const heard = new Set(), fresh = texts.filter((t) => (t.ad.length < 60 || (!heard.has(t.ad) && heard.add(t.ad))) && !beside(t));
  const all = [...items.slice(0, most).map((i) => [i, 1]), ...fresh.map((t) => [t, 0])].sort((a, b) => !!a[0].off - !!b[0].off || a[0].y - b[0].y || a[0].x - b[0].x);
  const rows = [];
  for (const one of all) {
    if (rows.length && !!one[0].off === !!rows[rows.length - 1][0][0].off && one[0].y - rowY < 9) rows[rows.length - 1].push(one);
    else { rows.push([one]); rowY = one[0].y; }
  }
  let below = false;
  for (const row of rows) {
    if (row[0][0].off && !below) { below = true; lines.push("— GÖRÜNEN KISMIN DIŞINDA (kaydırınca görünür):"); }
    const line = row.sort((a, b) => a[0].x - b[0].x).map(([v, press]) => press
      ? `[${v.no}] ${v.tur}: ${v.ad || "(adsız)"}${v.yer ? ` — ${v.yer}` : ""}${v.deger !== undefined ? ` = «${v.deger}»` : ""}${v.secenekler ? ` {${v.secenekler.join(" | ")}}` : ""}${v.hal ? ` (${v.hal})` : ""}`
      : `${v.no ? `[${v.no}] ` : ""}${v.ad}${v.kalin ? " (kalın)" : ""}`).join("  ·  ");
    if (used + line.length > letters) { dropped = true; break; }
    lines.push(line);
    used += line.length + 1;
  }
  if (dropped) lines.push("… (sayfanın kalanı sığmadı; kaydir ile devam et)");
  const alike = {};
  world.was = new Map();
  for (const [v, press] of [...items.map((i) => [i, i.tur]), ...texts.filter((t) => t.no).map((t) => [t, "metin"])]) {
    const key = press + "|" + (press === "metin" ? v.soz : v.ad + "|" + (v.yer || ""));
    world.was.set(v.no, key);
    alike[key] = (alike[key] || 0) + 1;
  }
  world.alike = alike;
  const hideSelection = hidden || (document.activeElement && sensitive(document.activeElement));
  const pageHeight = document.documentElement.scrollHeight;
  return { baslik: document.title.slice(0, 120), adres: (hidden ? location.href.split(/[?#]/)[0] : location.href).slice(0, 200), gizli: hidden, satirlar: hidden ? [] : lines, ogeler: hidden ? [] : [...items.map(({ no, tur, ad, yer, hal, kutu, surum }) => ({ no, tur, ad, yer, hal, kutu, surum })), ...texts.filter((t) => t.no).map(({ no, soz, kutu }) => ({ no, tur: "metin", ad: soz, kutu }))],
           kaydirma: pageHeight > H + 40 ? `${Math.round((scrollY / (pageHeight - H)) * 100)}% (sayfa aşağı devam ediyor)`.replace("100% (sayfa aşağı devam ediyor)", "en altta") : "", resim: [...document.querySelectorAll("canvas,iframe,embed,object")].some((c) => { const b = c.getBoundingClientRect(); return b.width * b.height > W * H * 0.15; }), secili: hideSelection ? "" : clean(getSelection()?.toString()).slice(0, 500) };
}

async function act(step) {
  let watch;
  try { return await steps(); } catch (e) { return { hata: String(e.message || e).slice(0, 200) }; }     // Chrome keeps a failure in here to itself
  finally { watch?.disconnect(); }
  async function steps() {
  const world = globalThis.__ajan;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  // Done when the page has been still for a moment.
  const settle = async () => {
    let last = performance.now();
    const eye = new MutationObserver(() => (last = performance.now()));
    eye.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    const end = performance.now() + 900;
    await wait(50);
    while (performance.now() < end && performance.now() - last < 90) await wait(25);
    eye.disconnect();
  };
  const find = (n) => {
    const el = world?.el.get(n)?.deref();
    if (el?.isConnected) return el;
    // A redraw can reorder identical buttons.
    const key = world?.was.get(n);
    if (key && world.alike[key] === 1) {
      const old = [world.was, world.alike];
      world.again();
      const found = world.alike[key] === 1 && [...world.was].find(([, k]) => k === key);
      [world.was, world.alike] = old;                    // the plan goes on in the old numbers
      const el = found && world.el.get(found[0])?.deref();
      if (el) { world.el.set(n, new WeakRef(el)); return el; }
    }
    throw Error(`${n} numaralı parça artık sayfada yok, yeniden bak.`);
  };
  const place = (el) => {
    let b = el.getBoundingClientRect();
    if (b.top < 0 || b.bottom > innerHeight || b.right > innerWidth || b.left < 0) { el.scrollIntoView({ block: "center", inline: "nearest" }); b = el.getBoundingClientRect(); }
    return { clientX: b.left + b.width / 2, clientY: b.top + b.height / 2, bubbles: true, cancelable: true, composed: true, view: window };
  };
  const fire = (el, type, at, more) => el.dispatchEvent(new (type.startsWith("pointer") ? PointerEvent : MouseEvent)(type, { ...at, button: 0, buttons: /down|move/.test(type) ? 1 : 0, pointerId: 1, isPrimary: true, ...more }));
  const click = (el, times = 1) => {
    const same = () => el.isConnected && world.called(el) === (step.ad ?? "");
    const check = () => { if (!same()) throw Error("Düğme değiştiği için durdum."); };
    check();
    const at = place(el);
    for (const t of ["pointerover", "mouseover", "pointermove", "mousemove"]) fire(el, t, at, { buttons: 0 });
    for (let i = 1; i <= times; i++) {
      check();
      for (const t of ["pointerdown", "mousedown"]) fire(el, t, at, { detail: i });
      if (el.focus && /^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test(el.tagName) | el.isContentEditable) el.focus({ preventScroll: true });
      for (const t of ["pointerup", "mouseup"]) fire(el, t, at, { detail: i });
      if (!same()) return;                               // it acted on the press itself (menus, switches); a click now would hit something else
      el.click ? el.click() : fire(el, "click", at);
    }
    if (times === 2 && same()) {
      fire(el, "dblclick", at, { detail: 2 });
    }
  };
  const write = (el, text) => {
    if (el.isContentEditable) {
      getSelection().selectAllChildren(el);
      document.execCommand("insertText", false, text);
    } else {
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, text);
      el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }
  };
  if (/^(bas|cift)$/.test(step.is) && (!Number.isInteger(step.no) || step.no <= 0 || !world?.was.has(step.no)))
    throw Error("Düğmenin numarasını doğrulayamadığım için durdum.");
  const el = step.no ? find(step.no) : document.activeElement || document.body;
  if (/^(bas|cift|yaz|sec)$/.test(step.is) && (el.disabled || el.getAttribute?.("aria-disabled") === "true")) throw Error("Şu an pasif, basılamaz: önce gereken şey seçilmeli ya da doldurulmalı (önceki adım seçimi bırakmış olabilir).");
  // Did anything come of it? The page's words and marks, its fields, the focus, the scroll position.
  let moved = false;
  watch = new MutationObserver(() => (moved = true));
  watch.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  const state = () => [location.href, scrollY, getSelection()?.toString(), ...[...document.querySelectorAll("input,select,textarea")].slice(0, 300).map((f) => f.checked + "|" + f.value)].join("\n") + (document.activeElement?.tagName || "");
  const before = state();
  if (step.is === "bas" || step.is === "cift") click(el, step.is === "cift" ? 2 : 1);
  else if (step.is === "yaz") {
    const target = world.field(el);
    if (!target || (!/^(INPUT|TEXTAREA)$/.test(target.tagName) && !target.isContentEditable)) throw Error(`${step.no} bir yazı alanı değil.`);
    if (target.type === "password") throw Error("Parola alanına yazılmaz.");
    const old = world.fields.get(target);
    const unchanged = () => target.isConnected && old && old.version === step.surum && old.value === world.value(target);
    const ready = unchanged() && old.focus === world.focused(target);
    if (ready) target.focus({ preventScroll: true });
    if (!ready || !unchanged() || !world.focused(target)) {
      return { hata: "Alan değiştiği için yazmadım.", degisti: true };
    }
    write(target, step.metin ?? "");
  } else if (step.is === "sec") {
    const want = (step.metin || "").toLowerCase().trim(), o = [...(el.options || [])].find((o) => o.text.toLowerCase().trim() === want) || [...(el.options || [])].find((o) => o.text.toLowerCase().includes(want));
    if (!o) throw Error("Böyle bir seçenek yok.");
    el.value = o.value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  } else if (step.is === "tus") {
    const key = { enter: "Enter", esc: "Escape", escape: "Escape", tab: "Tab", space: " ", down: "ArrowDown", up: "ArrowUp", left: "ArrowLeft", right: "ArrowRight" }[(step.metin || "").toLowerCase()] || step.metin;
    const go = el.dispatchEvent(new KeyboardEvent("keydown", { key, code: key, bubbles: true, cancelable: true }));
    if (go && key === "Enter" && el.form) el.form.requestSubmit?.();
    el.dispatchEvent(new KeyboardEvent("keyup", { key, code: key, bubbles: true }));
  } else if (step.is === "surukle") {
    const to = find(step.hedef), a = place(el), b = place(to);
    if (el.draggable) {
      const data = new DataTransfer(), drag = (t, type, at) => t.dispatchEvent(new DragEvent(type, { ...at, dataTransfer: data }));
      drag(el, "dragstart", a); drag(to, "dragenter", b); drag(to, "dragover", b); await wait(30); drag(to, "drop", b); drag(el, "dragend", b);
    } else {
      for (const t of ["pointerdown", "mousedown"]) fire(el, t, a);
      for (let i = 1; i <= 6; i++) {
        const at = { ...a, clientX: a.clientX + ((b.clientX - a.clientX) * i) / 6, clientY: a.clientY + ((b.clientY - a.clientY) * i) / 6 }, under = document.elementFromPoint(at.clientX, at.clientY) || document;
        for (const t of ["pointermove", "mousemove"]) fire(under, t, at);
        await wait(16);
      }
      const under = document.elementFromPoint(b.clientX, b.clientY) || to;
      for (const t of ["pointerup", "mouseup"]) fire(under, t, b);
    }
  } else if (step.is === "kaydir") {
    let box = el;
    while (box && !(box.scrollHeight > box.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
    (box || document.scrollingElement).scrollBy({ top: (step.metin === "yukari" ? -1 : 1) * innerHeight * 0.8 });
  } else throw Error("Bilinmeyen adım.");
  await settle();
  return { tamam: true, etkisiz: /^(bas|cift|surukle)$/.test(step.is) && !moved && state() === before && !document.querySelector("canvas,iframe,video,embed") };
  }
}
