import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";
import ts from "typescript";

const source = readFileSync(new URL("../components/ads/AdConfiguration.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const envKeys = Object.keys(process.env).filter((key) => key.startsWith("NEXT_PUBLIC_ADS") || key.startsWith("NEXT_PUBLIC_AD_PROVIDER") || key.startsWith("NEXT_PUBLIC_AD_SLOT_") || key.startsWith("NEXT_PUBLIC_AD_PLACEMENT_"));

function withConfig(values, check) {
  const original = new Map(envKeys.map((key) => [key, process.env[key]]));
  for (const key of envKeys) delete process.env[key];
  Object.assign(process.env, values);
  try {
    const exports = {};
    vm.runInNewContext(compiled, { exports, process }, { filename: "AdConfiguration.ts" });
    check(exports);
  } finally {
    for (const key of Object.keys(process.env)) {
      if ((key.startsWith("NEXT_PUBLIC_ADS") || key.startsWith("NEXT_PUBLIC_AD_PROVIDER") || key.startsWith("NEXT_PUBLIC_AD_SLOT_") || key.startsWith("NEXT_PUBLIC_AD_PLACEMENT_")) && !original.has(key)) delete process.env[key];
    }
    for (const [key, value] of original) if (value === undefined) delete process.env[key]; else process.env[key] = value;
  }
}

test("ads are globally disabled by default", () => {
  withConfig({}, ({ adConfiguration }) => {
    assert.equal(adConfiguration.enabled, false);
    assert.equal(adConfiguration.client, "");
  });
});

test("publisher and unit IDs are validated and placement rules are exact", () => {
  withConfig({ NEXT_PUBLIC_ADS_ENABLED: "true", NEXT_PUBLIC_ADSENSE_CLIENT: "ca-pub-123", NEXT_PUBLIC_AD_SLOT_DOCUMENTATION: "not-a-slot" }, ({ adConfiguration, isPlacementAllowed }) => {
    assert.equal(adConfiguration.enabled, true);
    assert.equal(adConfiguration.client, "");
    assert.equal(adConfiguration.placement("documentation").slot, "");
    assert.equal(isPlacementAllowed("documentation", "/docs/specification"), true);
    assert.equal(isPlacementAllowed("documentation", "/document-converter"), false);
  });
});

test("a valid configured content slot is allowed on its page and excluded elsewhere", () => {
  withConfig({ NEXT_PUBLIC_ADS_ENABLED: "true", NEXT_PUBLIC_ADSENSE_CLIENT: "ca-pub-1234567890123456", NEXT_PUBLIC_AD_SLOT_DOCUMENTATION: "1234567890" }, ({ adConfiguration, isPlacementAllowed }) => {
    assert.equal(adConfiguration.client, "ca-pub-1234567890123456");
    assert.equal(adConfiguration.placement("documentation").slot, "1234567890");
    assert.equal(adConfiguration.placement("documentation").enabled, true);
    assert.equal(isPlacementAllowed("documentation", "/docs"), true);
    assert.equal(isPlacementAllowed("educational-content", "/format-explorer"), true);
    assert.equal(isPlacementAllowed("educational-content", "/formats/pdf"), true);
    assert.equal(isPlacementAllowed("educational-content", "/learn/how-document-chunking-works"), true);
    for (const route of ["/convert", "/document-converter", "/workspace", "/preview", "/download", "/compare/files"]) {
      assert.equal(isPlacementAllowed("documentation", route), false, `${route} must be excluded`);
    }
  });
});

test("global and placement switches can disable otherwise valid inventory", () => {
  withConfig({ NEXT_PUBLIC_ADS_ENABLED: "false", NEXT_PUBLIC_AD_SLOT_DOCUMENTATION: "1234", NEXT_PUBLIC_AD_PLACEMENT_DOCUMENTATION: "false" }, ({ adConfiguration }) => {
    assert.equal(adConfiguration.enabled, false);
    assert.equal(adConfiguration.placement("documentation").enabled, false);
  });
});
