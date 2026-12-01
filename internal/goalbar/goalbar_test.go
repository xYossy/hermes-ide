package goalbar

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
)

type turnIn struct {
	GoalActive bool   `json:"goal_active"`
	Suppressible bool   `json:"suppressible"`
	HasBar     bool   `json:"has_bar"`
	Response   string `json:"response"`
}

type turnOut struct {
	Hold  bool   `json:"hold"`
	Birth bool   `json:"birth"`
	Line  string `json:"line"`
}

type turnCase struct {
	Name string  `json:"name"`
	In   turnIn  `json:"in"`
	Out  turnOut `json:"out"`
}

type noticeIn struct {
	HasBar bool   `json:"has_bar"`
	Notice string `json:"notice"`
}

type noticeOut struct {
	Birth bool   `json:"birth"`
	Line  string `json:"line"`
}

type noticeCase struct {
	Name string    `json:"name"`
	In   noticeIn  `json:"in"`
	Out  noticeOut `json:"out"`
}

type table struct {
	Contract struct {
		HeldLinePrefix string `json:"held_line_prefix"`
		HeldLineLimit  int    `json:"held_line_limit"`
		NoticeLimit    int    `json:"notice_limit"`
	} `json:"contract"`
	TurnCases   []turnCase   `json:"turn_cases"`
	NoticeCases []noticeCase `json:"notice_cases"`
}

func loadTable(t *testing.T) table {
	t.Helper()
	b, err := os.ReadFile("testdata/goal_turn_cases.json")
	if err != nil {
		t.Fatal(err)
	}
	var tb table
	if err := json.Unmarshal(b, &tb); err != nil {
		t.Fatal(err)
	}
	return tb
}

func TestConstantsMatchContract(t *testing.T) {
	tb := loadTable(t)
	if HeldLinePrefix != tb.Contract.HeldLinePrefix {
		t.Fatalf("prefix mismatch")
	}
	if HeldLineLimit != tb.Contract.HeldLineLimit {
		t.Fatalf("held limit mismatch")
	}
	if NoticeLimit != tb.Contract.NoticeLimit {
		t.Fatalf("notice limit mismatch")
	}
}

func TestPlanTurnTable(t *testing.T) {
	tb := loadTable(t)
	for _, c := range tb.TurnCases {
		t.Run(c.Name, func(t *testing.T) {
			got := PlanTurn(Turn{
				GoalActive: c.In.GoalActive,
				Suppressible: c.In.Suppressible,
				HasBar:     c.In.HasBar,
				Response:   c.In.Response,
			})
			if got.Hold != c.Out.Hold || got.Birth != c.Out.Birth || got.Line != c.Out.Line {
				t.Fatalf("got %+v want %+v", got, c.Out)
			}
		})
	}
}

func TestPlanNoticeTable(t *testing.T) {
	tb := loadTable(t)
	for _, c := range tb.NoticeCases {
		t.Run(c.Name, func(t *testing.T) {
			got := PlanNotice(c.In.HasBar, c.In.Notice)
			if got.Birth != c.Out.Birth || got.Line != c.Out.Line {
				t.Fatalf("got %+v want %+v", got, c.Out)
			}
		})
	}
}

func TestTruncationDirect(t *testing.T) {
	long := strings.Repeat("a", 250)
	got := oneLine(long, 200)
	runes := []rune(got)
	if len(runes) != 200 {
		t.Fatalf("len=%d want 200", len(runes))
	}
	if string(runes[199]) != "…" {
		t.Fatalf("last rune=%q want …", string(runes[199]))
	}
}