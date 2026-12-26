// Talks to canli.py on this computer and to nothing else. It looks at a page only when it is asked to.
importScripts("sayfa.js");
const PORT = "ws://127.0.0.1:8797/ajan";
let link = null;

async function front() {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab || tab.incognito || !/^(https?|file):/.test(tab.url || "")) throw Error("Bu sayfaya bakılamaz.");
  return tab;
}

const run = async (tab, func, args = [], world = "ISOLATED") =>
  (await chrome.scripting.executeScript({ target: { tabId: tab.id }, func, args, world }))[0]?.result;

async function answer(order) {
  const tab = await front();
  const [before] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: handlersOut, world: "MAIN" });
  if (order.op === "bak") return { ...(await run(tab, look, [order.sinir || {}])), sekme: tab.id };
  if (order.op === "yap") {
    if (order.sekme && order.sekme !== tab.id) throw Error("Öndeki sekme değişti.");
    let out;
    try { out = await run(tab, act, [order.adim]); } catch (e) { if (!/frame|removed|context|closed/i.test(e.message)) throw e; }
    if (out?.hata) return out;
    let loading = false;
    for (let i = 0; i < 24; i++) {
      const t = await chrome.tabs.get(tab.id).catch(() => null);
      if (!t) break;
      if (t.status === "complete") {
        const [after] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => true }).catch(() => []);
        if (after?.documentId && before?.documentId ? after.documentId !== before.documentId : loading)
          return { tamam: true, yeni: true };
        break;
      }
      loading ||= tab.status === "complete" && t.status === "loading";
      await new Promise((r) => setTimeout(r, 125));
    }
    return out || { hata: "Adımın sonucu alınamadı.", belirsiz: true };
  }
  throw Error("Bilinmeyen istek.");
}

function connect() {
  if (link && link.readyState < 2) return;
  try { link = new WebSocket(PORT); } catch { return; }
  const socket = link;
  const hex = (bytes) => Array.from(new Uint8Array(bytes), x => x.toString(16).padStart(2, "0")).join("");
  const bytes = (s) => {
    if (typeof s !== "string" || !/^[0-9a-f]{64}$/.test(s)) throw Error();
    return Uint8Array.from(s.match(/../g), x => parseInt(x, 16));
  };
  const nonce = hex(crypto.getRandomValues(new Uint8Array(32)));
  let ready = false;
  const timer = setTimeout(() => socket.close(), 5000);
  socket.onopen = () => socket.send(JSON.stringify({ nonce }));
  socket.onmessage = async ({ data }) => {
    let order;
    try {
      order = JSON.parse(data);
      if (!ready) {
        bytes(order.nonce);
        const secret = await (await fetch(chrome.runtime.getURL("anahtar.json"), { cache: "no-store" })).json();
        const key = await crypto.subtle.importKey("raw", bytes(secret), { name: "HMAC", hash: "SHA-256" }, false, ["verify", "sign"]);
        const proof = side => new TextEncoder().encode([side, nonce, order.nonce].join(":"));
        if (!await crypto.subtle.verify("HMAC", key, bytes(order.imza), proof("kopru"))) return socket.close();
        const imza = hex(await crypto.subtle.sign("HMAC", key, proof("eklenti")));
        socket.send(JSON.stringify({ imza }));
        ready = true;
        clearTimeout(timer);
        return socket.send(JSON.stringify({ surum: chrome.runtime.getManifest().version }));
      }
    } catch { return socket.close(); }
    if (order.op === "nabiz") return socket.send(JSON.stringify({ nabiz: 1, no: order.no }));
    if (order.op === "yenilen") return chrome.runtime.reload();         // the files in its folder are newer than what runs
    let out;
    try { out = await answer(order); } catch (e) { out = { hata: String(e.message || e).slice(0, 200) }; }
    try { socket.send(JSON.stringify({ ...out, no: order.no })); } catch {}
  };
  socket.onclose = () => { clearTimeout(timer); if (link === socket) link = null; setTimeout(connect, 3000); };
}
chrome.alarms.create("bagla", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(connect);
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
connect();
