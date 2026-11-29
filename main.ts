// Entry for the make.fun bounty "Nine seconds before the deadline".
//
// The post is the entry: this program only hands the house the post's address.
// It reads POST.json from the repository root and writes the same bytes to
// <MAKEFUN_OUTPUT_DIR>/POST.json (default /output), which is where the gate
// looks. Outside the grader's container, MAKEFUN_BOT_DIR and
// MAKEFUN_OUTPUT_DIR stand in for /bot and /output:
//
//   mkdir -p out && MAKEFUN_BOT_DIR=. MAKEFUN_OUTPUT_DIR=out node main.ts
//
// Node 22 runs this TypeScript directly (22.18+ without a flag).

import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const botDir = resolve(process.env.MAKEFUN_BOT_DIR ?? '/bot');
const outputDir = resolve(process.env.MAKEFUN_OUTPUT_DIR ?? '/output');
const source = join(botDir, 'POST.json');
const target = join(outputDir, 'POST.json');

function fail(message: string): never {
  console.error(`post hand-off failed: ${message}`);
  process.exit(1);
}

let raw: Buffer;
try {
  raw = readFileSync(source);
} catch (error) {
  fail(`cannot read ${source}: ${(error as Error).message}`);
}

let post: unknown;
try {
  post = JSON.parse(raw.toString('utf8'));
} catch (error) {
  fail(`POST.json is not JSON: ${(error as Error).message}`);
}

if (typeof post !== 'object' || post === null || Array.isArray(post)) {
  fail('POST.json must hold a JSON object');
}
if (typeof (post as { url?: unknown }).url !== 'string') {
  fail('POST.json must hold a string url');
}

// Write beside the target first so the gate never reads a half-written file.
mkdirSync(outputDir, { recursive: true });
const staged = `${target}.${process.pid}.tmp`;
writeFileSync(staged, raw);
renameSync(staged, target);

const url = (post as { url: string }).url;
console.log(`POST.json -> ${target} (${raw.byteLength} bytes)`);
console.log(`post: ${url}`);
