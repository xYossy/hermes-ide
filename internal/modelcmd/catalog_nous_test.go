package modelcmd

import (
	"encoding/json"
	"testing"
)

func TestEntriesFromCatalogNousShape(t *testing.T) {
	payload := []byte(`{"data":[
     {"id":"upstage/solar-mini-4-5","pricing":{"prompt":"0.00000001","completion":"0.00000004"},"context_length":524288},
     {"id":"~google/gemini-neon-latest","pricing":{"prompt":"0.000003","completion":"0.000015"},"context_length":1000000},
     {"id":"stepfun/step-3.7-flash:free","pricing":{"prompt":"0","completion":"0"},"context_length":256000}]}`)
	got := EntriesFromCatalog(payload)
	want := []CatalogEntry{
		{ID: "upstage/solar-mini-4-5", In: 0.01, Out: 0.04, Context: 524288, Priced: true},
		{ID: "~google/gemini-neon-latest", In: 3.0, Out: 15.0, Context: 1000000, Priced: true},
		{ID: "stepfun/step-3.7-flash:free", In: 0, Out: 0, Context: 256000, Priced: true},
	}
	gb, _ := json.Marshal(got)
	wb, _ := json.Marshal(want)
	if string(gb) != string(wb) {
		t.Fatalf("got %s want %s", gb, wb)
	}

	unpriced := EntriesFromCatalog([]byte(`{"data":[{"id":"a","context_length":1},{"id":"b"}]}`))
	if len(unpriced) != 2 || unpriced[0].Priced || unpriced[1].Priced {
		t.Fatalf("unpriced entries must all be Priced=false, got %+v", unpriced)
	}
}