#!/usr/bin/env node
/* Prove the JavaScript cap check conforms to SPEC.md section 6h.
 *
 * The chain verifier is lifted out of the shipped page, exactly as tests/conformance.js does, and
 * handed to impl/js/capcheck.js. So the cap check is exercised with the SAME canonical form the
 * page uses, and this file carries no second copy of it.
 *
 * Run: node tests/cap_conformance.js
 */
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const V = JSON.parse(fs.readFileSync(path.join(__dirname, 'cap_vectors.json'), 'utf8'));
const { checkCap } = require(path.join(__dirname, '..', 'impl', 'js', 'capcheck.js'));

const PAGE = fs.readFileSync(path.join(__dirname, '..', 'step-3-verify', 'verifier.html'), 'utf8');
function fromPage(start, end) {
  const a = PAGE.indexOf(start);
  if (a < 0) throw new Error('verifier.html no longer contains: ' + start);
  const b = PAGE.indexOf(end, a);
  if (b < 0) throw new Error('could not find the end of: ' + start);
  return PAGE.slice(a, b + end.length);
}
const { stableStringify } = new Function(
  fromPage('function escapeNonAscii', "+'}'; }") + '; return { escapeNonAscii, stableStringify };')();
const sha256 = s => crypto.createHash('sha256').update(s, 'utf8').digest('hex');
function verify(receipts) {
  let prev = 'GENESIS';
  receipts.forEach((r, i) => {
    if (r.prev !== prev) throw { at: r.n };
    const body = {}; for (const k in r) if (k !== 'seal') body[k] = r[k];
    if (sha256(stableStringify(body) + prev) !== r.seal) throw { at: r.n };
    prev = r.seal;
  });
  return 0;
}
// the page's verify returns the failing position; wrap the throw above into that shape
const verifyPos = receipts => { try { return verify(receipts); } catch (e) { return e && e.at !== undefined ? e.at : -1; } };

const fails = [];
console.log('cap check ' + V.profile + ' - JavaScript conformance');
for (const c of V.cases) {
  const got = checkCap(c.receipts, verifyPos);
  const ok = got.state === c.verdict && (c.entry === undefined || got.entry === c.entry);
  if (!ok) fails.push(c.name + ': want ' + c.verdict + (c.entry ? ' at ' + c.entry : '')
    + ', got ' + got.state + (got.entry ? ' at ' + got.entry : ''));
  console.log('  ' + (ok ? 'PASS' : 'FAIL') + ' ' + c.name);
}
console.log();
if (fails.length) {
  console.log('NOT CONFORMANT - ' + fails.length + ' failure(s):');
  fails.forEach(f => console.log('  - ' + f));
  process.exit(1);
}
console.log('CONFORMANT: ' + V.cases.length + '/' + V.cases.length + ' cases');
