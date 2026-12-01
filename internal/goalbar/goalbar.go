// Package goalbar states the contract for how a running persistent goal
// surfaces its intermediate turn answers: each non-final turn of a goal
// session is held out of the chat and lands as one line in the session's
// live status bar, and only the turn that ends the run posts a chat message.
package goalbar

import (
	"strings"
	"unicode"
)

const (
	// HeldLinePrefix marks a held turn answer pushed into the live bar.
	HeldLinePrefix = "◆ "
	// HeldLineLimit caps the flattened held answer (runes).
	HeldLineLimit = 200
	// NoticeLimit caps a flattened goal status notice (runes).
	NoticeLimit = 300
)

// Turn is one gateway turn's goal-relevant facts.
type Turn struct {
	GoalActive    bool
	Suppressible  bool
	HasBar        bool
	Response      string
}

// Decision is the action PlanTurn / PlanNotice compute.
type Decision struct {
	Hold  bool
	Birth bool
	Line  string
}

// PlanTurn decides what to do with a turn's response under a running goal.
// A non-goal or non-suppressible turn yields the zero Decision (deliver
// normally). A suppressible turn under an active goal holds its answer and,
// when no bar exists yet, births the bar with that line.
func PlanTurn(t Turn) Decision {
	if !t.GoalActive || !t.Suppressible {
		return Decision{}
	}
	return Decision{
		Hold:  true,
		Birth: !t.HasBar,
		Line:  HeldLinePrefix + oneLine(t.Response, HeldLineLimit),
	}
}

// PlanNotice decides how a goal status notice enters the bar. An empty
// flattened notice yields the zero Decision (nothing to push).
func PlanNotice(hasBar bool, notice string) Decision {
	line := oneLine(notice, NoticeLimit)
	if line == "" {
		return Decision{}
	}
	return Decision{
		Birth: !hasBar,
		Line:  line,
	}
}

// oneLine collapses whitespace, control and format (Cf) runes to a single
// space, trims, and caps at limit runes with a trailing ellipsis.
func oneLine(text string, limit int) string {
	var b strings.Builder
	space := false
	for _, r := range text {
		if unicode.IsSpace(r) || unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			space = true
			continue
		}
		if space && b.Len() > 0 {
			b.WriteRune(' ')
		}
		space = false
		b.WriteRune(r)
	}
	out := strings.TrimSpace(b.String())
	runes := []rune(out)
	if limit > 0 && len(runes) > limit {
		out = string(runes[:limit-1]) + "…"
	}
	return out
}