package execturn

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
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
