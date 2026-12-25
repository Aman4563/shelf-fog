import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { defineConfig, type Plugin } from "vite";

import { findings } from "./findings.ts"; // the ending lets Node read it as it is

const WEB = import.meta.dirname;
const ROOT = join(WEB, "..");
const CODE = "https://github.com/Aman4563/shelf-fog/blob/main";
const bundled = (file: string) => readFileSync(join(WEB, "bundle", file));

/** The browser refuses a data file that has changed since the page was built. */
const integrity = (file: string) =>
  JSON.stringify(`sha256-${createHash("sha256").update(bundled(file)).digest("base64")}`);

const safe = (text: string) =>
  text.replace(/[&<>"]/g, (sign) => `&#${sign.charCodeAt(0)};`);
const link = (address: string, text: string) => `<a href="${safe(address)}">${safe(text)}</a>`;

/** Text that is read from files and never typed: published results, and where the sales come from. */
function fromFiles(): Plugin {
  return {
    name: "text-from-files",
    transformIndexHtml(html) {
      const results = findings(ROOT)
        .map(
          (one) =>
            `<div><h3>${safe(one.question)}</h3><p>${safe(one.answer)} ` +
            `${link(`${CODE}/${one.link}`, "The rule and the whole result")}</p></div>`,
        )
        .join("\n");
      const [shop, study] = ["shop.json", "study.json"].map(
        (file) => JSON.parse(bundled(file).toString()).about,
      );
      const { source, credit, files, licence, licenceLink } = shop;
      const changes = `${shop.changes} ${study.changes}`;
      const credits =
        `<p>${safe(source)}, under ${link(licenceLink, licence)}. ${safe(changes)}</p>` +
        `<p>${safe(credit)} ${link(files, "The files")}.</p>`;
      const parts: [string, string][] = [
        ["<!-- findings -->", results],
        ["<!-- source -->", credits],
      ];
      for (const [place, text] of parts) {
        if (!html.includes(place)) throw new Error(`index.html has no place for ${place}`);
        html = html.replace(place, () => text);
      }
      return html;
    },
  };
}

export default defineConfig({
  root: WEB,
  base: "./", // the page works in any folder of any site
  define: {
    SHOP_INTEGRITY: integrity("shop.json"),
    DEMAND_INTEGRITY: integrity("demand.json"),
    STUDY_INTEGRITY: integrity("study.json"),
  },
  plugins: [fromFiles()],
  worker: { format: "es" },
  build: {
    assetsInlineLimit: 0, // the data stays in files of its own
    modulePreload: { polyfill: false },
  },
});
