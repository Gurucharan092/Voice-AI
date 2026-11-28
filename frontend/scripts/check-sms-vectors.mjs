// Checks the TypeScript SMS encoder against shared/sms_vectors.json (the Python encoder is checked
// against the same file in backend/tests/test_sms.py), so the two encoders can never drift apart.
// Run: npm run test:sms
import { build } from 'esbuild';
import { readFileSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const out = await build({
  entryPoints: [join(here, '..', 'src', 'lib', 'sms.ts')],
  bundle: true,
  format: 'esm',
  platform: 'neutral',
  write: false,
});
const tmp = join(mkdtempSync(join(tmpdir(), 'gh-sms-')), 'sms.mjs');
writeFileSync(tmp, out.outputFiles[0].text);
const { encodeSmsPacket } = await import(pathToFileURL(tmp).href);

const vectors = JSON.parse(readFileSync(join(here, '..', '..', 'shared', 'sms_vectors.json'), 'utf8'));
let failed = 0;
for (const v of vectors) {
  const got = encodeSmsPacket(v.atmist, v.esi, v.case_id);
  if (got !== v.packet) {
    failed += 1;
    console.error(`FAIL ${v.name}\n  expected ${v.packet}\n  got      ${got}`);
  } else {
    console.log(`ok   ${v.name}  (${got.length} chars)`);
  }
}
if (failed) {
  console.error(`${failed} of ${vectors.length} SMS vectors failed`);
  process.exit(1);
}
console.log(`All ${vectors.length} SMS vectors match the Python encoder.`);
