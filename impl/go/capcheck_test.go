package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

type capCase struct {
	Name     string                   `json:"name"`
	Receipts []map[string]interface{} `json:"receipts"`
	Verdict  string                   `json:"verdict"`
	Entry    int                      `json:"entry"`
}

type capFile struct {
	Profile string            `json:"profile"`
	Cases   []json.RawMessage `json:"cases"`
}

// TestCapConformance holds the Go cap check to tests/cap_vectors.json (SPEC.md section 6h).
func TestCapConformance(t *testing.T) {
	path := filepath.Join("..", "..", "tests", "cap_vectors.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("cannot read %s: %v", path, err)
	}
	var f capFile
	if err := decode(raw, &f); err != nil {
		t.Fatalf("cannot parse: %v", err)
	}
	if len(f.Cases) == 0 {
		t.Fatal("no cases: an empty file would pass anything")
	}
	for _, rc := range f.Cases {
		var c capCase
		if err := decode(rc, &c); err != nil {
			t.Errorf("undecodable case: %v", err)
			continue
		}
		state, entry, detail := CheckCap(c.Receipts)
		if state != c.Verdict || (c.Entry != 0 && entry != c.Entry) {
			t.Errorf("%s: want %s at %d, got %s at %d (%s)", c.Name, c.Verdict, c.Entry, state, entry, detail)
		}
	}
	t.Logf("cap check %s - Go conformance: %d cases", f.Profile, len(f.Cases))
}
