/**
 * Reusable Centavo brand logo mark (functional component, no classes).
 */

import { createEl } from "../utils/DomHelpers.js";

const SVG_NS = "http://www.w3.org/2000/svg";

function createSvgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  Object.entries(attrs).forEach(([key, value]) => {
    node.setAttribute(key, String(value));
  });
  return node;
}

export function BrandLogo({ small = false } = {}) {
  const svg = createSvgEl("svg", { viewBox: "0 0 36 36", fill: "none" });
  svg.appendChild(
    createSvgEl("circle", {
      cx: 18,
      cy: 18,
      r: 16,
      stroke: "currentColor",
      "stroke-width": 2.5,
    })
  );
  svg.appendChild(
    createSvgEl("path", {
      d: "M22.5 13.5C21.3 12 19.6 11.2 17.7 11.2C14.2 11.2 11.8 13.9 11.8 18C11.8 22.1 14.2 24.8 17.7 24.8C19.6 24.8 21.3 24 22.5 22.5",
      stroke: "currentColor",
      "stroke-width": 2.6,
      "stroke-linecap": "round",
    })
  );
  svg.appendChild(
    createSvgEl("line", {
      x1: 18,
      y1: 8.5,
      x2: 18,
      y2: 27.5,
      stroke: "currentColor",
      "stroke-width": 2,
      "stroke-linecap": "round",
      opacity: 0.7,
    })
  );

  return createEl(
    "div",
    { className: small ? "logo-mark small" : "logo-mark", "aria-hidden": "true" },
    svg
  );
}
