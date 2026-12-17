// Page building and the two filter controls, which share one interface:
// node, picked(), clear() and offer(values, title, nameOf).

// textContent / text nodes only: scraped data is never interpreted as HTML.
export const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

// Offering the same again changes nothing, so an open list stays open during a reload.
const onChangeOnly = (render) => {
  let last;
  return (...offer) => {
    const next = JSON.stringify(offer.slice(0, 2));
    if (next !== last) render(...offer);
    last = next;
  };
};

export function dropdown(label, onChange) {
  const node = el("select", { ariaLabel: label, onchange: onChange });
  return {
    node,
    picked: () => (node.value ? [node.value] : []),
    clear: () => { node.value = ""; },
    offer: onChangeOnly((values, title, nameOf) => {
      const picked = node.value;
      node.replaceChildren(new Option(title, ""),
        ...values.map((value) => new Option(nameOf(value), value)));
      node.value = picked;
    }),
  };
}

// A button that opens a grid of toggles; any number can be on.
export function toggles(label, onChange) {
  const on = new Set();
  const menu = el("div", { popover: "auto", className: "menu", ariaLabel: label });
  const button = el("button", { type: "button", popoverTargetElement: menu });
  let title = label;
  const paint = () => {
    const list = [...on].sort((a, b) => a - b);
    const summary = list.length > 4 ? `${list.length} 项` : list.join("、");
    button.textContent = list.length ? `${title}：${summary} ▾` : `${title} ▾`;
    for (const item of menu.querySelectorAll("[value]")) {
      item.ariaPressed = String(on.has(item.value));
    }
  };
  const clear = () => {
    on.clear();
    paint();
  };
  const flip = (value) => {
    if (!on.delete(value)) on.add(value);
    paint();
    onChange();
  };
  const offer = onChangeOnly((values, heading, nameOf) => {
    title = heading;
    menu.replaceChildren(
      ...values.map((value) => el("button",
        { type: "button", value, onclick: () => flip(value) }, nameOf(value))),
      el("button", { type: "button", className: "wide", onclick: () => { clear(); onChange(); } },
        "清除"));
    paint();
  });
  return { node: el("span", {}, button, menu), picked: () => [...on], clear, offer };
}
