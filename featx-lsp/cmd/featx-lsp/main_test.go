package main

import (
	"io"
	"testing"
)

// TestParseFlagsAcceptsClientTransportFlag guards a real failure: VS Code's
// vscode-languageclient appends --stdio when it launches the server. While
// that flag was undefined, flag parsing exited before the server started and
// the client reported only "write EPIPE".
func TestParseFlagsAcceptsClientTransportFlag(t *testing.T) {
	for _, args := range [][]string{
		{"--stdio"},
		{"-stdio"},
		{"--stdio", "-quiet"},
	} {
		if _, err := parseFlags("featx-lsp", args, io.Discard); err != nil {
			t.Errorf("parseFlags(%q) = %v, want no error", args, err)
		}
	}
}

func TestParseFlagsServerDefaults(t *testing.T) {
	opts, err := parseFlags("featx-lsp", nil, io.Discard)
	if err != nil {
		t.Fatalf("parseFlags: %v", err)
	}

	if opts.version || opts.quiet || opts.lint {
		t.Errorf("opts = %+v, want every flag off by default", opts)
	}
	if len(opts.paths) != 0 {
		t.Errorf("paths = %v, want none", opts.paths)
	}
}

func TestParseFlagsLintTakesPaths(t *testing.T) {
	opts, err := parseFlags("featx-lsp", []string{"-lint", "a.ftx", "dir"}, io.Discard)
	if err != nil {
		t.Fatalf("parseFlags: %v", err)
	}

	if !opts.lint {
		t.Error("lint = false, want true")
	}
	if got := opts.paths; len(got) != 2 || got[0] != "a.ftx" || got[1] != "dir" {
		t.Errorf("paths = %v, want [a.ftx dir]", got)
	}
}

func TestParseFlagsRejectsUnknownFlag(t *testing.T) {
	if _, err := parseFlags("featx-lsp", []string{"-nonsense"}, io.Discard); err == nil {
		t.Error("expected an error for a genuinely unknown flag")
	}
}
