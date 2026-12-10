package execturn

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestBuildArgs(t *testing.T) {
	base := Request{
		Task:      "do the thing",
		Workdir:   "/tmp/work",
		Profile:   "exec",
		HermesBin: "/usr/bin/hermes",
	}
	tests := []struct {
		name      string
		req       Request
		sessionID string
		want      []string
	}{
		{
			name: "no session, no usage file",
			req:  base,
			want: []string{"/usr/bin/hermes", "-p", "exec", "-z", "do the thing", "--in", "/tmp/work"},
		},
		{
			name:      "with session, no usage file",
			req:       base,
			sessionID: "sess-1",
			want:      []string{"/usr/bin/hermes", "-p", "exec", "-z", "do the thing", "--in", "/tmp/work", "-r", "sess-1"},
		},
		{
			name: "with usage file, no session",
			req: func() Request {
				r := base
				r.UsageFile = "/tmp/usage.json"
				return r
			}(),
			want: []string{"/usr/bin/hermes", "-p", "exec", "-z", "do the thing", "--in", "/tmp/work", "--usage-file", "/tmp/usage.json"},
		},
		{
			name: "with session and usage file",
			req: func() Request {
				r := base
				r.UsageFile = "/tmp/usage.json"
				return r
			}(),
			sessionID: "sess-1",
			want:      []string{"/usr/bin/hermes", "-p", "exec", "-z", "do the thing", "--in", "/tmp/work", "--usage-file", "/tmp/usage.json", "-r", "sess-1"},
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got := BuildArgs(tt.req, tt.sessionID)
			if !reflect.DeepEqual(got, tt.want) {
				t.Fatalf("BuildArgs() = %#v, want %#v", got, tt.want)
			}
		})
	}
}

func TestParseUsage(t *testing.T) {
	tests := []struct {
		name    string
		data    string
		want    Usage
		wantErr bool
	}{
		{name: "empty", data: "", want: Usage{}},
		{name: "whitespace", data: "  \n\t ", want: Usage{}},
		{
			name: "valid",
			data: `{"session_id":"s1","model":"m","input_tokens":10,"cache_read_tokens":3,"output_tokens":5,"api_calls":2,"estimated_cost_usd":0.125}`,
			want: Usage{SessionID: "s1", Model: "m", InputTokens: 10, CacheReadTokens: 3, OutputTokens: 5, APICalls: 2, EstimatedCostUSD: 0.125},
		},
		{name: "invalid", data: "{not json", wantErr: true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got, err := ParseUsage([]byte(tt.data))
			if tt.wantErr {
				if err == nil {
					t.Fatal("ParseUsage() error = nil, want an error")
				}
				return
			}
			if err != nil {
				t.Fatalf("ParseUsage() unexpected error: %v", err)
			}
			if got != tt.want {
				t.Fatalf("ParseUsage() = %#v, want %#v", got, tt.want)
			}
		})
	}
}

func TestSaveLoadSessionRoundtrip(t *testing.T) {
	dir := t.TempDir()
	path := SessionPath(dir)
	if got := LoadSession(path); got != "" {
		t.Fatalf("LoadSession() before save = %q, want empty", got)
	}
	if err := SaveSession(path, "sess-42"); err != nil {
		t.Fatalf("SaveSession() error: %v", err)
	}
	if got := LoadSession(path); got != "sess-42" {
		t.Fatalf("LoadSession() = %q, want %q", got, "sess-42")
	}
	if _, err := os.Stat(filepath.Join(dir, ".hermes", "exec-session")); err != nil {
		t.Fatalf("session file missing: %v", err)
	}
}

func TestSaveSessionEmptyIsNoop(t *testing.T) {
	dir := t.TempDir()
	path := SessionPath(dir)
	if err := SaveSession(path, ""); err != nil {
		t.Fatalf("SaveSession() error: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dir, ".hermes")); !os.IsNotExist(err) {
		t.Fatalf(".hermes created for empty id: err = %v", err)
	}
}

func TestSummary(t *testing.T) {
	tests := []struct {
		name string
		u    Usage
		want string
	}{
		{
			name: "named model",
			u:    Usage{Model: "gpt-x", InputTokens: 10, CacheReadTokens: 4, OutputTokens: 5, APICalls: 2, EstimatedCostUSD: 0.125},
			want: "model=gpt-x in=10 cache=4 out=5 calls=2 cost=$0.1250",
		},
		{
			name: "empty model",
			u:    Usage{EstimatedCostUSD: 1},
			want: "model=unknown in=0 cache=0 out=0 calls=0 cost=$1.0000",
		},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := Summary(tt.u); got != tt.want {
				t.Fatalf("Summary() = %q, want %q", got, tt.want)
			}
		})
	}
}

