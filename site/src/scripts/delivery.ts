// Renders an order's downloads from the API's delivery view. Shared by /thank-you and /downloads.
export interface DeliveryView {
  status: "paid" | "refunded";
  orderId: string;
  sku: string;
  downloadsLeft: number;
  files: { sku: string; name: string; version: string; url: string }[];
}

const el = (tag: string, attrs: Record<string, string> = {}, text = "") => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text) e.textContent = text;
  return e;
};

export function renderDelivery(root: HTMLElement, v: DeliveryView): void {
  root.replaceChildren();
  root.append(el("p", {}, `Order ${v.orderId}`));
  if (v.status === "refunded") {
    root.append(el("p", { class: "note" }, "This order was refunded, so its downloads are closed."));
    return;
  }
  const list = el("ul", { class: "downloads" });
  for (const f of v.files) {
    const li = el("li");
    li.append(el("a", { href: f.url, class: "btn btn-ghost", download: "" }, f.name.includes("Google-Sheets")
      ? `Google Sheets version (${f.sku})` : `Excel version (${f.sku})`));
    li.append(el("span", { class: "small muted" }, ` v${f.version}`));
    list.append(li);
  }
  root.append(list);
  root.append(el("p", { class: "small muted" },
    `${v.downloadsLeft} downloads left on this link. Save your order number: with your email it finds this page again at /downloads.`));
}
