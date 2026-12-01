package modelcmd

import (
	"encoding/json"
	"testing"
)

func TestEntriesFromCatalog(t *testing.T) {
	cases := []struct {
		name    string
		payload string
		want    []CatalogEntry
	}{
		{"nous strings", `{"data":[{"id":"hermes-3","pricing":{"prompt":"0.0000005","completion":"0.000002"},"context_length":131072}]}`, []CatalogEntry{{ID: "hermes-3", In: 0.5, Out: 2.0, Context: 131072, Priced: true}}},
		{"numeric", `{"data":[{"id":"m","pricing":{"prompt":0.000001,"completion":0.000002},"context_length":1000}]}`, []CatalogEntry{{ID: "m", In: 1.0, Out: 2.0, Context: 1000, Priced: true}}},
		{"free", `{"data":[{"id":"free","pricing":{"prompt":"0","completion":"0"},"context_length":8192}]}`, []CatalogEntry{{ID: "free", In: 0, Out: 0, Context: 8192, Priced: true}}},
		{"missing pricing", `{"data":[{"id":"x","context_length":4096}]}`, []CatalogEntry{{ID: "x", In: 0, Out: 0, Context: 4096, Priced: false}}},
		{"missing context", `{"data":[{"id":"y","pricing":{"prompt":"0.000001","completion":"0.000001"}}]}`, []CatalogEntry{{ID: "y", In: 1, Out: 1, Context: 0, Priced: true}}},
		{"context float", `{"data":[{"id":"z","pricing":{"prompt":"0","completion":"0"},"context_length":1000.0}]}`, []CatalogEntry{{ID: "z", In: 0, Out: 0, Context: 1000, Priced: true}}},
		{"empty", `{"data":[]}`, []CatalogEntry{}},
		{"no id", `{"data":[{"pricing":{"prompt":"0","completion":"0"}}]}`, []CatalogEntry{}},
		{"bare array", `[{"id":"a","pricing":{"prompt":"0.0000005","completion":"0.000002"},"context_length":200000}]`, []CatalogEntry{{ID: "a", In: 0.5, Out: 2.0, Context: 200000, Priced: true}}},
		{"unparseable pricing", `{"data":[{"id":"u","pricing":{"prompt":"nope","completion":"0"},"context_length":1}]}`, []CatalogEntry{{ID: "u", In: 0, Out: 0, Context: 1, Priced: true}}},
		{"order preserved", `{"data":[{"id":"first","pricing":{"prompt":"0","completion":"0"}},{"id":"second","pricing":{"prompt":"0","completion":"0"}}]}`, []CatalogEntry{{ID: "first", In: 0, Out: 0, Context: 0, Priced: true}, {ID: "second", In: 0, Out: 0, Context: 0, Priced: true}}},
		{"context missing priced false", `{"data":[{"id":"c"}]}`, []CatalogEntry{{ID: "c", In: 0, Out: 0, Context: 0, Priced: false}}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got := EntriesFromCatalog([]byte(c.payload))
			gb, _ := json.Marshal(got)
			wb, _ := json.Marshal(c.want)
			if string(gb) != string(wb) {
				t.Fatalf("got %s want %s", gb, wb)
			}
		})
	}
	t.Run("non-json", func(t *testing.T) {
		if got := EntriesFromCatalog([]byte("{not json")); got != nil {
			t.Fatalf("expected nil, got %v", got)
		}
	})
	t.Run("json number root", func(t *testing.T) {
		got := EntriesFromCatalog([]byte("42"))
		if len(got) != 0 {
			t.Fatalf("expected empty, got %v", got)
		}
	})
	t.Run("json object without data", func(t *testing.T) {
		got := EntriesFromCatalog([]byte(`{"foo":1}`))
		if len(got) != 0 {
			t.Fatalf("expected empty, got %v", got)
		}
	})
}

func TestEntriesFromCatalogModelsDevShape(t *testing.T) {
	payload := `{"data":[{"id":"glm-5.3","cost":{"text":{"input":{"price":1.4,"cache":{"read":0.26}},"output":{"price":4.4}}},"limit":{"context":1000000,"output":131072},"multipliers":[{"input":2.0}]}]}`
	got := EntriesFromCatalog([]byte(payload))
	if len(got) != 1 {
		t.Fatalf("expected 1 entry, got %d", len(got))
	}
	e := got[0]
	if e.ID != "glm-5.3" || e.In != 1.4 || e.Out != 4.4 || e.Context != 1000000 || !e.Priced {
		t.Fatalf("got %+v", e)
	}
}

func TestCatalogEntryJSONRoundTrip(t *testing.T) {
	entry := CatalogEntry{ID: "m", In: 1.25, Out: 2.5, Context: 4096, Priced: true}
	b, err := json.Marshal(entry)
	if err != nil {
		t.Fatal(err)
	}
	var got CatalogEntry
	if err := json.Unmarshal(b, &got); err != nil {
		t.Fatal(err)
	}
	if got != entry {
		t.Fatalf("round trip mismatch: got %+v want %+v", got, entry)
	}
}