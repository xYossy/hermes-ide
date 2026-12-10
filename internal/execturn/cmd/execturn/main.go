// Command execturn runs ONE task in a separate warm executor session.
//
// It reads one JSON Request on stdin, invokes the child Hermes process with a
// captured stdout/stderr, resumes the workdir's saved session id when present,
// persists the session id reported by the usage file, and writes one JSON
// Result on stdout.
//
// Exit codes:
//
//	0  the child ran to completion (its own exit code is in Result.exit_code)
//	1  the child could not be started (Result.answer carries the error)
//	2  an unreadable request envelope or a temp usage file that cannot be made
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"

	"hermes/execturn"
)

func writeResult(result execturn.Result) {
	encoder := json.NewEncoder(os.Stdout)
	_ = encoder.Encode(result)
}

// run is the whole command, extracted for tests. The process exits with the
// returned code.
func run() int {
	var req execturn.Request
	if err := json.NewDecoder(os.Stdin).Decode(&req); err != nil {
		fmt.Fprintf(os.Stderr, "execturn: invalid request: %v\n", err)
		return 2
	}

	if req.UsageFile == "" {
		file, err := os.CreateTemp("", "hermes-exec-usage-*.json")
		if err != nil {
			fmt.Fprintf(os.Stderr, "execturn: create usage file: %v\n", err)
			return 2
		}
		req.UsageFile = file.Name()
		file.Close()
		defer os.Remove(req.UsageFile)
	}

	sessionPath := execturn.SessionPath(req.Workdir)
	sessionID := execturn.LoadSession(sessionPath)
	result := execturn.Result{Resumed: sessionID != ""}

	args := execturn.BuildArgs(req, sessionID)
	var stdout, stderr bytes.Buffer
	cmd := exec.Command(args[0], args[1:]...)
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr

	if err := cmd.Run(); err != nil {
		var exitErr *exec.ExitError
		if !errors.As(err, &exitErr) {
			result.Answer = err.Error()
			result.ExitCode = 1
			writeResult(result)
			return 1
		}
		result.ExitCode = exitErr.ExitCode()
	}

	if data, err := os.ReadFile(req.UsageFile); err == nil {
		if usage, err := execturn.ParseUsage(data); err == nil {
			result.Usage = usage
			if usage.SessionID != "" {
				_ = execturn.SaveSession(sessionPath, usage.SessionID)
			}
		}
	}

	result.Answer = stdout.String()
	writeResult(result)
	return 0
}

func main() {
	os.Exit(run())
}
