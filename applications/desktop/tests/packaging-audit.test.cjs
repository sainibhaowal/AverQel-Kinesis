const assert = require("node:assert/strict");
const { mkdtempSync, mkdirSync, writeFileSync } = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { readFileSync } = require("node:fs");

test("desktop backend bundle audit rejects model weights", async () => {
  const { auditBackendBundle, bundledModelWeights } = await import(
    "../scripts/audit-backend-bundle.mjs"
  );
  const root = mkdtempSync(path.join(os.tmpdir(), "averqel-bundle-audit-"));
  mkdirSync(path.join(root, "_internal"), { recursive: true });
  const model = path.join(root, "_internal", "model.safetensors");
  writeFileSync(model, "not a real model");

  assert.deepEqual(bundledModelWeights(root), [model]);
  assert.throws(() => auditBackendBundle(root), /model weights/);
});

test("desktop backend bundle audit allows runtime test fixtures", async () => {
  const { auditBackendBundle, bundledModelWeights } = await import(
    "../scripts/audit-backend-bundle.mjs"
  );
  const root = mkdtempSync(path.join(os.tmpdir(), "averqel-bundle-audit-"));
  const fixture = path.join(root, "_internal", "onnxruntime", "datasets");
  mkdirSync(fixture, { recursive: true });
  writeFileSync(path.join(fixture, "logreg_iris.onnx"), "fixture");

  assert.deepEqual(bundledModelWeights(root), []);
  assert.doesNotThrow(() => auditBackendBundle(root));
});

test("desktop package scripts cover supported platform and architecture formats", () => {
  const packageJson = JSON.parse(
    readFileSync(path.join(__dirname, "../package.json"), "utf8"),
  );
  const scripts = packageJson.scripts;
  for (const target of [
    "build:linux:x64",
    "build:linux:arm64",
    "build:windows:x64",
    "build:windows:arm64",
  ]) {
    assert.ok(scripts[target], `missing build script ${target}`);
    assert.match(scripts[target], /build:backend/);
    assert.match(scripts[target], /prepare:frontend/);
    assert.match(scripts[target], /prepare:brand-assets/);
  }
  assert.deepEqual(packageJson.build.linux.target, ["deb", "rpm", "AppImage"]);
  assert.deepEqual(packageJson.build.win.target, ["nsis"]);
  assert.equal(packageJson.build.mac, undefined);
  assert.equal(scripts["build:mac:x64"], undefined);
  assert.equal(scripts["build:mac:arm64"], undefined);
});
