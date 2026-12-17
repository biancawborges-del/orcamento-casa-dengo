/* Camada de dados: Supabase (banco + login) com a mesma interface que o site usava
   (collection().onSnapshot, doc().get/set/update/delete), mais a tela de login. */
(function () {
  "use strict";
  const cfg = window.ORC_CONFIG || {};
  const ready = {};
  ready.promise = new Promise(r => (ready.resolve = r));

  // window.claude.use(name) → o app pede "db" e "downloads"
  window.claude = {
    use: name => ready.promise.then(api => (name === "db" ? api.db : name === "downloads" ? api.downloads : name === "files" ? api.files : null))
  };

  const downloads = {
    save: async ({ filename, data }) => {
      const blob = data instanceof Blob ? data : new Blob([data]);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      return { status: "saved" };
    }
  };

  const configured = cfg.supabaseUrl && /^https:\/\//.test(cfg.supabaseUrl) && cfg.supabaseAnonKey && !/COLE/.test(cfg.supabaseAnonKey);
  if (!configured || !window.supabase) {
    document.addEventListener("DOMContentLoaded", () => showLogin("O site ainda não está ligado ao Supabase. Preencha o arquivo config.js (veja o README)."));
    return;
  }
  const sb = window.supabase.createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, { auth: { persistSession: true, autoRefreshToken: true } });

  const errOf = e => {
    const msg = ((e && e.code ? e.code + " " : "") + ((e && (e.message || e.details)) || "")).trim();
    if (e && (e.code === "42501" || /row-level security|permission/i.test(msg))) return { code: "invalid_argument", message: msg };
    if (/fetch|network|Failed|Load failed|offline|timeout/i.test(msg)) return { code: "unavailable", offline: true, message: msg };
    return { code: "unavailable", message: msg };
  };
  const snapDoc = (path, data) => ({ id: path.split("/").pop(), exists: !!data, data: () => data || undefined, metadata: { fromCache: false, hasPendingWrites: false } });

  // ouvintes por coleção e por documento
  const colListeners = {}; // col -> Set(fn)
  const docListeners = {}; // path -> Set(fn)
  // cache local (só neste aparelho) para abrir na hora; o banco confirma logo depois
  const CK = "orc-cache-v1";
  let cache = {}; try { cache = JSON.parse(localStorage.getItem(CK) || "{}") || {}; } catch (e) { cache = {}; }
  let saveT = null;
  function saveCache() { clearTimeout(saveT); saveT = setTimeout(() => { try { localStorage.setItem(CK, JSON.stringify(cache)); } catch (e) {} }, 400); }
  function clearCache() { try { localStorage.removeItem(CK); } catch (e) {} cache = {}; }
  window.__orcClearCache = clearCache;
  // ---------- fila offline: grava no aparelho na hora e envia quando a internet voltar ----------
  const OK = "orc-outbox-v1";
  let outbox = []; try { outbox = JSON.parse(localStorage.getItem(OK) || "[]") || []; } catch (e) { outbox = []; }
  const saveOutbox = () => { try { localStorage.setItem(OK, JSON.stringify(outbox)); } catch (e) {} window.dispatchEvent(new CustomEvent("orc-pending", { detail: outbox.length })); };
  const isNet = e => !navigator.onLine || (e && e.offline) || /fetch|network|Failed|Load failed|offline|timeout/i.test(String((e && (e.message || e.details)) || e || ""));
  // aplica uma operação numa lista de linhas {path,data}
  function applyOp(rows, op) {
    const i = rows.findIndex(r => r.path === op.path);
    if (op.t === "delete") { if (i >= 0) rows.splice(i, 1); return rows; }
    const base = i >= 0 ? rows[i].data : null;
    const data = op.t === "set" ? op.data : Object.assign({}, base || {}, op.patch);
    if (i >= 0) rows[i] = { path: op.path, data }; else rows.push({ path: op.path, data });
    return rows;
  }
  const withPending = (col, rows) => outbox.filter(o => o.col === col).reduce((r, o) => applyOp(r, o), rows.map(r => ({ path: r.path, data: r.data })));
  function applyLocal(op) {
    const col = op.col;
    cache[col] = applyOp((cache[col] || []).map(r => ({ path: r.path, data: r.data })), op); saveCache();
    const set = colListeners[col]; if (set && set.size) emitRows(set, cache[col], true);
    if (docListeners[op.path]) { const row = cache[col].find(r => r.path === op.path); const v = row ? row.data : null; cache["doc:" + op.path] = v;
      docListeners[op.path].forEach(fn => fn.next({ id: op.path.split("/").pop(), exists: !!v, data: () => v || undefined, metadata: { fromCache: true, hasPendingWrites: true } })); }
  }
  async function sendOp(op) {
    if (op.t === "set") { const { error } = await sb.from("docs").upsert({ path: op.path, col: op.col, data: op.data }); if (error) throw errOf(error); return; }
    if (op.t === "delete") { const { error } = await sb.from("docs").delete().eq("path", op.path); if (error) throw errOf(error); return; }
    // update: junta com o que está no banco agora (preserva o que a outra mudou em outros campos)
    const { data, error } = await sb.from("docs").select("data").eq("path", op.path).maybeSingle(); if (error) throw errOf(error);
    if (!data) return; // apagado por alguém nesse meio tempo
    const r = await sb.from("docs").update({ data: Object.assign({}, data.data, op.patch) }).eq("path", op.path); if (r.error) throw errOf(r.error);
  }
  let flushing = null;
  function flush() {
    if (flushing) return flushing;
    flushing = (async () => {
      while (outbox.length) {
        if (!navigator.onLine) break;
        try { await sendOp(outbox[0]); const done = outbox.shift(); saveOutbox(); changed(done.path); }
        catch (e) { if (isNet(e)) break; console.error("Descartada alteração que o banco recusou", outbox[0], e); outbox.shift(); saveOutbox(); }
      }
    })().finally(() => { flushing = null; });
    return flushing;
  }
  window.__orcFlush = flush;
  window.__orcPending = () => outbox.length;
  window.addEventListener("online", () => flush());
  setInterval(() => { if (outbox.length) flush(); }, 30000);
  // grava: aplica no aparelho na hora; se estiver sem internet, guarda na fila
  async function write(op) {
    applyLocal(op);
    if (outbox.length || !navigator.onLine) { outbox.push(op); saveOutbox(); flush(); return; }
    try { await sendOp(op); changed(op.path); }
    catch (e) { if (isNet(e)) { outbox.push(op); saveOutbox(); return; } changed(op.path); throw e; }
  }

  // primeira carga: uma única consulta para tudo
  let allP = null;
  function fetchAll() {
    if (!allP) allP = (async () => {
      const { data, error } = await sb.from("docs").select("path,col,data").limit(20000);
      if (error) { allP = null; throw errOf(error); }
      const by = {}; (data || []).forEach(r => { (by[r.col] = by[r.col] || []).push({ path: r.path, data: r.data }); });
      return by;
    })();
    return allP;
  }
  const firstDone = new Set();
  async function fetchCol(col) {
    if (!firstDone.has(col)) { firstDone.add(col); const by = await fetchAll(); return by[col] || []; }
    const { data, error } = await sb.from("docs").select("path,data").eq("col", col).limit(5000);
    if (error) throw errOf(error);
    return data || [];
  }
  function emitRows(set, rows, fromCache) {
    const docs = rows.map(r => snapDoc(r.path, r.data));
    const snap = { docs, size: docs.length, empty: !docs.length, metadata: { fromCache, hasPendingWrites: false }, docChanges: () => [] };
    set.forEach(fn => fn.next(snap));
  }
  async function emitCol(col) {
    const set = colListeners[col]; if (!set || !set.size) return;
    try {
      const rows = withPending(col, await fetchCol(col));
      cache[col] = rows; saveCache();
      emitRows(set, rows, false);
    } catch (e) { set.forEach(fn => fn.error && fn.error(e)); }
  }
  async function emitDoc(path) {
    const set = docListeners[path]; if (!set || !set.size) return;
    try {
      const { data, error } = await sb.from("docs").select("data").eq("path", path).maybeSingle();
      if (error) throw errOf(error);
      const col0 = path.split("/")[0]; const pr = withPending(col0, data ? [{ path, data: data.data }] : []).find(r => r.path === path);
      const s = snapDoc(path, pr ? pr.data : null);
      cache["doc:" + path] = pr ? pr.data : null; saveCache();
      set.forEach(fn => fn.next(s));
    } catch (e) { set.forEach(fn => fn.error && fn.error(e)); }
  }
  const pending = new Set(); let timer = null;
  function schedule(key) { pending.add(key); clearTimeout(timer); timer = setTimeout(() => { const ks = [...pending]; pending.clear(); ks.forEach(k => (k.includes("/") ? emitDoc(k) : emitCol(k))); }, 120); }
  function changed(path) { const col = path.split("/")[0]; schedule(col); if (docListeners[path]) schedule(path); }

  let channel = null;
  function startRealtime() {
    if (channel) return;
    channel = sb.channel("docs-changes")
      .on("postgres_changes", { event: "*", schema: "public", table: "docs" }, payload => {
        const p = (payload.new && payload.new.path) || (payload.old && payload.old.path);
        if (p) changed(p); else Object.keys(colListeners).forEach(schedule);
      })
      .subscribe();
    // rede de segurança: atualiza ao voltar para a aba
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { Object.keys(colListeners).forEach(schedule); Object.keys(docListeners).forEach(schedule); } });
  }

  const db = {
    collection(col) {
      return {
        onSnapshot(next, error) {
          (colListeners[col] = colListeners[col] || new Set());
          const l = { next, error }; colListeners[col].add(l); startRealtime();
          if (cache[col]) { try { emitRows(new Set([l]), cache[col], true); } catch (e) {} }
          emitCol(col);
          return () => colListeners[col].delete(l);
        }
      };
    },
    doc(path) {
      const col = path.split("/")[0];
      return {
        async get() { const { data, error } = await sb.from("docs").select("data").eq("path", path).maybeSingle(); if (error) throw errOf(error); return snapDoc(path, data && data.data); },
        async set(data) { await write({ t: "set", path, col, data }); },
        async update(patch) { await write({ t: "update", path, col, patch }); },
        async delete() { await write({ t: "delete", path, col }); },
        onSnapshot(next, error) {
          (docListeners[path] = docListeners[path] || new Set());
          const l = { next, error }; docListeners[path].add(l); startRealtime();
          if (("doc:" + path) in cache) { try { const v = cache["doc:" + path]; next({ id: path.split("/").pop(), exists: !!v, data: () => v || undefined, metadata: { fromCache: true, hasPendingWrites: false } }); } catch (e) {} }
          emitDoc(path);
          return () => docListeners[path].delete(l);
        }
      };
    }
  };

  // ---------- comprovantes (Supabase Storage, bucket privado "comprovantes") ----------
  const files = {
    async upload(file, prefix) {
      const ext = (file.name.split(".").pop() || "bin").toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 5);
      const path = (prefix || "casa") + "/" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7) + "." + ext;
      const { error } = await sb.storage.from("comprovantes").upload(path, file, { contentType: file.type || "application/octet-stream", upsert: false });
      if (error) throw { code: "upload", message: error.message };
      return path;
    },
    async url(path) {
      const { data, error } = await sb.storage.from("comprovantes").createSignedUrl(path, 600);
      if (error) throw { code: "upload", message: error.message };
      return data.signedUrl;
    },
    async remove(path) { await sb.storage.from("comprovantes").remove([path]); }
  };

  // ---------- login ----------
  function showLogin(msg) {
    if (window.__splHide) window.__splHide();
    const box = document.getElementById("login"); if (!box) return;
    box.hidden = false;
    const m = document.getElementById("loginMsg"); if (m) { m.textContent = msg || ""; m.hidden = !msg; }
  }
  function hideLogin() { const box = document.getElementById("login"); if (box) box.hidden = true; }
  let started = false;
  async function start(session) {
    if (started) return; started = true;
    hideLogin();
    const who = document.getElementById("whoami"); if (who) who.textContent = session.user.email;
    ready.resolve({ db, downloads, files });
    flush();
    // confere se é membro em paralelo (as regras do banco já bloqueiam quem não é)
    const { data, error } = await sb.rpc("is_member");
    // sem internet: segue com os dados salvos no aparelho (não desloga)
    if (error && (!navigator.onLine || /fetch|network|load failed|timeout/i.test(error.message || ""))) return;
    if (error || data !== true) {
      started = false; clearCache(); await sb.auth.signOut();
      const app = document.getElementById("main"); if (app) app.innerHTML = "";
      showLogin(error
        ? "Não consegui verificar o acesso no banco (" + (error.code || "") + " " + (error.message || "") + "). Confira se o SQL de estrutura foi rodado inteiro."
        : "O e-mail " + session.user.email + " não está na lista de membros do banco. Confira a tabela members no Supabase.");
      return;
    }
  }
  document.addEventListener("DOMContentLoaded", async () => {
    const form = document.getElementById("loginForm");
    form.addEventListener("submit", async e => {
      e.preventDefault();
      const btn = document.getElementById("loginBtn"); btn.disabled = true;
      const email = document.getElementById("loginEmail").value.trim();
      const password = document.getElementById("loginPass").value;
      const { data, error } = await sb.auth.signInWithPassword({ email, password });
      btn.disabled = false;
      if (error) { showLogin(/invalid/i.test(error.message) ? "E-mail ou senha incorretos." : "Não foi possível entrar agora. Tente de novo."); return; }
      start(data.session);
    });
    // Quando o iPhone (Senhas do iCloud / Face ID) preenche e-mail e senha sozinho, entra direto.
    {
      let typed = 0, timer = 0, sent = false;
      const em = document.getElementById("loginEmail"), pw = document.getElementById("loginPass");
      form.addEventListener("keydown", () => { typed = Date.now(); });
      const auto = () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
          const recentKey = Date.now() - typed < 600;
          if (!sent && !recentKey && em.value.trim() && pw.value.length >= 1 && !document.getElementById("loginBtn").disabled) {
            sent = true; form.requestSubmit(); setTimeout(() => { sent = false; }, 4000);
          }
        }, 350);
      };
      pw.addEventListener("input", auto); pw.addEventListener("change", auto);
    }
    document.getElementById("forgot").addEventListener("click", async () => {
      const email = document.getElementById("loginEmail").value.trim();
      if (!email) { showLogin("Digite seu e-mail acima e toque de novo em “Esqueci a senha”."); return; }
      const { error } = await sb.auth.resetPasswordForEmail(email, { redirectTo: location.origin + location.pathname });
      showLogin(error ? "Não foi possível enviar o e-mail agora." : "Enviamos um link para redefinir a senha no seu e-mail.");
    });
    const out = document.getElementById("logout");
    if (out) out.addEventListener("click", async () => { clearCache(); await sb.auth.signOut(); location.reload(); });
    // link de redefinição de senha
    sb.auth.onAuthStateChange(async (ev, session) => {
      if (ev === "PASSWORD_RECOVERY") {
        document.getElementById("resetBox").hidden = false; hideLogin();
      }
    });
    document.getElementById("resetForm").addEventListener("submit", async e => {
      e.preventDefault();
      const password = document.getElementById("resetPass").value;
      const { error } = await sb.auth.updateUser({ password });
      document.getElementById("resetMsg").textContent = error ? "Não deu certo: use pelo menos 6 caracteres." : "Senha alterada. Recarregando…";
      if (!error) setTimeout(() => location.replace(location.pathname), 1200);
    });
    let session = null;
    try { const { data } = await sb.auth.getSession(); session = data.session; } catch (e) {}
    // sem internet o token pode não renovar: usa a sessão salva no aparelho para abrir o app com os últimos dados
    if (!session && !navigator.onLine) {
      try { const k = Object.keys(localStorage).find(x => /^sb-.*-auth-token$/.test(x)); const v = k && JSON.parse(localStorage.getItem(k)); if (v && v.user) session = { user: v.user, offline: true }; } catch (e) {}
    }
    if (session && !location.hash.includes("type=recovery")) start(session); else if (!location.hash.includes("type=recovery")) showLogin("");
  });
})();
