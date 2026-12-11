package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func runEmitCmd(t *testing.T, write bool, paths ...string) (code int, stdout, stderr string) {
	t.Helper()

	var out, errOut bytes.Buffer
	code = runEmit(paths, write, &out, &errOut)
	return code, out.String(), errOut.String()
}

func TestEmitToStdout(t *testing.T) {
	dir := t.TempDir()
	path := write(t, dir, "features.ftx", modelSrc)

	code, stdout, stderr := runEmitCmd(t, false, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstderr:\n%s", code, stderr)
	}

	var doc map[string]any
	if err := json.Unmarshal([]byte(stdout), &doc); err != nil {
		t.Fatalf("stdout is not valid JSON: %v\n%s", err, stdout)
	}
	if doc["name"] != "root" {
		t.Errorf("root name = %v", doc["name"])
	}

	// Without -w nothing may be written.
	if _, err := os.Stat(filepath.Join(dir, "features.json")); err == nil {
		t.Error("features.json was written without -w")
	}
}

func TestEmitWritesBesideSource(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "features.ftx", modelSrc)
	write(t, dir, "configs.ftx", "navigation true {static early}\n")

	code, _, stderr := runEmitCmd(t, true, dir)

	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstderr:\n%s", code, stderr)
	}

	for _, name := range []string{"features.json", "configs.json"} {
		b, err := os.ReadFile(filepath.Join(dir, name))
		if err != nil {
			t.Errorf("%s was not written: %v", name, err)
			continue
		}
		if !json.Valid(b) {
			t.Errorf("%s is not valid JSON", name)
		}
		if !strings.Contains(stderr, name) {
			t.Errorf("stderr does not report writing %s: %q", name, stderr)
		}
	}
}

// TestEmitRefusesSeveralFilesToStdout keeps concatenated JSON off stdout,
// which no consumer could read.
func TestEmitRefusesSeveralFilesToStdout(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "features.ftx", modelSrc)
	write(t, dir, "configs.ftx", "navigation true {static early}\n")

	code, stdout, stderr := runEmitCmd(t, false, dir)

	if code != 2 {
		t.Errorf("exit = %d, want 2", code)
	}
	if stdout != "" {
		t.Errorf("stdout should be empty, got %q", stdout)
	}
	if !strings.Contains(stderr, "pass -w") {
		t.Errorf("stderr = %q, want it to suggest -w", stderr)
	}
}

// TestEmitRefusesBrokenDocument matters most: a bad parse must never be
// written over a hand-maintained JSON file.
func TestEmitRefusesBrokenDocument(t *testing.T) {
	dir := t.TempDir()
	path := write(t, dir, "features.ftx", "M:\n    nav : flag {static}\n")

	code, stdout, stderr := runEmitCmd(t, true, path)

	if code != 1 {
		t.Errorf("exit = %d, want 1", code)
	}
	if stdout != "" {
		t.Errorf("stdout should be empty, got %q", stdout)
	}
	if !strings.Contains(stderr, "has errors and was not rendered") {
		t.Errorf("stderr = %q", stderr)
	}
	if _, err := os.Stat(filepath.Join(dir, "features.json")); err == nil {
		t.Error("features.json was written from a document with errors")
	}
}

func TestEmitRefusesSemanticallyBrokenDocument(t *testing.T) {
	dir := t.TempDir()
	// A requires target that does not exist is an Analyze-level error, not a
	// parse error, and must also block emission.
	path := write(t, dir, "features.ftx", "M:\n    a : flag {static early} requires ghost\n")

	code, _, stderr := runEmitCmd(t, true, path)

	if code != 1 {
		t.Errorf("exit = %d, want 1", code)
	}
	if !strings.Contains(stderr, "ghost") {
		t.Errorf("stderr = %q, want it to name the undeclared feature", stderr)
	}
}

func TestEmitWarningsDoNotBlock(t *testing.T) {
	dir := t.TempDir()
	// `xor` over a single child is a warning; emission should still proceed.
	path := write(t, dir, "features.ftx",
		"M:\n    xor a : flag {static early}\n        b : flag {dynamic late}\n")

	code, stdout, stderr := runEmitCmd(t, false, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstderr:\n%s", code, stderr)
	}
	if !json.Valid([]byte(stdout)) {
		t.Errorf("stdout is not valid JSON:\n%s", stdout)
	}
}

func TestEmitNoArguments(t *testing.T) {
	code, _, stderr := runEmitCmd(t, false)

	if code != 2 {
		t.Errorf("exit = %d, want 2", code)
	}
	if !strings.Contains(stderr, "no files given") {
		t.Errorf("stderr = %q", stderr)
	}
}

func TestParseFlagsEmitAndWrite(t *testing.T) {
	opts, err := parseFlags("featx-lsp", []string{"-emit", "-w", "model"}, bytes.NewBuffer(nil))
	if err != nil {
		t.Fatalf("parseFlags: %v", err)
	}

	if !opts.emit || !opts.write {
		t.Errorf("opts = %+v, want emit and write set", opts)
	}
	if len(opts.paths) != 1 || opts.paths[0] != "model" {
		t.Errorf("paths = %v, want [model]", opts.paths)
	}
}
