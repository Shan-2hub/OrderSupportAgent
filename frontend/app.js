const API_BASE = (window.ORDER_SUPPORT_API_BASE || "").replace(/\/$/, "");
const $ = (id) => document.getElementById(id);
const state = { token: sessionStorage.getItem("osa_token") || "", customer: null, orders: [], refunds: [], view: "overview", authMode: "login", busy: false };
const money = (cents, currency = "USD") => new Intl.NumberFormat("en-US", { style: "currency", currency }).format(Number(cents || 0) / 100);
const safe = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
const initials = (name = "Customer") => name.split(/\s+/).slice(0,2).map(x => x[0] || "").join("").toUpperCase();
let toastTimer;

function toast(message, kind = "") {
  const node = $("toast");
  node.textContent = message;
  node.className = "toast show " + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.className = "toast", 3400);
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = "Bearer " + state.token;
  const response = await fetch(API_BASE + path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || data.message || "Request failed (" + response.status + ")");
  return data;
}

function setAuthMode(mode) {
  state.authMode = mode;
  document.querySelectorAll("[data-auth-tab]").forEach(b => b.classList.toggle("active", b.dataset.authTab === mode));
  $("name-field").classList.toggle("hidden", mode !== "register");
  $("auth-title").textContent = mode === "login" ? "Sign in to your account" : "Create your support account";
  $("auth-subtitle").textContent = mode === "login" ? "Pick up where you left off." : "A few details, then you're all set.";
  $("auth-submit").innerHTML = mode === "login" ? 'Continue <span>→</span>' : 'Create account <span>→</span>';
  $("auth-password").autocomplete = mode === "login" ? "current-password" : "new-password";
}

function showScreen(screen) {
  $("auth-screen").classList.toggle("hidden", screen !== "auth");
  $("app-screen").classList.toggle("hidden", screen !== "app");
}

function setBusy(button, busy, label = "Please wait…") {
  if (!button) return;
  if (busy) {
    button.dataset.original = button.innerHTML;
    button.disabled = true;
    button.innerHTML = label;
  } else {
    button.disabled = false;
    if (button.dataset.original) button.innerHTML = button.dataset.original;
  }
}

