(() => {
  const panel = document.getElementById("ai-explanation");
  const button = document.getElementById("explain-button");
  if (!panel || !button) return;
  const status = document.getElementById("explain-status");
  const result = document.getElementById("explain-result");
  const productId = panel.dataset.productId;

  function addText(parent, tag, text, className) {
    const node = document.createElement(tag);
    node.textContent = text == null ? "" : String(text);
    if (className) node.className = className;
    parent.appendChild(node);
    return node;
  }

  button.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = "Generating evidence-grounded explanation…";
    result.replaceChildren();
    try {
      const response = await fetch(`/api/products/${encodeURIComponent(productId)}/explain`, {
        method: "POST",
        headers: {"Accept": "application/json"}
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
      addText(result, "p", data.summary || "No summary returned.");
      addText(result, "p", `Result mode: ${data.status || "AI"}`, "pill");
      if (Array.isArray(data.key_drivers)) {
        const list = document.createElement("ul");
        data.key_drivers.forEach(driver => {
          const item = document.createElement("li");
          addText(item, "strong", `${driver.component_id}: ${driver.movement} · MYR ${driver.delta_myr}`);
          addText(item, "p", driver.explanation || "");
          if (driver.supplier_stated_reasons?.length) {
            const sources = document.createElement("ul");
            for (const reason of driver.supplier_stated_reasons) {
              const ref = reason.source_ref;
              if (!ref) continue;
              const location = [ref.file_path || ref.file, ref.sheet, ref.row && ("row " + ref.row)]
                .filter(Boolean).join(" / ");
              addText(sources, "li", reason.supplier + ": “" + reason.wording + "” (" + location + ")");
            }
            item.appendChild(sources);
          }
          list.appendChild(item);
        });
        result.appendChild(list);
      }
      if (Array.isArray(data.limitations) && data.limitations.length) {
        addText(result, "h3", "Limitations");
        const list = document.createElement("ul");
        data.limitations.forEach(text => addText(list, "li", text));
        result.appendChild(list);
      }
      status.textContent = "Explanation ready. Verify cited source records before making procurement decisions.";
    } catch (error) {
      status.textContent = `Could not generate explanation: ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
})();
