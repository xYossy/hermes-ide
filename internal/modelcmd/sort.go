package modelcmd

import (
	"fmt"
	"sort"
	"strings"
)

// Sort modes for the interactive model picker's model list. The choice is
// carried by the provider step; the model step renders in that order.
const (
	SortCatalog = "catalog" // the provider/catalog order the listing arrived in
	SortPrice   = "price"   // cheapest first, free models on top, unknown price last
	SortName    = "name"    // A->Z, case-insensitive
	SortContext = "context" // widest context window first, unknown last
)

// ModelEntry carries the facts one picker row can be ordered by and shown
// with. Price is a blended USD-per-million-token figure (input + output); a
// negative price means "no local price data" and always sorts LAST instead
// of pretending to be free, because a free model legitimately costs 0.
// Context is the context window in tokens; 0 means unknown, which also sorts
// last.
type ModelEntry struct {
	ID      string  `json:"id"`
	Price   float64 `json:"price"`
	In      float64 `json:"in"`
	Out     float64 `json:"out"`
	Context int     `json:"context"`
}

// KnownPrice reports whether the entry carries a real price.
func (e ModelEntry) KnownPrice() bool { return e.Price >= 0 }

// NormalizeSortMode maps anything unrecognized onto catalog order, so a
// stale client or a hand-edited payload cannot produce an arbitrary order.
func NormalizeSortMode(mode string) string {
	switch strings.ToLower(strings.TrimSpace(mode)) {
	case SortPrice:
		return SortPrice
	case SortName:
		return SortName
	case SortContext:
		return SortContext
	default:
		return SortCatalog
	}
}

// SortModels returns entry IDs in the order the picker must render them.
//
// Catalog keeps the incoming order (the only mode where the provider's own
// curation survives). Every other mode is stable and falls back to a
// case-insensitive name comparison for ties, so repeated opens show the same
// menu instead of an order that depends on map iteration. Unknown values
// never outrank known ones: a model without local price data must not look
// cheaper than a model that is actually free.
//
// currentID, when non-empty and present, is pinned first regardless of mode:
// the model in use stays one click away instead of sliding down a price list.
func SortModels(entries []ModelEntry, mode, currentID string) []string {
	ordered := make([]ModelEntry, len(entries))
	copy(ordered, entries)

	switch NormalizeSortMode(mode) {
	case SortPrice:
		sort.SliceStable(ordered, func(i, j int) bool {
			a, b := ordered[i], ordered[j]
			if a.KnownPrice() != b.KnownPrice() {
				return a.KnownPrice()
			}
			if a.KnownPrice() && a.Price != b.Price {
				return a.Price < b.Price
			}
			return lessModelName(a, b)
		})
	case SortName:
		sort.SliceStable(ordered, func(i, j int) bool { return lessModelName(ordered[i], ordered[j]) })
	case SortContext:
		sort.SliceStable(ordered, func(i, j int) bool {
			a, b := ordered[i], ordered[j]
			if (a.Context > 0) != (b.Context > 0) {
				return a.Context > 0
			}
			if a.Context != b.Context {
				return a.Context > b.Context
			}
			return lessModelName(a, b)
		})
	}

	ids := make([]string, 0, len(ordered))
	if currentID != "" {
		for _, e := range ordered {
			if e.ID == currentID {
				ids = append(ids, e.ID)
				break
			}
		}
	}
	for _, e := range ordered {
		if currentID != "" && e.ID == currentID {
			continue
		}
		ids = append(ids, e.ID)
	}
	return ids
}

// usd keeps a real price readable: a fourth decimal matters for
// per-million prices under a cent, and $0.00 would claim the model is free.
func usd(v float64) string {
	if v > 0 && v < 0.01 {
		s := fmt.Sprintf("%.4f", v)
		s = strings.TrimRight(s, "0")
		s = strings.TrimRight(s, ".")
		return s
	}
	return fmt.Sprintf("%.2f", v)
}

// PickerOptionNote is the one-line select-option description for an entry:
// "free · 200k ctx", "in $3.00 · out $15.00 · 1M ctx", or "price unknown".
// English only: the interactive picker's labels are English constants, and
// this string exists to make the chosen order visible, not to be localized.
func PickerOptionNote(entry ModelEntry, current bool) string {
	parts := make([]string, 0, 3)
	switch {
	case entry.Price == 0:
		parts = append(parts, "free")
	case entry.Price < 0:
		parts = append(parts, "price unknown")
	default:
		parts = append(parts, fmt.Sprintf("in $%s · out $%s", usd(entry.In), usd(entry.Out)))
	}
	if entry.Context > 0 {
		parts = append(parts, contextLabel(entry.Context)+" ctx")
	}
	if current {
		parts = append(parts, "current")
	}
	return strings.Join(parts, " · ")
}

// contextLabel renders a context window the way the picker shows it.
func contextLabel(n int) string {
	switch {
	case n >= 1_000_000:
		return fmt.Sprintf("%dM", n/1_000_000)
	case n >= 1000:
		return fmt.Sprintf("%dk", n/1000)
	default:
		return fmt.Sprintf("%d", n)
	}
}

// lessModelName orders two entries by ID, case-insensitively, with the raw
// ID as the final tiebreak so "Foo" and "foo" keep a deterministic order.
func lessModelName(a, b ModelEntry) bool {
	la, lb := strings.ToLower(a.ID), strings.ToLower(b.ID)
	if la != lb {
		return la < lb
	}
	return a.ID < b.ID
}