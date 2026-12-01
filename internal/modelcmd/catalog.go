// Package modelcmd: catalog parsing helpers. This file is the canonical
// implementation; hermes_cli/modelcmd.py mirrors it (entries_from_catalog).
package modelcmd

import (
	"encoding/json"
	"strconv"
)

// CatalogEntry is one model row parsed from an OpenAI-style /models catalog.
// In/Out are USD per million tokens (converted from the per-token figures the
// endpoint returns). Priced reports whether the entry carried a parseable
// pricing block, so an unknown price (false) is never mistaken for a free
// model (true with In/Out 0).
type CatalogEntry struct {
	ID      string  `json:"id"`
	In      float64 `json:"in"`
	Out     float64 `json:"out"`
	Context int     `json:"context"`
	Priced  bool    `json:"priced"`
}

// EntriesFromCatalog parses an OpenAI-style {"data":[{...}]} payload (or a
// bare array) into CatalogEntry rows. Order is preserved. An entry without an
// id is skipped. Missing or unparseable pricing yields In/Out 0 with
// Priced=false; missing context yields 0.
//
// Price source precedence per entry (first that yields a value wins, per
// field): pricing.prompt/completion (per-token, x1e6), then
// cost.text.input.price / cost.text.output.price (already USD per million),
// then cost.input / cost.output (also per million, the flat models.dev
// registry shape). Context precedence: context_length, then limit.context.
// A "multipliers" list (peak pricing) is ignored; base price only.
// Numbers may be JSON strings or numbers in any nested field; a wrong type in
// one entry never drops the entry.
func EntriesFromCatalog(payload []byte) []CatalogEntry {
	var root any
	if err := json.Unmarshal(payload, &root); err != nil {
		return nil
	}
	var items []any
	switch v := root.(type) {
	case []any:
		items = v
	case map[string]any:
		if d, ok := v["data"].([]any); ok {
			items = d
		} else {
			return []CatalogEntry{}
		}
	default:
		return []CatalogEntry{}
	}
	out := make([]CatalogEntry, 0, len(items))
	for _, raw := range items {
		m, ok := raw.(map[string]any)
		if !ok {
			continue
		}
		id, _ := m["id"].(string)
		if id == "" {
			continue
		}
		entry := CatalogEntry{ID: id}

		// Price per million, per field, with source precedence.
		var inPM, outPM *float64
		setIn := func(v float64) {
			if inPM == nil {
				x := v
				inPM = &x
			}
		}
		setOut := func(v float64) {
			if outPM == nil {
				x := v
				outPM = &x
			}
		}
		// 1. pricing.prompt / pricing.completion (per token).
		if pricing, ok := m["pricing"].(map[string]any); ok {
			if v, ok := asCatalogFloat(pricing["prompt"]); ok {
				x := v * 1_000_000
				setIn(x)
			}
			if v, ok := asCatalogFloat(pricing["completion"]); ok {
				x := v * 1_000_000
				setOut(x)
			}
		}
		// 2 & 3. cost.* (already per million).
		if cost, ok := m["cost"].(map[string]any); ok {
			if text, ok := cost["text"].(map[string]any); ok {
				if v, ok := costTextPrice(text["input"]); ok {
					setIn(v)
				}
				if v, ok := costTextPrice(text["output"]); ok {
					setOut(v)
				}
			}
			if inPM == nil {
				if v, ok := asCatalogFloat(cost["input"]); ok {
					setIn(v)
				} else if d, ok := cost["input"].(map[string]any); ok {
					if v, ok := asCatalogFloat(d["price"]); ok {
						setIn(v)
					}
				}
			}
			if outPM == nil {
				if v, ok := asCatalogFloat(cost["output"]); ok {
					setOut(v)
				} else if d, ok := cost["output"].(map[string]any); ok {
					if v, ok := asCatalogFloat(d["price"]); ok {
						setOut(v)
					}
				}
			}
		}
		if inPM != nil || outPM != nil {
			entry.Priced = true
		}
		if inPM != nil {
			entry.In = *inPM
		}
		if outPM != nil {
			entry.Out = *outPM
		}

		// Context precedence.
		if ctx, ok := asCatalogInt(m["context_length"]); ok {
			entry.Context = ctx
		} else if lim, ok := m["limit"].(map[string]any); ok {
			if ctx, ok := asCatalogInt(lim["context"]); ok {
				entry.Context = ctx
			}
		}

		out = append(out, entry)
	}
	return out
}

func costTextPrice(v any) (float64, bool) {
	if d, ok := v.(map[string]any); ok {
		return asCatalogFloat(d["price"])
	}
	return asCatalogFloat(v)
}

func asCatalogFloat(v any) (float64, bool) {
	switch val := v.(type) {
	case nil:
		return 0, false
	case bool:
		return 0, false
	case float64:
		return val, true
	case string:
		f, err := strconv.ParseFloat(val, 64)
		if err != nil {
			return 0, false
		}
		return f, true
	case json.Number:
		f, err := val.Float64()
		if err != nil {
			return 0, false
		}
		return f, true
	}
	return 0, false
}

func asCatalogInt(v any) (int, bool) {
	switch val := v.(type) {
	case nil:
		return 0, false
	case bool:
		return 0, false
	case float64:
		return int(val), true
	case string:
		f, err := strconv.ParseFloat(val, 64)
		if err != nil {
			return 0, false
		}
		return int(f), true
	case json.Number:
		f, err := val.Float64()
		if err != nil {
			return 0, false
		}
		return int(f), true
	}
	return 0, false
}