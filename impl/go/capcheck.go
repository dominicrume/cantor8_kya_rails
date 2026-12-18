package main

// SPEC.md section 6h: did the accepted spending stay inside the policy sealed as entry one?
//
// CheckCap proves the LOG agrees with the policy. It does not prove money moved. Where this file and
// a vector in tests/cap_vectors.json disagree, the vector wins. It never panics on a receipt it cannot
// read: that is an answer (CANNOT CHECK), not a crash.

import (
	"fmt"
	"math/big"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	WithinCap   = "WITHIN THE CAP"
	Violation   = "VIOLATION"
	CannotCheck = "CANNOT CHECK"
	maxNumber   = 64
	timeLayout  = "2006-01-02T15:04:05Z"
)

var (
	reAmount = regexp.MustCompile(`^-?[0-9]+(\.[0-9]+)?$`)
	reCap    = regexp.MustCompile(`^cap=([0-9]+(?:\.[0-9]+)?) ([^ ]+)$`)
	rePeriod = regexp.MustCompile(`^period=([0-9]{1,9})s$`)
	reTime   = regexp.MustCompile(`^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z$`)
)

// dec is a decimal as whole units and a count of places: 1.10 is {110, 2}. Exact.
type dec struct {
	u *big.Int
	s int
}

type rules struct {
	cap      dec
	currency string
	allow    map[string]bool
	period   int64
	expires  string
}

type run struct {
	spent    dec
	start    int64
	hasStart bool
}

func zero() dec { return dec{u: new(big.Int), s: 0} }

func parseDec(v interface{}) (dec, bool) {
	str, ok := v.(string)
	if !ok || len(str) > maxNumber || !reAmount.MatchString(str) {
		return dec{}, false
	}
	whole, frac := str, ""
	if i := strings.IndexByte(str, '.'); i >= 0 {
		whole, frac = str[:i], str[i+1:]
	}
	u, ok := new(big.Int).SetString(whole+frac, 10)
	if !ok {
		return dec{}, false
	}
	return dec{u: u, s: len(frac)}, true
}

func align(a, b dec) (*big.Int, *big.Int, int) {
	scale := a.s
	if b.s > scale {
		scale = b.s
	}
	lift := func(d dec) *big.Int {
		ten := new(big.Int).Exp(big.NewInt(10), big.NewInt(int64(scale-d.s)), nil)
		return new(big.Int).Mul(d.u, ten)
	}
	return lift(a), lift(b), scale
}

func plus(a, b dec) dec {
	x, y, scale := align(a, b)
	return dec{u: new(big.Int).Add(x, y), s: scale}
}

func greater(a, b dec) bool {
	x, y, _ := align(a, b)
	return x.Cmp(y) > 0
}

func show(d dec) string {
	neg := d.u.Sign() < 0
	digits := new(big.Int).Abs(d.u).String()
	for len(digits) < d.s+1 {
		digits = "0" + digits
	}
	cut := len(digits) - d.s
	out := digits[:cut]
	if d.s > 0 {
		out += "." + digits[cut:]
	}
	if neg {
		out = "-" + out
	}
	return out
}

// epoch reads exactly YYYY-MM-DDTHH:MM:SSZ, a real date, 1970 or later.
func epoch(v interface{}) (int64, bool) {
	str, ok := v.(string)
	if !ok {
		return 0, false
	}
	m := reTime.FindStringSubmatch(str)
	if m == nil {
		return 0, false
	}
	f := make([]int, 6)
	for i := range f {
		f[i], _ = strconv.Atoi(m[i+1])
	}
	if f[0] < 1970 {
		return 0, false
	}
	t := time.Date(f[0], time.Month(f[1]), f[2], f[3], f[4], f[5], 0, time.UTC)
	same := t.Year() == f[0] && int(t.Month()) == f[1] && t.Day() == f[2] &&
		t.Hour() == f[3] && t.Minute() == f[4] && t.Second() == f[5]
	if !same {
		return 0, false
	}
	return t.Unix(), true
}

func extras(parts []string) (int64, string, bool) {
	var period int64
	var expires string
	seenPeriod, seenExpires := false, false
	for _, part := range parts {
		if m := rePeriod.FindStringSubmatch(part); m != nil && !seenPeriod {
			period, _ = strconv.ParseInt(m[1], 10, 64)
			seenPeriod = true
		} else if strings.HasPrefix(part, "expires=") && !seenExpires {
			expires = part[len("expires="):]
			seenExpires = true
		} else {
			return 0, "", false
		}
	}
	return period, expires, true
}

func allowOf(part string) (map[string]bool, bool) {
	if !strings.HasPrefix(part, "allow=[") || !strings.HasSuffix(part, "]") || len(part) < len("allow=[]") {
		return nil, false
	}
	set := map[string]bool{}
	for _, p := range strings.Split(part[len("allow=["):len(part)-1], ",") {
		set[p] = true
	}
	return set, true
}