func TestLaneFor(t *testing.T) {
	tests := []struct {
		name    string
		model   string
		costUSD float64
		want    string
	}{
		{name: "free suffix", model: "subq-savant-1.4-free", costUSD: 0.05, want: "free"},
		{name: "free suffix contributor", model: "iceman-contributor-free", costUSD: 0, want: "free"},
		{name: "zero cost named model", model: "deepseek-v4.1-flash", costUSD: 0, want: "free"},
		{name: "nonzero cost named model", model: "deepseek-v4.1-flash", costUSD: 0.05, want: "paid"},
		{name: "empty model", model: "", costUSD: 0, want: "unknown"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := LaneFor(tt.model, tt.costUSD); got != tt.want {
				t.Fatalf("LaneFor(%q, %v) = %q, want %q", tt.model, tt.costUSD, got, tt.want)
			}
		})
	}
}

func TestNewLogEntryCopiesLane(t *testing.T) {
	res := Result{Usage: Usage{Model: "m"}, Lane: "paid"}
	entry := NewLogEntry(Request{Task: "t"}, res, time.Now())
	if entry.Lane != "paid" {
		t.Fatalf("LogEntry.Lane = %q, want %q", entry.Lane, "paid")
	}
}

func TestLogPath(t *testing.T) {
	got := LogPath("/home/u/.hermes")
	want := filepath.Join("/home/u/.hermes", "logs", "exec-turns.jsonl")
	if got != want {
		t.Fatalf("LogPath() = %q, want %q", got, want)
	}
}

func TestAppendLogCreatesDirAndRoundTrips(t *testing.T) {
	path := filepath.Join(t.TempDir(), "nested", "logs", "exec-turns.jsonl")
	entries := []LogEntry{
		{TS: "2026-01-01T00:00:00Z", Workdir: "/w/one", TaskChars: 5},
		{TS: "2026-01-01T00:00:01Z", Workdir: "/w/two", TaskChars: 9},
	}
	for _, entry := range entries {
		if err := AppendLog(path, entry); err != nil {
			t.Fatalf("AppendLog() error: %v", err)
		}
	}

	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read ledger: %v", err)
	}
	lines := strings.Split(strings.TrimRight(string(data), "\n"), "\n")
	if len(lines) != len(entries) {
		t.Fatalf("ledger has %d lines, want %d", len(lines), len(entries))
	}
	for i, want := range entries {
		var got LogEntry
		if err := json.Unmarshal([]byte(lines[i]), &got); err != nil {
			t.Fatalf("line %d is not JSON: %v", i, err)
		}
		if got.TS != want.TS || got.Workdir != want.Workdir || got.TaskChars != want.TaskChars {
			t.Fatalf("line %d = %#v, want ts/workdir/task_chars from %#v", i, got, want)
		}
	}
}

func TestNewLogEntry(t *testing.T) {
	started := time.Now()
	res := Result{
		Usage:    Usage{SessionID: "s1", Model: "m", InputTokens: 3},
		Answer:   "done",
		Resumed:  true,
		ExitCode: 0,
	}
	entry := NewLogEntry(Request{Task: "hello", Workdir: "/w", Profile: "exec"}, res, started)

	if entry.DurationMS < 0 {
		t.Fatalf("DurationMS = %d, want >= 0", entry.DurationMS)
	}
	if len(entry.TaskSha) != 8 {
		t.Fatalf("TaskSha = %q, want 8 hex chars", entry.TaskSha)
	}
	if entry.TaskChars != len("hello") || entry.AnswerChars != len("done") {
		t.Fatalf("chars = task %d answer %d, want 5 and 4", entry.TaskChars, entry.AnswerChars)
	}
	if entry.Workdir != "/w" || entry.Profile != "exec" || entry.Model != "m" || entry.SessionID != "s1" {
		t.Fatalf("NewLogEntry() lost fields: %#v", entry)
	}

	same := NewLogEntry(Request{Task: "hello"}, Result{}, started)
	if same.TaskSha != entry.TaskSha {
		t.Fatalf("same task hashes differ: %q vs %q", same.TaskSha, entry.TaskSha)
	}
	other := NewLogEntry(Request{Task: "goodbye"}, Result{}, started)
	if other.TaskSha == entry.TaskSha {
		t.Fatalf("different tasks share hash %q", other.TaskSha)
	}
}

func TestResultDurationMSJSONRoundTrip(t *testing.T) {
	data, err := json.Marshal(Result{DurationMS: 1234})
	if err != nil {
		t.Fatalf("marshal: %v", err)
	}
	var got Result
	if err := json.Unmarshal(data, &got); err != nil {
		t.Fatalf("unmarshal: %v", err)
	}
	if got.DurationMS != 1234 {
		t.Fatalf("DurationMS = %d, want 1234", got.DurationMS)
	}
}
