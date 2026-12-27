const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const desktopRoot = path.resolve(__dirname, "..");
const packageConfig = JSON.parse(
  readFileSync(path.join(desktopRoot, "package.json"), "utf8"),
);
const packagingConfig = readFileSync(path.join(desktopRoot, "pyproject.toml"), "utf8");
const thirdPartyNotices = readFileSync(
  path.resolve(desktopRoot, "../../THIRD_PARTY_NOTICES.md"),
  "utf8",
);
const projectLicense = readFileSync(path.resolve(desktopRoot, "../../LICENSE"));
const appstream = readFileSync(
  path.join(desktopRoot, "assets/com.averqel.kinesis.metainfo.xml"),
  "utf8",
);
const installerScript = readFileSync(
  path.join(desktopRoot, "assets/installer.nsi"),
  "utf8",
);
const packagingWorkflow = readFileSync(
  path.resolve(desktopRoot, "../../.github/workflows/desktop-release.yml"),
  "utf8",
);
const frontendBrandRoot = path.resolve(
  desktopRoot,
  "..",
  "..",
  "frontend",
  "public",
  "brand",
);

function readPngDimensions(buffer) {
  assert.equal(buffer.subarray(0, 8).toString("hex"), "89504e470d0a1a0a");
  return {
    width: buffer.readUInt32BE(16),
    height: buffer.readUInt32BE(20),
  };
}

test("uses the AverQel Kinesis product identity in desktop installers", () => {
  assert.equal(packageConfig.name, "averqel-kinesis-desktop");
  assert.equal(packageConfig.build.appId, "com.averqel.kinesis");
  assert.equal(packageConfig.build.productName, "AverQel Kinesis");
  assert.equal(packageConfig.build.linux.desktop.entry.Name, "AverQel Kinesis");
  assert.ok(
    packageConfig.build.deb.fpm.includes(
      "assets/com.averqel.kinesis.metainfo.xml=/usr/share/metainfo/com.averqel.kinesis.metainfo.xml",
    ),
  );
  assert.ok(packageConfig.build.deb.depends.includes("xdotool"));
  assert.ok(packageConfig.build.deb.depends.includes("scrot"));
  assert.ok(packageConfig.build.rpm.depends.includes("xdotool"));
  assert.ok(packageConfig.build.rpm.depends.includes("scrot"));
});

test("uses readable ASCII installer text and matching AppStream identity", () => {
  const { synopsis, description } = packageConfig.build.linux;
  assert.doesNotMatch(synopsis, /[^\x00-\x7f]/);
  assert.doesNotMatch(description, /[^\x00-\x7f]/);
  assert.match(appstream, /<id>com\.averqel\.kinesis<\/id>/);
  assert.match(appstream, /<name>AverQel Kinesis<\/name>/);
  assert.match(appstream, /<project_license>Apache-2\.0<\/project_license>/);
  assert.match(
    appstream,
    /<launchable type="desktop-id">AverQel Kinesis\.desktop<\/launchable>/,
  );
  assert.match(
    packagingConfig,
    /spec-file = "\.\.\/\.\.\/backend\/averqel-backend\.spec"/,
  );
  assert.equal(
    (packagingConfig.match(/"redis>=5\.0\.0"/g) || []).length,
    1,
    "pyproject.toml must not declare duplicate redis dependencies",
  );
  assert.doesNotMatch(
    packagingConfig,
    /"torch"|"transformers"|"sentence_transformers"|"huggingface_hub"/,
  );
});

test("keeps NSIS syntax valid and builds without code-signing certificates", () => {
  assert.match(installerScript, /^SetCompress auto$/m);
  assert.doesNotMatch(installerScript, /^SetCompress \/auto$/m);
  assert.match(
    packagingWorkflow,
    /CSC_IDENTITY_AUTO_DISCOVERY: 'false'/,
  );
  assert.doesNotMatch(packagingWorkflow, /CSC_LINK|WINDOWS_CSC|signtool/);
});