async function authenticate(email, password, name = "") {
  const button = $("auth-submit");
  setBusy(button, true);
  try {
    const path = state.authMode === "register" ? "/auth/register" : "/auth/login";
    const body = state.authMode === "register" ? { email, password, name } : { email, password };
    const data = await api(path, { method: "POST", body: JSON.stringify(body) });
    state.token = data.access_token;
    sessionStorage.setItem("osa_token", state.token);
    state.customer = data.customer;
    await openWorkspace();
    toast(state.authMode === "register" ? "Your account is ready." : "Welcome back.", "success");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

async function demoLogin(customerId) {
  const button = document.querySelector('[data-demo-customer="' + customerId + '"]');
  if (button) button.disabled = true;
  try {
    const data = await api("/auth/demo-token", { method: "POST", body: JSON.stringify({ customer_id: customerId }) });
    state.token = data.access_token;
    sessionStorage.setItem("osa_token", state.token);
    state.customer = data.customer;
    await openWorkspace();
    toast("Demo account connected.", "success");
  } catch (error) {
    toast(error.message, "error");
  } finally {
    if (button) button.disabled = false;
  }
}

async function openWorkspace() {
  const [me, dashboard] = await Promise.all([api("/auth/me"), api("/support/dashboard")]);
  state.customer = me.customer;
  state.orders = dashboard.orders || [];
  state.refunds = dashboard.refunds || [];
  $("user-name").textContent = state.customer.name;
  $("user-email").textContent = state.customer.email;
  $("user-avatar").textContent = initials(state.customer.name);
  $("welcome-name").textContent = state.customer.name.split(" ")[0];
  $("chat-name").textContent = state.customer.name.split(" ")[0];
  $("orders-nav-count").textContent = state.orders.length;
  $("stat-orders").textContent = state.orders.length;
  $("stat-delivered").textContent = state.orders.filter(o => o.status === "delivered").length;
  $("stat-refunds").textContent = state.refunds.length;
  $("stat-limit").textContent = money(dashboard.policy.self_service_refund_limit_usd * 100);
  $("today-date").textContent = new Intl.DateTimeFormat("en", { month:"short", day:"numeric", year:"numeric" }).format(new Date());
  renderRecentOrders();
  renderOrders();
  renderRefunds();
  showScreen("app");
  navigate(state.view || "overview");
}

function statusClass(status) {
  const value = String(status || "").toLowerCase();
  if (value.includes("deliver") || value === "succeeded") return "status-delivered";
  if (value.includes("ship")) return "status-shipped";
  if (value.includes("escalat") || value.includes("failed")) return "status-escalated";
  if (value.includes("refund") || value.includes("demo_recorded")) return "status-refund";
  return "status-pending";
}

function statusLabel(status) {
  return String(status || "unknown").replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
}

function renderRecentOrders() {
  const wrap = $("recent-orders");
  if (!state.orders.length) {
    wrap.innerHTML = '<div class="empty-state"><strong>No orders yet</strong>Your orders will appear here after your first purchase.</div>';
    return;
  }
  wrap.innerHTML = state.orders.slice(0,3).map(order => `
    <div class="order-row">
      <div class="order-symbol">▤</div>
      <div class="order-main"><b>${safe(order.order_id)}</b><small>Updated ${safe(order.updated_at || "recently")}</small></div>
      <div class="order-row-right"><b>${money(order.total_cents, order.currency)}</b><span class="status-badge ${statusClass(order.status)}">${safe(statusLabel(order.status))}</span></div>
    </div>`).join("");
}

function renderOrders(filter = "") {
  const wrap = $("all-orders");
  const query = filter.toLowerCase();
  const list = state.orders.filter(o => [o.order_id,o.status].some(v => String(v).toLowerCase().includes(query)));
  if (!list.length) {
    wrap.innerHTML = '<div class="panel empty-state"><strong>No matching orders</strong>Try another order ID or status.</div>';
    return;
  }
  wrap.innerHTML = list.map((order, i) => `
    <article class="order-card">
      <div class="order-card-top"><span class="order-card-id">${safe(order.order_id)}</span><span class="status-badge ${statusClass(order.status)}">${safe(statusLabel(order.status))}</span></div>
      <div class="order-card-product"><div class="product-art">${i % 2 ? "◫" : "✧"}</div><div><b>Order ${safe(order.order_id)}</b><small>Updated · ${safe(order.updated_at || "Date unavailable")}</small></div></div>
      <div class="order-meta"><div><span>Order total</span><b>${money(order.total_cents, order.currency)}</b></div><div><span>Refundable balance</span><b>${money(order.refundable_cents, order.currency)}</b></div></div>
      <div class="order-card-actions"><button data-order-question="${safe(order.order_id)}">Ask about order</button><button data-order-refund="${safe(order.order_id)}" ${Number(order.refundable_cents) <= 0 ? "disabled" : ""}>Request refund</button></div>
    </article>`).join("");
}

function renderRefunds() {
  const wrap = $("refund-table-wrap");
  $("refund-count").textContent = state.refunds.length + (state.refunds.length === 1 ? " record" : " records");
  if (!state.refunds.length) {
    wrap.innerHTML = '<div class="empty-state"><strong>No refunds recorded</strong>When you request a refund, its status will appear here.</div>';
    return;
  }
  wrap.innerHTML = `<table class="refund-table"><thead><tr><th>REFUND</th><th>ORDER</th><th>PROVIDER</th><th>AMOUNT</th><th>STATUS</th></tr></thead><tbody>${state.refunds.map(r => `
    <tr><td><b>#${safe(r.refund_id)}</b></td><td>${safe(r.order_id)}</td><td>${safe(statusLabel(r.provider))}</td><td><b>${money(r.amount_cents)}</b></td><td><span class="status-badge ${statusClass(r.status)}">${safe(statusLabel(r.status))}</span></td></tr>`).join("")}</tbody></table>`;
}

function navigate(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + view));
  document.querySelectorAll(".nav-item").forEach(b => b.classList.toggle("active", b.dataset.view === view));
  const labels = { overview:"Overview", orders:"My orders", refunds:"Refunds", policies:"Help & policies", chat:"Support chat" };
  $("current-page-label").textContent = labels[view] || "Overview";
  if (view === "chat") $("chat-input").focus();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function addMessage(text, role, extra = null) {
  const wrap = $("chat-messages");
  const row = document.createElement("div");
  row.className = "message-row " + (role === "user" ? "user-message" : "assistant-message");
  const content = document.createElement("div");
  content.className = "message-content";
  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  bubble.textContent = text;
  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = role === "user" ? "You · Just now" : "Order Assist · Just now";
  content.append(bubble, meta);
  if (extra && role === "assistant") {
    const detail = document.createElement("div");
    detail.className = "message-detail";
    const badges = [];
    if (extra.status) badges.push("Status: " + extra.status);
    if (extra.citations?.length) badges.push("Sources: " + extra.citations.join(", "));
    if (extra.next_step) badges.push("Next: " + extra.next_step);
    if (extra.validation?.decision) badges.push("Safety check: " + extra.validation.decision);
    detail.textContent = badges.join(" · ");
    content.append(detail);
  }
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = role === "user" ? initials(state.customer?.name || "You") : "✦";
  row.append(avatar, content);
  wrap.append(row);
  wrap.scrollTop = wrap.scrollHeight;
  return row;
}

async function sendMessage(message) {
  const text = message.trim();
  if (!text || state.busy) return;
  state.busy = true;
  $("chat-send").disabled = true;
  $("chat-input").value = "";
  addMessage(text, "user");
  const pending = addMessage("Checking your account and support rules…", "assistant");
  pending.querySelector(".message-bubble").classList.add("typing");
  try {
    const requestId = (window.crypto?.randomUUID?.() || "req-" + Date.now() + "-" + Math.random().toString(16).slice(2));
    const orderMatch = text.match(/\bORD-\d{4}\b/i);
    const result = await api("/support/chat", {
      method:"POST",
      body:JSON.stringify({ message:text, order_id:orderMatch?.[0]?.toUpperCase() || null, request_id:requestId })
    });
    pending.remove();
    addMessage(result.message, "assistant", result);
    if (result.status === "ESCALATE") toast("Your request needs a support specialist.", "success");
    await refreshDashboard();
  } catch (error) {
    pending.remove();
    addMessage("I couldn't complete that request: " + error.message + ". Please try again or contact support.", "assistant");
    toast(error.message, "error");
  } finally {
    state.busy = false;
    $("chat-send").disabled = false;
    $("chat-input").focus();
  }
}

async function refreshDashboard() {
  try {
    const dashboard = await api("/support/dashboard");
    state.orders = dashboard.orders || [];
    state.refunds = dashboard.refunds || [];
    $("orders-nav-count").textContent = state.orders.length;
    $("stat-orders").textContent = state.orders.length;
    $("stat-delivered").textContent = state.orders.filter(o => o.status === "delivered").length;
    $("stat-refunds").textContent = state.refunds.length;
    renderRecentOrders();
    renderOrders($("order-search").value || "");
    renderRefunds();
  } catch {}
}

function logout() {
  state.token = "";
  state.customer = null;
  sessionStorage.removeItem("osa_token");
  showScreen("auth");
  setAuthMode("login");
}

function bindEvents() {
  document.querySelectorAll("[data-auth-tab]").forEach(b => b.addEventListener("click", () => setAuthMode(b.dataset.authTab)));
  $("auth-form").addEventListener("submit", e => {
    e.preventDefault();
    authenticate($("auth-email").value.trim(), $("auth-password").value, $("auth-name").value.trim());
  });
  document.querySelectorAll("[data-demo-customer]").forEach(b => b.addEventListener("click", () => demoLogin(b.dataset.demoCustomer)));
  $("toggle-password").addEventListener("click", () => {
    const p = $("auth-password");
    p.type = p.type === "password" ? "text" : "password";
    $("toggle-password").textContent = p.type === "password" ? "Show" : "Hide";
  });
  document.addEventListener("click", e => {
    const viewButton = e.target.closest("[data-view]");
    const promptButton = e.target.closest("[data-prompt]");
    const ask = e.target.closest("[data-order-question]");
    const refund = e.target.closest("[data-order-refund]");
    if (ask) { navigate("chat"); sendMessage("Where is order " + ask.dataset.orderQuestion + "?"); return; }
    if (refund) { navigate("chat"); sendMessage("I would like to request a refund for order " + refund.dataset.orderRefund + ". What amount can I request?"); return; }
    if (promptButton) { navigate("chat"); sendMessage(promptButton.dataset.prompt); return; }
    if (viewButton) { navigate(viewButton.dataset.view); }
  });
  $("chat-form").addEventListener("submit", e => { e.preventDefault(); sendMessage($("chat-input").value); });
  $("chat-input").addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("chat-form").requestSubmit(); }
  });
  $("order-search").addEventListener("input", e => renderOrders(e.target.value));
  $("logout-btn").addEventListener("click", logout);
  $("help-button").addEventListener("click", () => navigate("chat"));
}

async function init() {
  bindEvents();
  if (state.token) {
    try { await openWorkspace(); return; }
    catch { state.token = ""; sessionStorage.removeItem("osa_token"); }
  }
  showScreen("auth");
}

init();
