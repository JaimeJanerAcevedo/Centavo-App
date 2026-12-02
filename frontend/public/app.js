/**
 * Centavo Frontend SPA entry point.
 */

import { mountApp } from "./components/App.js";

const root = document.getElementById("root");
if (root) {
  mountApp(root);
}
