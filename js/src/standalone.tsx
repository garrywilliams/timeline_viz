/**
 * A self-contained promtest viewer: React, ReactDOM and <PromtestTimeline> in
 * one script, for the pages `timelineviz --promtest --format html` writes.
 *
 * It reads the models from `<script type="application/json" id="tlv-promtest-data">`
 * and draws each into `#tlv-promtest`.
 */
import { createRoot } from "react-dom/client";
import type { PromtestModel } from "./promtest";
import { PromtestTimeline } from "./react/PromtestTimeline";

export function mount(doc: Document = document): number {
  const data = doc.getElementById("tlv-promtest-data");
  const root = doc.getElementById("tlv-promtest");
  if (!data || !root) return 0;
  const models = JSON.parse(data.textContent || "[]") as PromtestModel[];
  for (const model of models) {
    const section = doc.createElement("section");
    section.className = "tlv-group";
    root.appendChild(section);
    createRoot(section).render(<PromtestTimeline model={model} />);
  }
  return models.length;
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => mount());
  else mount();
}
