package modelcmd

import (
	"encoding/json"
	"os"
	"testing"
)

func TestTableSort(t *testing.T) {
	raw, err := os.ReadFile("testdata/cases.json")
	if err != nil {
		t.Fatalf("read shared table: %v", err)
	}
	var tbl struct {
		Sort []struct {
			Name    string      `json:"name"`
			Mode    string      `json:"mode"`
			Current string      `json:"current"`
			Entries []ModelEntry `json:"entries"`
			Want    []string    `json:"want"`
		} `json:"sort"`
		Note []struct {
			Name    string     `json:"name"`
			Entry   ModelEntry `json:"entry"`
			Current bool       `json:"current"`
			Want    string     `json:"want"`
		} `json:"note"`
	}
	if err := json.Unmarshal(raw, &tbl); err != nil {
		t.Fatalf("decode shared table: %v", err)
	}
	if len(tbl.Sort) == 0 {
		t.Fatal("shared table missing sort section")
	}
	for _, c := range tbl.Sort {
		got := SortModels(c.Entries, c.Mode, c.Current)
		if len(got) != len(c.Want) {
			t.Fatalf("sort %s: len %d want %d", c.Name, len(got), len(c.Want))
		}
		for i := range got {
			if got[i] != c.Want[i] {
				t.Fatalf("sort %s: got %v want %v", c.Name, got, c.Want)
			}
		}
	}
}

func TestSortModelsEdgeCases(t *testing.T) {
	if got := SortModels(nil, "price", ""); got == nil || len(got) != 0 {
		t.Fatalf("empty entries: got %v", got)
	}
	// all unknown prices sort last and tie-break by name
	entries := []ModelEntry{
		{ID: "zeta", Price: -1, Context: 0},
		{ID: "alpha", Price: -1, Context: 0},
	}
	got := SortModels(entries, "price", "")
	if len(got) != 2 || got[0] != "alpha" || got[1] != "zeta" {
		t.Fatalf("all-unknown price: got %v", got)
	}
	// duplicate IDs keep deterministic order
	dup := []ModelEntry{
		{ID: "m", Price: 1, Context: 100},
		{ID: "m", Price: 2, Context: 200},
	}
	got2 := SortModels(dup, "price", "")
	if len(got2) != 2 {
		t.Fatalf("dup: got %v", got2)
	}
	// unknown mode behaves as catalog
	cat := []ModelEntry{{ID: "b"}, {ID: "a"}}
	got3 := SortModels(cat, "nonsense", "")
	if len(got3) != 2 || got3[0] != "b" || got3[1] != "a" {
		t.Fatalf("unknown mode: got %v", got3)
	}
	// single entry
	single := []ModelEntry{{ID: "only", Price: 1, Context: 5}}
	got4 := SortModels(single, "price", "only")
	if len(got4) != 1 || got4[0] != "only" {
		t.Fatalf("single: got %v", got4)
	}
	// current ID not in list is ignored
	cur := []ModelEntry{{ID: "a", Price: 1}, {ID: "b", Price: 2}}
	got5 := SortModels(cur, "price", "missing")
	if len(got5) != 2 || got5[0] != "a" || got5[1] != "b" {
		t.Fatalf("missing current: got %v", got5)
	}
	// name tie: Foo vs foo deterministic
	tie := []ModelEntry{{ID: "Foo"}, {ID: "foo"}}
	got6 := SortModels(tie, "name", "")
	if len(got6) != 2 || got6[0] != "Foo" || got6[1] != "foo" {
		t.Fatalf("name tie: got %v", got6)
	}
	// stability: sort.SliceStable
}

func TestTableNote(t *testing.T) {
	raw, err := os.ReadFile("testdata/cases.json")
	if err != nil {
		t.Fatalf("read shared table: %v", err)
	}
	var tbl struct {
		Note []struct {
			Name    string     `json:"name"`
			Entry   ModelEntry `json:"entry"`
			Current bool       `json:"current"`
			Want    string     `json:"want"`
		} `json:"note"`
	}
	if err := json.Unmarshal(raw, &tbl); err != nil {
		t.Fatalf("decode shared table: %v", err)
	}
	if len(tbl.Note) == 0 {
		t.Fatal("shared table missing note section")
	}
	for _, c := range tbl.Note {
		got := PickerOptionNote(c.Entry, c.Current)
		if got != c.Want {
			t.Fatalf("note %s: got %q want %q", c.Name, got, c.Want)
		}
	}
}