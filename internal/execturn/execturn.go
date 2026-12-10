package execturn

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
)

// SessionRelPath is where a workdir keeps the id of its warm executor session.
const SessionRelPath = ".hermes/exec-session"

// Request is the stdin envelope for cmd/execturn.
type Request struct {
	Task      string `json:"task"`
	Workdir   string `json:"workdir"`
	Profile   string `json:"profile"`
	HermesBin string `json:"hermes_bin"`
	UsageFile string `json:"usage_file"`
}

// Usage mirrors the fields of a Hermes --usage-file report.
type Usage struct {
	SessionID        string  `json:"session_id"`
	Model            string  `json:"model"`
	InputTokens      int     `json:"input_tokens"`
	CacheReadTokens  int     `json:"cache_read_tokens"`
	OutputTokens     int     `json:"output_tokens"`
	APICalls         int     `json:"api_calls"`
	EstimatedCostUSD float64 `json:"estimated_cost_usd"`
}

// Result is the stdout envelope for cmd/execturn.
type Result struct {
	Usage
	Answer   string `json:"answer"`
	Resumed  bool   `json:"resumed"`
	ExitCode int    `json:"exit_code"`
}

// SessionPath is the per-workdir session id file.
func SessionPath(workdir string) string {
	return filepath.Join(workdir, SessionRelPath)
}

// LoadSession returns the trimmed session id, or "" on any read error.
func LoadSession(path string) string {
	data, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(data))
}

// SaveSession writes the session id, doing nothing for an empty id. The write
// goes through a temp file and rename so a reader never sees a partial id.
func SaveSession(path, id string) error {
	if id == "" {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, []byte(id+"\n"), 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// BuildArgs assembles the child Hermes invocation. It reads no environment
// and no files.
func BuildArgs(req Request, sessionID string) []string {
	args := []string{req.HermesBin, "-p", req.Profile, "-z", req.Task, "--in", req.Workdir}
	if req.UsageFile != "" {
		args = append(args, "--usage-file", req.UsageFile)
	}
	if sessionID != "" {
		args = append(args, "-r", sessionID)
	}
	return args
}

// ParseUsage decodes a usage report. Empty input is a zero Usage and no error;
// malformed JSON returns a wrapped error.
func ParseUsage(data []byte) (Usage, error) {
	var usage Usage
	if len(bytes.TrimSpace(data)) == 0 {
		return usage, nil
	}
	if err := json.Unmarshal(data, &usage); err != nil {
		return Usage{}, fmt.Errorf("parse usage: %w", err)
	}
	return usage, nil
}

// Summary renders the one-line spend report printed after the answer.
func Summary(u Usage) string {
	model := u.Model
	if model == "" {
		model = "unknown"
	}
	return fmt.Sprintf(
		"model=%s in=%d cache=%d out=%d calls=%d cost=$%.4f",
		model, u.InputTokens, u.CacheReadTokens, u.OutputTokens, u.APICalls, u.EstimatedCostUSD,
	)
}
