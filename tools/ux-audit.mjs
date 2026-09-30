#!/usr/bin/env node
/**
 * TESS UX Audit — scan structure, tokens, emojis, typographie, touch targets.
 * Usage: node tools/ux-audit.mjs [--json] [--app mobile|web|control|all]
 */

import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const root = join(import.meta.dirname, "..");

const APPS = {
  mobile: {
    label: "tess-mobile",
    dir: "apps/tess-mobile/src",
    tokens: ["apps/tess-mobile/src/theme/tokens.ts", "ui/tokens.native.ts"],
    expected: [
      "components/TessSheet.tsx",
      "components/ChatBubble.tsx",
      "components/StreamingText.tsx",
      "components/MissionTimeline.tsx",
      "screens/ChatScreen.tsx",
      "screens/MissionsPanel.tsx",
    ],
    extensions: [".tsx", ".ts"],
  },
  web: {
    label: "tess-web",
    dir: "apps/tess-web/src",
    tokens: ["ui/tokens.ts", "apps/tess-web/src/app/globals.css"],
    expected: [
      "components/TessSheet.tsx",
      "components/ChatView.tsx",
      "components/StreamingIndicator.tsx",
      "components/MissionViewer.tsx",
      "app/globals.css",
    ],
    extensions: [".tsx", ".ts", ".css"],
  },
  control: {
    label: "tess-control",
    dir: "apps/tess-control/src",
    tokens: ["ui/tokens.ts"],
    expected: [
      "main.tsx",
      "features/monitoring/components/ControlCenter.tsx",
      "features/monitoring/components/EventWall.tsx",
      "components/MissionTable.tsx",
    ],
    extensions: [".tsx", ".ts", ".css"],
  },
};

const TOKEN_HEX = new Set([
  "#0a0a0c",
  "#12121a",
  "#5b8def",
  "#6f9cf5",
  "#e85d5d",
  "#e89a5d",
  "#d4a24c",
  "#4caf82",
  "#ffffff",
  "#fff",
]);

const EMOJI_RE =
  /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}\u{1FA00}-\u{1FAFF}]/u;

const FONT_SIZE_RE =
  /fontSize:\s*(?:"(\d+)px"|'(\d+)px'|(\d+))|font-size:\s*(\d+)px/g;

const SKIP_DIRS = new Set(["node_modules", ".next", "dist", "build", ".expo"]);

const args = process.argv.slice(2);
const jsonOut = args.includes("--json");
const appArg = args.find((a) => a.startsWith("--app="))?.split("=")[1] ?? "all";

function walk(dir, extensions, files = []) {
  if (!existsSync(dir)) return files;
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (SKIP_DIRS.has(entry)) continue;
    const st = statSync(full);
    if (st.isDirectory()) walk(full, extensions, files);
    else if (extensions.some((ext) => entry.endsWith(ext))) files.push(full);
  }
  return files;
}

function isTokenFile(relPath) {
  return (
    relPath.includes("tokens.ts") ||
    relPath.includes("tokens.native.ts") ||
    relPath.endsWith("globals.css")
  );
}

