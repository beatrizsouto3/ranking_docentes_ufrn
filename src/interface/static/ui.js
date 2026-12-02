// Desenha o HTML gerado no Python e devolve cliques/digitação como eventos para o Streamlit
const TYPING_DELAY = 300;

function scrollToTop() {
  const main = document.querySelector('[data-testid="stMain"]');
  if (main) main.scrollTo(0, 0);
  window.scrollTo(0, 0);
}

function syncAttributes(from, to) {
  // data-open é estado só do navegador (dropdown aberto), o Python não o conhece
  for (const { name } of [...from.attributes]) {
    if (!to.hasAttribute(name) && name !== "data-open") from.removeAttribute(name);
  }
  for (const { name, value } of [...to.attributes]) if (from.getAttribute(name) !== value) from.setAttribute(name, value);
}

function syncFormValue(from) {
  // Campo em uso (digitando ou com a lista aberta) mantém o valor da pessoa
  if (from === document.activeElement) return;
  if (from.tagName === "INPUT") from.value = from.getAttribute("value") ?? "";
  if (from.tagName === "SELECT") {
    const chosen = from.querySelector("option[selected]");
    if (chosen) from.value = chosen.value;
  }
}

function morph(from, to) {
  // Atualiza só os nós que mudaram, para não recriar o select aberto nem o input em foco
  const current = [...from.childNodes];
  const next = [...to.childNodes];
  next.forEach((node, i) => {
    const old = current[i];
    if (!old) return from.appendChild(node.cloneNode(true));
    if (old.nodeType !== node.nodeType || old.nodeName !== node.nodeName) {
      return from.replaceChild(node.cloneNode(true), old);
    }
    if (old.nodeType !== Node.ELEMENT_NODE) {
      if (old.nodeValue !== node.nodeValue) old.nodeValue = node.nodeValue;
      return;
    }
    if (old.isEqualNode(node)) return;
    syncAttributes(old, node);
    morph(old, node);
    syncFormValue(old);
  });
  for (let i = current.length - 1; i >= next.length; i--) from.removeChild(current[i]);
}

function render(root, html) {
  const template = document.createElement("template");
  template.innerHTML = html;
  morph(root, template.content);
}

// Tooltip dos gráficos: só no navegador, sem ida ao Python; fica no body para o morph não apagá-lo
const TIP_OFFSET = 14;

function tooltip() {
  let tip = document.querySelector("body > .rk-tip");
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "rk-tip";
    tip.setAttribute("role", "tooltip");
    document.body.appendChild(tip);
  }
  return tip;
}

function hideTip() {
  const tip = document.querySelector("body > .rk-tip");
  if (tip) tip.removeAttribute("data-show");
}

function placeTip(tip, event) {
  // Vira para o outro lado do cursor quando passaria da borda da janela
  const { innerWidth, innerHeight } = window;
  const { width, height } = tip.getBoundingClientRect();
  let x = event.clientX + TIP_OFFSET;
  let y = event.clientY + TIP_OFFSET;
  if (x + width > innerWidth - 8) x = event.clientX - TIP_OFFSET - width;
  if (y + height > innerHeight - 8) y = event.clientY - TIP_OFFSET - height;
  tip.style.transform = `translate(${Math.max(8, x)}px, ${Math.max(8, y)}px)`;
}

function bindTips(root) {
  root.addEventListener("mouseover", (event) => {
    const target = event.target.closest?.("[data-tip]");
    if (!target || !root.contains(target)) return;
    const tip = tooltip();
    tip.textContent = target.dataset.tip;
    tip.setAttribute("data-show", "");
    placeTip(tip, event);
  });
  root.addEventListener("mousemove", (event) => {
    const tip = document.querySelector("body > .rk-tip[data-show]");
    if (tip && event.target.closest?.("[data-tip]")) placeTip(tip, event);
  });
  root.addEventListener("mouseout", (event) => {
    const from = event.target.closest?.("[data-tip]");
    if (from && !from.contains(event.relatedTarget)) hideTip();
  });
  window.addEventListener("scroll", hideTip, true);
}

function closeDropdowns(root, except = null) {
  root.querySelectorAll("[data-dropdown][data-open]").forEach((d) => d !== except && d.removeAttribute("data-open"));
}

function bind(root) {
  document.addEventListener("click", (event) => {
    if (!root.isConnected) return;
    if (!event.target.closest || !event.target.closest("[data-dropdown]")) closeDropdowns(root);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && root.isConnected) closeDropdowns(root);
  });
  root.addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-toggle]");
    if (toggle && root.contains(toggle)) {
      const dropdown = toggle.closest("[data-dropdown]");
      closeDropdowns(root, dropdown);
      dropdown.toggleAttribute("data-open");
      return;
    }
    if (event.target.closest("[data-dropdown]")) closeDropdowns(root);
    const target = event.target.closest("[data-action]");
    if (!target || !root.contains(target)) return;
    event.preventDefault();
    const { action, value } = target.dataset;
    if (action === "scroll") {
      const section = root.querySelector(`#${value}`);
      if (section) section.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    root._send({ action, value: value ?? null });
  });
  root.addEventListener("input", (event) => {
    const field = event.target.dataset?.input;
    if (!field || event.target.tagName !== "INPUT") return;
    clearTimeout(root._timers[field]);
    root._timers[field] = setTimeout(() => root._send({ action: field, value: event.target.value }), TYPING_DELAY);
  });
  root.addEventListener("change", (event) => {
    const field = event.target.dataset?.input;
    if (field && event.target.tagName === "SELECT") root._send({ action: field, value: event.target.value });
  });
  root.addEventListener("keydown", (event) => {
    const field = event.target.dataset?.input;
    if (!field || event.key !== "Enter") return;
    clearTimeout(root._timers[field]);
    root._send({ action: field, value: event.target.value });
  });
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let root = parentElement.querySelector(":scope > .rk-mount");
  if (!root) {
    root = document.createElement("div");
    root.className = "rk-mount";
    root._timers = {};
    parentElement.appendChild(root);
    bind(root);
    bindTips(root);
  }
  root._send = (payload) => setTriggerValue("event", { ...payload, nonce: Date.now() });
  if (!data) return;
  document.documentElement.dataset.rkTheme = data.theme;
  if (root._html !== data.html) {
    hideTip();
    render(root, data.html);
    root._html = data.html;
  }
  if (root._page !== data.page) {
    if (root._page !== undefined) scrollToTop();
    root._page = data.page;
  }
}
