// Package progresscard states where lines go on an editable tool-progress card.
//
// A card shows tool rows plus at most one live line, "📤 Sending to LLM
// provider (...)", which means "a request is out right now". The live line is
// always last. Rows of the response it announced replace the live line, with
// no blank line between responses.
//
// gateway/progress_live_line.py is the Python twin the gateway pump runs.
// testdata/card_scenarios.json is asserted against this package and against the
// real pump (tests/gateway/test_progress_live_line.py), so they cannot drift.
// Production Python never runs this module.
package progresscard

import "fmt"

// Buffer holds the lines of the bubble that can still be edited.
//
// The live line is kept out of Rows. The last entry of Rows is therefore always
// a real row, which is what lets a repeat counter rewrite it blindly.
type Buffer struct {
	Rows []string
	Live string
}

// PlaceLive shows line as the live line. A retry or a second call with no rows
// in between replaces the previous one.
func (b *Buffer) PlaceLive(line string) {
	b.Live = line
}

// PlaceRow appends a tool row, taking over the live line's position.
func (b *Buffer) PlaceRow(row string) {
	b.Rows = append(b.Rows, row)
	b.Live = ""
}

// CountRepeat renders the count-th repeat of row on the row itself. It is not
// a new row: a live line stays where it is. An empty buffer (the bubble was
// just closed) is seeded with the counted row.
func (b *Buffer) CountRepeat(row string, count int) {
	counted := fmt.Sprintf("%s (×%d)", row, count+1)
	if len(b.Rows) == 0 {
		b.PlaceRow(counted)
		return
	}
	b.Rows[len(b.Rows)-1] = counted
}

// DropLive removes the live line because the bubble is closing.
func (b *Buffer) DropLive() {
	b.Live = ""
}

// Lines is what the bubble shows: the rows, then the live line.
func (b *Buffer) Lines() []string {
	lines := append([]string(nil), b.Rows...)
	if b.Live != "" {
		lines = append(lines, b.Live)
	}
	return lines
}

// Producer is the agent-side repeat memory feeding a card. A provider call
// clears it, so the same row in two responses stays two plain rows and only a
// repeat inside one response becomes a counter.
type Producer struct {
	last    string
	repeats int
}

// Row records a tool row and returns how often it has repeated (0 = new row).
func (p *Producer) Row(row string) int {
	if row == p.last {
		p.repeats++
	} else {
		p.last, p.repeats = row, 0
	}
	return p.repeats
}

// Call records a provider call.
func (p *Producer) Call() {
	*p = Producer{}
}
