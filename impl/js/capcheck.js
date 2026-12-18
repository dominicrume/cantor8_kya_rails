/* SPEC.md section 6h: did the accepted spending stay inside the policy sealed as entry one?
 *
 * checkCap(receipts, verify) -> { state, entry, detail }
 *   state  WITHIN THE CAP | VIOLATION | CANNOT CHECK
 *   entry  the 1-based place of the first entry that breaks the policy (VIOLATION only), else 0
 *   verify the caller's own chain verifier: verify(receipts) returns 0 when the chain holds, else
 *          the failing position. It is passed in so that this file never carries a second copy of
 *          the canonical form, which is the one thing that must exist exactly once per page.
 *
 * It proves the LOG agrees with the policy. It does not prove money moved. Where this file and a
 * vector in tests/cap_vectors.json disagree, the vector wins. Never throws.
 */
(function (root) {
  'use strict';
  var WITHIN = 'WITHIN THE CAP', VIOLATION = 'VIOLATION', CANNOT = 'CANNOT CHECK';
  var MAX_NUMBER = 64;
  var AMOUNT = /^-?[0-9]+(\.[0-9]+)?$/;
  var CAP = /^cap=([0-9]+(?:\.[0-9]+)?) ([^ ]+)$/;
  var PERIOD = /^period=([0-9]{1,9})s$/;
  var TIME = /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z$/;
  var ASCII = /^[\x00-\x7f]*$/;

  // ---- numbers: whole units and a count of places, exact. 1.10 is {u: 110n, s: 2}.
  function dec(value) {
    if (typeof value !== 'string' || value.length > MAX_NUMBER || !AMOUNT.test(value)) return null;
    var dot = value.indexOf('.');
    var whole = dot < 0 ? value : value.slice(0, dot);
    var frac = dot < 0 ? '' : value.slice(dot + 1);
    return { u: BigInt(whole + frac), s: frac.length };
  }
  function align(a, b) {
    var scale = Math.max(a.s, b.s);
    return [a.u * (10n ** BigInt(scale - a.s)), b.u * (10n ** BigInt(scale - b.s)), scale];
  }
  function plus(a, b) { var x = align(a, b); return { u: x[0] + x[1], s: x[2] }; }
  function greater(a, b) { var x = align(a, b); return x[0] > x[1]; }
  function show(d) {
    var neg = d.u < 0n, digits = (neg ? -d.u : d.u).toString().padStart(d.s + 1, '0');
    var cut = digits.length - d.s;
    return (neg ? '-' : '') + digits.slice(0, cut) + (d.s ? '.' + digits.slice(cut) : '');
  }

  // ---- times: exactly YYYY-MM-DDTHH:MM:SSZ, a real date, 1970 or later.
  function epoch(value) {
    var m = typeof value === 'string' ? TIME.exec(value) : null;
    if (!m) return null;
    var f = m.slice(1).map(function (x) { return parseInt(x, 10); });
    if (f[0] < 1970) return null;
    var ms = Date.UTC(f[0], f[1] - 1, f[2], f[3], f[4], f[5]), d = new Date(ms);
    var same = d.getUTCFullYear() === f[0] && d.getUTCMonth() === f[1] - 1 && d.getUTCDate() === f[2]
      && d.getUTCHours() === f[3] && d.getUTCMinutes() === f[4] && d.getUTCSeconds() === f[5];
    return same ? ms / 1000 : null;
  }
  function formatTime(seconds) { return new Date(seconds * 1000).toISOString().slice(0, 19) + 'Z'; }

  // ---- the policy
  function extras(parts) {
    var period = null, expires = null;
    for (var i = 0; i < parts.length; i++) {
      var found = PERIOD.exec(parts[i]);
      if (found && period === null) period = parseInt(found[1], 10);
      else if (parts[i].indexOf('expires=') === 0 && expires === null) expires = parts[i].slice(8);
      else return null;
    }
    return [period || 0, expires || ''];
  }
  function allowOf(part) {
    if (part.indexOf('allow=[') !== 0 || part.charAt(part.length - 1) !== ']') return null;
    return new Set(part.slice(7, -1).split(','));
  }
  function parseRules(text) {
    if (!ASCII.test(text)) return null;
    var at = text.indexOf('; note='), head = at < 0 ? text : text.slice(0, at);
    var parts = head.split('; ');
    var money = CAP.exec(parts[0]);
    var cap = money ? dec(money[1]) : null;
    var allow = parts.length > 1 ? allowOf(parts[1]) : null;
    var more = extras(parts.slice(2));
    if (!money || !cap || !allow || !more) return null;
    return { cap: cap, currency: money[2], allow: allow, period: more[0], expires: more[1] };
  }
  function isObject(x) { return typeof x === 'object' && x !== null && !Array.isArray(x); }
  function rulesOf(receipts) {
    var first = receipts[0];
    if (!isObject(first) || first.outcome !== 'POLICY')
      return { why: 'entry 1 is not a policy, so there is nothing to check the spending against' };
    var rules = typeof first.rule === 'string' ? parseRules(first.rule) : null;
    return rules ? { rules: rules } : { why: 'the policy in entry 1 could not be read' };
  }

  // ---- replaying
  function roll(rules, run, now) {
    if (rules.period && now !== null && run.start !== null && now - run.start >= rules.period) {
      run.start = now;
      run.spent = { u: 0n, s: 0 };
    }
  }
  function fieldBreach(rules, r, value) {
    if (r.currency !== rules.currency) return 'the currency is not the policy\'s ' + rules.currency;
    if (value.u <= 0n) return 'the amount ' + show(value) + ' is not positive';
    if (typeof r.payee !== 'string' || !rules.allow.has(r.payee)) return 'the payee is not on the allow-list';
    return '';
  }
  function budgetBreach(rules, run, value, now) {
    if (rules.expires && now !== null && formatTime(now) >= rules.expires)
      return 'the mandate expired at ' + rules.expires;
    if (greater(plus(run.spent, value), rules.cap))
      return 'would exceed the cap: ' + show(run.spent) + ' + ' + show(value) + ' > ' + show(rules.cap) + ' ' + rules.currency;
    return '';
  }
  function breach(rules, run, r, now) {
    var value = dec(r.amount);
    if (value === null) return 'the amount is not a number';
    return fieldBreach(rules, r, value) || budgetBreach(rules, run, value, now);
  }
  function result(state, entry, detail) { return { state: state, entry: entry, detail: detail }; }
  function step(rules, run, place, r) {
    var now = epoch(r.at);
    if ((rules.period || rules.expires) && now === null)
      return result(CANNOT, 0, 'entry ' + place + ' has no readable time, and this policy needs one');
    if (r.outcome !== 'ACCEPTED' && r.outcome !== 'REFUSED')
      return result(CANNOT, 0, 'entry ' + place + ' has an outcome this check does not know how to count');
    roll(rules, run, now);
    if (r.outcome === 'REFUSED') return null;
    var why = breach(rules, run, r, now);
    if (why) return result(VIOLATION, place, 'entry ' + place + ': ' + why);
    run.spent = plus(run.spent, dec(r.amount));
    return null;
  }
  function replay(rules, receipts) {
    var run = { spent: { u: 0n, s: 0 }, start: epoch(receipts[0].at) };
    if (rules.period && run.start === null)
      return result(CANNOT, 0, 'entry 1 has no readable time, and this policy needs one');
    for (var i = 1; i < receipts.length; i++) {
      var verdict = step(rules, run, i + 1, receipts[i]);
      if (verdict) return verdict;
    }
    return result(WITHIN, 0, 'every accepted entry fits the policy in entry 1 (' + show(run.spent) + ' used of '
      + show(rules.cap) + ' ' + rules.currency + '). This shows the log agrees with the policy, not that money moved.');
  }

  function checkCap(receipts, verify) {
    try {
      if (!Array.isArray(receipts)) return result(CANNOT, 0, 'this is not a list of receipts');
      var where = verify(receipts);
      if (where !== 0) return result(CANNOT, 0, 'the chain does not verify (entry ' + where + '), so a cap cannot be checked against it');
      var found = rulesOf(receipts);
      return found.rules ? replay(found.rules, receipts) : result(CANNOT, 0, found.why);
    } catch (e) {
      return result(CANNOT, 0, 'the receipts could not be read');
    }
  }

  var api = { checkCap: checkCap, WITHIN_CAP: WITHIN, VIOLATION: VIOLATION, CANNOT_CHECK: CANNOT };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.KyaCapCheck = api;
})(typeof self !== 'undefined' ? self : this);
