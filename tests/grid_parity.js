// Runs the browser grid engine on a grid JSON and prints the result as JSON.
// Usage: node tests/grid_parity.js <catalogs.json> <grid.json>
const fs = require("fs");
const path = require("path");
const engine = require(path.join(__dirname, "..", "site", "grid-engine.js"));
const [catalogsPath, gridPath] = process.argv.slice(2);
engine.configure(JSON.parse(fs.readFileSync(catalogsPath, "utf8")));
process.stdout.write(JSON.stringify(engine.compute(JSON.parse(fs.readFileSync(gridPath, "utf8")))));