func parseRules(text string) (rules, bool) {
	if !isASCII(text) {
		return rules{}, false
	}
	head := text
	if i := strings.Index(text, "; note="); i >= 0 {
		head = text[:i]
	}
	parts := strings.Split(head, "; ")
	money := reCap.FindStringSubmatch(parts[0])
	if money == nil || len(parts) < 2 {
		return rules{}, false
	}
	capv, ok := parseDec(money[1])
	allow, ok2 := allowOf(parts[1])
	period, expires, ok3 := extras(parts[2:])
	if !ok || !ok2 || !ok3 {
		return rules{}, false
	}
	return rules{cap: capv, currency: money[2], allow: allow, period: period, expires: expires}, true
}

func (r *run) roll(rl rules, now int64, hasNow bool) {
	if rl.period > 0 && hasNow && r.hasStart && now-r.start >= rl.period {
		r.start = now
		r.spent = zero()
	}
}

func fieldBreach(rl rules, r map[string]interface{}, value dec) string {
	if cur, _ := r["currency"].(string); r["currency"] == nil || cur != rl.currency {
		return "the currency is not the policy's " + rl.currency
	}
	if value.u.Sign() <= 0 {
		return "the amount " + show(value) + " is not positive"
	}
	payee, isStr := r["payee"].(string)
	if !isStr || !rl.allow[payee] {
		return "the payee is not on the allow-list"
	}
	return ""
}

func budgetBreach(rl rules, rn *run, value dec, now int64, hasNow bool) string {
	if rl.expires != "" && hasNow && time.Unix(now, 0).UTC().Format(timeLayout) >= rl.expires {
		return "the mandate expired at " + rl.expires
	}
	if greater(plus(rn.spent, value), rl.cap) {
		return "would exceed the cap: " + show(rn.spent) + " + " + show(value) + " > " + show(rl.cap) + " " + rl.currency
	}
	return ""
}

func breach(rl rules, rn *run, r map[string]interface{}, now int64, hasNow bool) string {
	value, ok := parseDec(r["amount"])
	if !ok {
		return "the amount is not a number"
	}
	if why := fieldBreach(rl, r, value); why != "" {
		return why
	}
	return budgetBreach(rl, rn, value, now, hasNow)
}

// step handles one entry. state == "" means it is fine and the replay goes on.
func step(rl rules, rn *run, place int, r map[string]interface{}) (string, int, string) {
	now, hasNow := epoch(r["at"])
	if (rl.period > 0 || rl.expires != "") && !hasNow {
		return CannotCheck, 0, fmt.Sprintf("entry %d has no readable time, and this policy needs one", place)
	}
	outcome, _ := r["outcome"].(string)
	if outcome != "ACCEPTED" && outcome != "REFUSED" {
		return CannotCheck, 0, fmt.Sprintf("entry %d has an outcome this check does not know how to count", place)
	}
	rn.roll(rl, now, hasNow)
	if outcome == "REFUSED" {
		return "", 0, ""
	}
	if why := breach(rl, rn, r, now, hasNow); why != "" {
		return Violation, place, fmt.Sprintf("entry %d: %s", place, why)
	}
	value, _ := parseDec(r["amount"])
	rn.spent = plus(rn.spent, value)
	return "", 0, ""
}

func replay(rl rules, receipts []map[string]interface{}) (string, int, string) {
	start, hasStart := epoch(receipts[0]["at"])
	rn := &run{spent: zero(), start: start, hasStart: hasStart}
	if rl.period > 0 && !hasStart {
		return CannotCheck, 0, "entry 1 has no readable time, and this policy needs one"
	}
	for i := 1; i < len(receipts); i++ {
		if state, entry, detail := step(rl, rn, i+1, receipts[i]); state != "" {
			return state, entry, detail
		}
	}
	return WithinCap, 0, "every accepted entry fits the policy in entry 1 (" + show(rn.spent) + " used of " +
		show(rl.cap) + " " + rl.currency + "). This shows the log agrees with the policy, not that money moved."
}

// CheckCap returns (state, entry, detail). entry is the 1-based place of the first entry that
// breaks the policy when state is Violation, else 0.
func CheckCap(receipts []map[string]interface{}) (string, int, string) {
	if len(receipts) == 0 {
		return CannotCheck, 0, "there are no receipts"
	}
	if where, err := Verify(receipts); err != nil || where != 0 {
		return CannotCheck, 0, fmt.Sprintf("the chain does not verify (entry %d), so a cap cannot be checked against it", where)
	}
	first := receipts[0]
	if outcome, _ := first["outcome"].(string); outcome != "POLICY" {
		return CannotCheck, 0, "entry 1 is not a policy, so there is nothing to check the spending against"
	}
	text, isStr := first["rule"].(string)
	if !isStr {
		return CannotCheck, 0, "the policy in entry 1 could not be read"
	}
	rl, ok := parseRules(text)
	if !ok {
		return CannotCheck, 0, "the policy in entry 1 could not be read"
	}
	return replay(rl, receipts)
}