test("packages the local backend and defines all native architecture builds", () => {
  assert.ok(
    packageConfig.build.extraResources.some(
      (resource) =>
        resource.from === "../../backend/dist/averqel-backend" &&
        resource.to === "backend-runtime/averqel-backend",
    ),
  );
  assert.ok(
    !packageConfig.build.extraResources.some(
      (resource) =>
        resource.from === "../../backend/build/playwright-browsers" ||
        resource.to === "playwright-browsers",
    ),
  );
  assert.doesNotMatch(packagingConfig, /playwright-browsers/);
  assert.ok(
    packageConfig.build.extraResources.some(
      (resource) =>
        resource.from === "../../THIRD_PARTY_NOTICES.md" &&
        resource.to === "THIRD_PARTY_NOTICES.md",
    ),
  );
  for (const name of ["LICENSE", "NOTICE"]) {
    assert.ok(
      packageConfig.build.extraResources.some(
        (resource) => resource.from === `../../${name}` && resource.to === name,
      ),
      `packages the project ${name}`,
    );
  }
  assert.match(
    thirdPartyNotices,
    /^# Third-Party Notices and Open-Source Attributions/m,
  );
  for (const script of [
    "build:linux:x64",
    "build:linux:arm64",
    "build:windows:x64",
    "build:windows:arm64",
  ]) {
    assert.match(packageConfig.scripts[script], /build:backend/);
    assert.match(packageConfig.scripts[script], /prepare:brand-assets/);
  }
  assert.ok(
    packageConfig.scripts["build:linux:x64"].includes("deb rpm AppImage"),
  );
});

test("ships the AntiAtom mark in every desktop icon format", () => {
  const iconPng = readFileSync(path.join(desktopRoot, "assets/icon.png"));
  const iconIco = readFileSync(path.join(desktopRoot, "assets/icon.ico"));
  const iconIcns = readFileSync(path.join(desktopRoot, "assets/icon.icns"));
  const dimensions = readPngDimensions(iconPng);

  assert.deepEqual(dimensions, { width: 512, height: 512 });
  assert.equal(iconIco.subarray(0, 4).toString("hex"), "00000100");
  assert.equal(iconIco.readUInt16LE(4), 6);
  assert.equal(iconIcns.subarray(0, 4).toString("ascii"), "icns");
  assert.equal(iconIcns.readUInt32BE(4), iconIcns.length);
  const icnsSizes = new Set();
  for (let offset = 8; offset < iconIcns.length; ) {
    const chunkType = iconIcns.subarray(offset, offset + 4).toString("ascii");
    const chunkSize = iconIcns.readUInt32BE(offset + 4);
    assert.ok(chunkSize >= 8);
    assert.ok(offset + chunkSize <= iconIcns.length);
    icnsSizes.add(chunkType);
    offset += chunkSize;
  }
  assert.deepEqual(
    [...icnsSizes],
    ["icp4", "icp5", "icp6", "ic07", "ic08", "ic09", "ic10"],
  );
  assert.match(
    readFileSync(path.join(desktopRoot, "electron/main.cjs"), "utf8"),
    /icon: path\.join\(__dirname, "\.\.\/assets\/icon\.png"\)/,
  );
});

test("stages the canonical AntiAtom SVG brand source in the desktop package", () => {
  assert.equal(
    packageConfig.scripts["prepare:brand-assets"],
    "node scripts/prepare-brand-assets.mjs",
  );
  for (const fileName of ["AverQel_Text.svg", "AntiAtom_Icon.svg"]) {
    assert.deepEqual(
      readFileSync(path.join(desktopRoot, "assets", "brand", fileName)),
      readFileSync(path.join(frontendBrandRoot, fileName)),
      `${fileName} must be copied from the canonical frontend brand source`,
    );
  }
});

test("stages the canonical Apache license for the Windows installer", () => {
  assert.deepEqual(
    readFileSync(path.join(desktopRoot, "assets/LICENSE")),
    projectLicense,
  );
});
