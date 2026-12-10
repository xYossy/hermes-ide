package execturn

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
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
	Answer     string `json:"answer"`
	Resumed    bool   `json:"resumed"`
	ExitCode   int    `json:"exit_code"`
	DurationMS int64  `json:"duration_ms"`
	Lane       string `json:"lane"`
}

// LogEntry is one line of the run ledger. The task text is deliberately
// absent: it can carry private data, so only its length and hash are recorded.
type LogEntry struct {
	TS              string  `json:"ts"`
	Workdir         string  `json:"workdir"`
	Profile         string  `json:"profile"`
	TaskChars       int     `json:"task_chars"`
	TaskSha         string  `json:"task_sha"`
	SessionID       string  `json:"session_id"`
	Resumed         bool    `json:"resumed"`
	Model           string  `json:"model"`
	Lane            string  `json:"lane"`
	InputTokens     int     `json:"input_tokens"`
	CacheReadTokens int     `json:"cache_read_tokens"`
	OutputTokens    int     `json:"output_tokens"`
	APICalls        int     `json:"api_calls"`
	CostUSD         float64 `json:"cost_usd"`
	DurationMS      int64   `json:"duration_ms"`
	ExitCode        int     `json:"exit_code"`
	AnswerChars     int     `json:"answer_chars"`
}

// LogPath is the run ledger path under a Hermes home directory.
func LogPath(home string) string {
	return filepath.Join(home, "logs", "exec-turns.jsonl")
}

// LogHome resolves the Hermes home: HERMES_HOME when set, else ~/.hermes.
func (r Request) LogHome() string {
	if home := os.Getenv("HERMES_HOME"); home != "" {
		return home
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return ".hermes"
	}
	return filepath.Join(home, ".hermes")
}

// AppendLog appends one compact JSON line to path, creating its directory.
func AppendLog(path string, entry LogEntry) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	data, err := json.Marshal(entry)
	if err != nil {
		return err
	}
	file, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	defer file.Close()
	if _, err := file.Write(append(data, '\n')); err != nil {
		return err
	}
	return nil
}

// NewLogEntry captures the ledger fields for one finished run.
func NewLogEntry(req Request, res Result, started time.Time) LogEntry {
	sum := sha256.Sum256([]byte(req.Task))
	return LogEntry{
		TS:              time.Now().UTC().Format(time.RFC3339),
		Workdir:         req.Workdir,
		Profile:         req.Profile,
		TaskChars:       len(req.Task),
		TaskSha:         hex.EncodeToString(sum[:])[:8],
		SessionID:       res.SessionID,
		Resumed:         res.Resumed,
		Model:           res.Model,
		Lane:            res.Lane,
		InputTokens:     res.InputTokens,
		CacheReadTokens: res.CacheReadTokens,
		OutputTokens:    res.OutputTokens,
		APICalls:        res.APICalls,
		CostUSD:         res.EstimatedCostUSD,
		DurationMS:      time.Since(started).Milliseconds(),
		ExitCode:        res.ExitCode,
		AnswerChars:     len(res.Answer),
	}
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

// LaneFor labels a run: a "-free" suffix (any case) or zero cost on a named
// model is "free"; an empty model is "unknown"; everything else is "paid".
func LaneFor(model string, costUSD float64) string {
	if model == "" {
		return "unknown"
	}
	if strings.HasSuffix(strings.ToLower(model), "-free") || costUSD == 0 {
		return "free"
	}
	return "paid"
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