function auditApp(key, config) {
  const appRoot = join(root, config.dir);
  const report = {
    app: key,
    label: config.label,
    structure: { ok: [], missing: [] },
    tokens: { hardcoded: [], usesSharedPackage: false },
    emojis: [],
    typography: { tooSmall: [], tooLarge: [] },
    touchTargets: [],
    imports: { tessUi: 0, localTokens: 0 },
    scoreHints: {},
  };

  for (const rel of config.expected) {
    const path = join(appRoot, rel);
    if (existsSync(path)) report.structure.ok.push(rel);
    else report.structure.missing.push(rel);
  }

  const files = walk(appRoot, config.extensions);
  for (const file of files) {
    const rel = relative(root, file).replace(/\\/g, "/");
    const content = readFileSync(file, "utf8");
    const lines = content.split("\n");

    if (content.includes("@tess/ui")) report.imports.tessUi++;
    if (content.includes("theme/tokens") || content.includes("../theme/tokens"))
      report.imports.localTokens++;

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      const lineNo = i + 1;

      if (EMOJI_RE.test(line)) {
        report.emojis.push({ file: rel, line: lineNo, snippet: line.trim().slice(0, 80) });
      }

      if (!isTokenFile(rel)) {
        for (const hex of TOKEN_HEX) {
          const re = new RegExp(hex.replace("#", "#"), "gi");
          if (re.test(line) && !line.includes("tokens")) {
            report.tokens.hardcoded.push({ file: rel, line: lineNo, value: hex });
          }
        }
      }

      let m;
      FONT_SIZE_RE.lastIndex = 0;
      while ((m = FONT_SIZE_RE.exec(line)) !== null) {
        const px = Number(m[1] ?? m[2] ?? m[3] ?? m[4]);
        if (px < 10) report.typography.tooSmall.push({ file: rel, line: lineNo, px });
        if (px > 18) report.typography.tooLarge.push({ file: rel, line: lineNo, px });
      }

      if (
        (key === "mobile" || key === "web") &&
        /(?:width|height|minWidth|minHeight|size):\s*(?:\{\s*)?(\d+)/.test(line)
      ) {
        const sizeMatch = line.match(/(?:width|height|minWidth|minHeight|size):\s*(?:\{\s*)?(\d+)/);
        if (sizeMatch) {
          const n = Number(sizeMatch[1]);
          if (n > 0 && n < 44 && /IconButton|Touchable|btn-icon|touch-target/i.test(content)) {
            if (/IconButton|TouchableOpacity|tess-btn-icon/.test(line)) {
              report.touchTargets.push({ file: rel, line: lineNo, px: n });
            }
          }
        }
      }
    }
  }

  report.tokens.usesSharedPackage = report.imports.tessUi > 0;

  const structureScore = Math.round(
    (report.structure.ok.length / config.expected.length) * 100,
  );
  const tokenPenalty = Math.min(30, report.tokens.hardcoded.length * 3);
  const emojiPenalty = report.emojis.length * 10;
  const typoPenalty =
    Math.min(20, report.typography.tooSmall.length * 2 + report.typography.tooLarge.length * 5);
  const touchPenalty = Math.min(15, report.touchTargets.length * 3);

  report.scoreHints.automated = Math.max(
    0,
    structureScore - tokenPenalty - emojiPenalty - typoPenalty - touchPenalty,
  );

  return report;
}

function summarize(reports) {
  return {
    generatedAt: new Date().toISOString(),
    apps: reports,
    totals: {
      hardcodedColors: reports.reduce((n, r) => n + r.tokens.hardcoded.length, 0),
      emojis: reports.reduce((n, r) => n + r.emojis.length, 0),
      fontsTooSmall: reports.reduce((n, r) => n + r.typography.tooSmall.length, 0),
      fontsTooLarge: reports.reduce((n, r) => n + r.typography.tooLarge.length, 0),
      touchIssues: reports.reduce((n, r) => n + r.touchTargets.length, 0),
      missingComponents: reports.reduce((n, r) => n + r.structure.missing.length, 0),
    },
  };
}

const selected = appArg === "all" ? Object.keys(APPS) : [appArg];
const reports = selected.filter((k) => APPS[k]).map((k) => auditApp(k, APPS[k]));
const output = summarize(reports);

if (jsonOut) {
  console.log(JSON.stringify(output, null, 2));
} else {
  console.log("TESS UX Audit\n");
  for (const r of reports) {
    console.log(`── ${r.label} (${r.app}) ──`);
    console.log(`  Structure: ${r.structure.ok.length}/${r.structure.ok.length + r.structure.missing.length} fichiers clés`);
    if (r.structure.missing.length) console.log(`    Manquants: ${r.structure.missing.join(", ")}`);
    console.log(`  Couleurs hardcodées: ${r.tokens.hardcoded.length}`);
    console.log(`  Emojis: ${r.emojis.length}`);
    console.log(`  Typo <10px: ${r.typography.tooSmall.length} | >18px: ${r.typography.tooLarge.length}`);
    console.log(`  Touch targets suspects: ${r.touchTargets.length}`);
    console.log(`  Score auto (indicatif): ${r.scoreHints.automated}/100\n`);
  }
  console.log("Totaux:", output.totals);
}

const hasCritical = reports.some((r) => r.structure.missing.length > 0);
process.exit(hasCritical ? 1 : 0);
