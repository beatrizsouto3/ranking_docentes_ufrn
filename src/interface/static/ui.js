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
  }
  root._send = (payload) => setTriggerValue("event", { ...payload, nonce: Date.now() });
  if (!data) return;
  document.documentElement.dataset.rkTheme = data.theme;
  if (root._html !== data.html) {
    render(root, data.html);
    root._html = data.html;
  }
  if (root._page !== data.page) {
    if (root._page !== undefined) scrollToTop();
    root._page = data.page;
  }
}
