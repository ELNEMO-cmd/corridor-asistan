const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
let id = "a", status = "complete";
const tab = { id: 1, url: "https://example.org/", status };
const field = {
  tagName: "INPUT", value: "123", getAttribute: () => null,
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 40, height: 40, right: 40, bottom: 40 }),
};
const context = vm.createContext({
  importScripts() {}, setTimeout, innerWidth: 800, innerHeight: 600,
  location: { href: tab.url + "?token=123#secret" }, getSelection: () => "123",
  getComputedStyle: () => ({ opacity: 1 }),
  document: { body: field, title: "", documentElement: {}, querySelectorAll: () => [], elementFromPoint: () => null },
  chrome: {
    tabs: { query: async () => [tab], get: async () => ({ status }) },
    scripting: { executeScript: async ({func}) => [{ documentId: func.name === "handlersOut" ? "a" : id }] },
    alarms: { create() {}, onAlarm: { addListener() {} } },
    runtime: { onStartup: { addListener() {} }, onInstalled: { addListener() {} } },
  },
});
for (const name of ["sayfa", "arka"]) vm.runInContext(fs.readFileSync(__dirname + "/" + name + ".js", "utf8"), context);

(async () => {
  for (field.autocomplete of ["billing cc-number", "one-time-code", "new-password"]) {
    const page = context.look({});
    assert(page.gizli);
    assert.equal(page.secili, "");
    assert.equal(page.adres, tab.url);
  }
  field.autocomplete = "";
  field.isConnected = true;
  Object.assign(context, {
    performance, scrollY: 0, InputEvent: Event, Event,
    MutationObserver: class { observe() {} disconnect() {} },
    HTMLInputElement: class { set value(text) { field.value = text; } },
  });
  field.focus = () => { context.document.activeElement = field; };
  field.dispatchEvent = () => {};
  const [part] = context.look({}).ogeler;
  field.value = "Yazıyorum";
  const write = () => context.act({ is: "yaz", no: part.no, metin: "Merhaba", surum: part.surum });
  await write();
  assert.equal(field.value, "Yazıyorum");
  field.value = "123";
  context.document.activeElement = field;
  assert.match((await write()).hata, /alan değişti/i);
  assert.equal(context.look({}).ogeler[0].surum, part.surum);
  context.document.activeElement = null;
  context.look({});
  assert((await write()).tamam);
  assert.equal(field.value, "Merhaba");
  context.document.activeElement = null;
  const [unfocused] = context.look({}).ogeler;
  const focus = field.focus;
  field.focus = () => { focus(); field.value = "Benim taslağım"; };
  const changed = await context.act({ is: "yaz", no: unfocused.no, metin: "Edirne", surum: unfocused.surum });
  assert.equal(field.value, "Benim taslağım");
  assert(changed.degisti);
  field.focus = focus;
  const box = { ...field, tagName: "DIV", value: undefined, getAttribute: k => k === "role" ? "combobox" : null,
    querySelector: () => field, placeholder: "Ara", title: "Ara", innerText: "Ara" };
  context.document.body = box;
  const [wrapper] = context.look({}).ogeler;
  assert((await context.act({ is: "yaz", no: wrapper.no, metin: "Edirne", surum: wrapper.surum })).tamam);
  assert.equal(field.value, "Edirne");
  Object.assign(context, { window: {}, PointerEvent: Event, MouseEvent: Event });
  context.document.querySelector = () => null;
  let presses = 0;
  const button = { ...field, tagName: "BUTTON", innerText: "Gönder", value: "",
    click() { presses++; this.innerText = "Gönder"; } };
  context.document.body = context.document.activeElement = button;
  context.look({});
  for (const is of ["bas", "cift"]) {
    const result = await context.act({ is, no: 0 });
    assert.equal(presses, 0);
    assert(result.hata);
  }
  button.innerText = "İleri";
  const [next] = context.look({}).ogeler;
  const twice = await context.act({ is: "cift", no: next.no, ad: next.ad });
  assert.equal(presses, 1);
  assert(twice.hata);
  button.click = () => presses++;
  button.innerText = "İleri";
  assert((await context.act({ is: "cift", no: next.no, ad: next.ad })).tamam);
  assert.equal(presses, 3);
  // A menu item acts on the press and is gone, a switch has another name afterwards: done, and nothing else is clicked.
  for (const after of [b => { b.isConnected = false; }, b => { b.innerText = "Kapalı"; }]) {
    presses = 0;
    const item = { ...button, innerText: "Seç", isConnected: true, click: () => presses++, dispatchEvent(e) { if (e.type === "mousedown") after(this); return true; } };
    context.document.body = context.document.activeElement = item;
    const [seen] = context.look({}).ogeler;
    const done = await context.act({ is: "bas", no: seen.no, ad: seen.ad });
    assert(!done.hata, done.hata);
    assert.equal(presses, 0);
  }
  const otp = { ...field, name: "otp", value: "123456", getAttribute: k => k === "role" ? "textbox" : null };
  context.document.body = context.document.activeElement = otp;
  context.getSelection = () => "123456";
  const code = context.look({});
  assert(!JSON.stringify(code).includes("123456"), code.satirlar.join(" "));
  const password = { ...field, type: "password", value: "private" };
  const dialog = { ...box, getAttribute: k => k === "role" ? "dialog" : null, children: [password], querySelector: () => password };
  context.document.body = dialog;
  assert(context.look({}).gizli);
  context.__ajan = { el: new Map(), was: new Map([[1, "k"]]), alike: { k: 2 } };
  assert.match((await context.act({ no: 1 })).hata, /yeniden bak/);
  assert((await context.answer({ op: "yap" })).belirsiz);
  id = "b";
  assert((await context.answer({ op: "yap" })).yeni);
})();

(async () => {
  const crypto = require("node:crypto"), key = crypto.randomBytes(32);
  const sent = [];
  let socket;
  Object.assign(context, {
    crypto: crypto.webcrypto, TextEncoder, clearTimeout,
    fetch: async () => ({ json: async () => key.toString("hex") }),
    WebSocket: class {
      constructor() { socket = this; }
      send(data) { sent.push(JSON.parse(data)); }
      close() { this.closed = true; }
    },
  });
  context.chrome.runtime.getURL = x => x;
  context.chrome.runtime.getManifest = () => ({ version: "1.12" });
  context.connect();
  socket.onopen();
  const client = sent.shift().nonce, nonce = crypto.randomBytes(32).toString("hex");
  const proof = side => crypto.createHmac("sha256", key).update([side, client, nonce].join(":")).digest("hex");
  await socket.onmessage({ data: JSON.stringify({ nonce, imza: proof("kopru") }) });
  assert.equal(sent.shift().imza, proof("eklenti"));
  assert.equal(sent.shift().surum, "1.12");
})();
