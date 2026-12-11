// Fills operator details and network facts into /terms and /privacy from /api/config.
(async () => {
  let cfg = {};
  try { cfg = await (await fetch("/api/config")).json(); } catch { /* keep the placeholders */ }
  const op = cfg.operator || {};
  const nets = (cfg.networks && cfg.networks.length ? cfg.networks : [cfg]).filter((n) => n && n.chainName);
  const testnet = nets.length ? nets.every((n) => n.testnet) : true;
  const fill = (key, value) => document.querySelectorAll(`[data-op="${key}"]`).forEach((e) => { if (value) e.textContent = value; });
  fill("name", op.name);
  fill("contact", op.contact);
  fill("networks", nets.map((n) => n.chainName).join(" and "));
  if (testnet) document.getElementById("demoBanner")?.classList.remove("hidden");
})();
