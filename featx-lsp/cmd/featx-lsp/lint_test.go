package main

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const modelSrc = `RB-1-BASE:
    xor navigation : flag {static early} ?
        to_loading : flag {dynamic late}
        to_delivery : flag {dynamic late}
    boot : flag {static late}
`

// write puts a file in dir and returns its path.
func write(t *testing.T, dir, name, src string) string {
	t.Helper()

	path := filepath.Join(dir, name)
	if err := os.WriteFile(path, []byte(src), 0o644); err != nil {
		t.Fatal(err)
	}
	return path
}

func run(t *testing.T, paths ...string) (code int, stdout, stderr string) {
	t.Helper()

	var out, errOut bytes.Buffer
	code = runLint(paths, false, "", &out, &errOut)
	return code, out.String(), errOut.String()
}

func TestLintCleanFilesSucceed(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "features.ftx", modelSrc)
	write(t, dir, "configs.ftx", "navigation true {static early}\n")

	code, stdout, stderr := run(t, dir)

	if code != 0 {
		t.Errorf("exit = %d, want 0\nstdout:\n%s\nstderr:\n%s", code, stdout, stderr)
	}
	if strings.Contains(stdout, "error") {
		t.Errorf("unexpected errors:\n%s", stdout)
	}
	if !strings.Contains(stderr, "checked 2 file(s)") {
		t.Errorf("stderr = %q, want a summary naming 2 files", stderr)
	}
}

func TestLintReportsSyntaxError(t *testing.T) {
	dir := t.TempDir()
	path := write(t, dir, "features.ftx", "M:\n    nav : flag {static}\n")

	code, stdout, _ := run(t, path)

	if code != 1 {
		t.Errorf("exit = %d, want 1", code)
	}

	// The diagnostic points at `static`, the last binding word in the braces.
	want := path + `:2:17: error: feature "nav" has no binding time (early|late)`
	if !strings.Contains(stdout, want) {
		t.Errorf("stdout:\n%s\nwant a line containing:\n%s", stdout, want)
	}
}

// TestLintReportsCrossFileError is the point of lint mode: a configuration is
// checked against the model next to it, not just for its own syntax.
func TestLintReportsCrossFileError(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "features.ftx", modelSrc)
	cfg := write(t, dir, "configs.ftx", "navigation true {dynamic early}\n")

	code, stdout, _ := run(t, cfg)

	if code != 1 {
		t.Errorf("exit = %d, want 1", code)
	}

	want := `feature "navigation" is configured "dynamic" but the model allows only "static"`
	if !strings.Contains(stdout, want) {
		t.Errorf("stdout:\n%s\nwant it to contain:\n%s", stdout, want)
	}
}

func TestLintWarningsDoNotFail(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "features.ftx", modelSrc)
	// `?` in a configuration is a warning, not an error.
	write(t, dir, "configs.ftx", "navigation ?{static early}\n")

	code, stdout, stderr := run(t, dir)

	if code != 0 {
		t.Errorf("exit = %d, want 0 for warnings only\nstdout:\n%s", code, stdout)
	}
	if !strings.Contains(stdout, "warning:") {
		t.Errorf("stdout:\n%s\nwant a warning", stdout)
	}
	if !strings.Contains(stderr, "1 warning(s)") {
		t.Errorf("stderr = %q", stderr)
	}
}

func TestLintEmptyFileIsOnlyAWarning(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "param_configs.ftx", "")

	code, stdout, _ := run(t, dir)

	if code != 0 {
		t.Errorf("exit = %d, want 0: an empty placeholder must not fail a check", code)
	}
	if !strings.Contains(stdout, "warning: empty document") {
		t.Errorf("stdout:\n%s", stdout)
	}
}

func TestLintWalksDirectoriesRecursively(t *testing.T) {
	dir := t.TempDir()

	nested := filepath.Join(dir, "a", "b")
	if err := os.MkdirAll(nested, 0o755); err != nil {
		t.Fatal(err)
	}

	write(t, dir, "features.ftx", modelSrc)
	write(t, nested, "deep.ftx", "Deep:\n    x : flag {static early}\n")
	write(t, dir, "notes.txt", "ignore me")

	code, _, stderr := run(t, dir)

	if code != 0 {
		t.Errorf("exit = %d, want 0", code)
	}
	if !strings.Contains(stderr, "checked 2 file(s)") {
		t.Errorf("stderr = %q, want 2 files (the .txt must be skipped)", stderr)
	}
}

func TestLintDeduplicatesPaths(t *testing.T) {
	dir := t.TempDir()
	path := write(t, dir, "features.ftx", modelSrc)

	// The same file named directly and reached through its directory.
	_, _, stderr := run(t, path, dir)

	if !strings.Contains(stderr, "checked 1 file(s)") {
		t.Errorf("stderr = %q, want the duplicate collapsed", stderr)
	}
}

func TestLintNoArguments(t *testing.T) {
	code, _, stderr := run(t)

	if code != 2 {
		t.Errorf("exit = %d, want 2", code)
	}
	if !strings.Contains(stderr, "no files given") {
		t.Errorf("stderr = %q", stderr)
	}
}

func TestLintMissingPath(t *testing.T) {
	code, _, stderr := run(t, filepath.Join(t.TempDir(), "nope.ftx"))

	if code != 2 {
		t.Errorf("exit = %d, want 2", code)
	}
	if stderr == "" {
		t.Error("expected a message naming the unreadable path")
	}
}

func TestLintDirectoryWithoutFtxFiles(t *testing.T) {
	dir := t.TempDir()
	write(t, dir, "readme.md", "nothing to see")

	code, _, stderr := run(t, dir)

	if code != 2 {
		t.Errorf("exit = %d, want 2", code)
	}
	if !strings.Contains(stderr, "no .ftx files found") {
		t.Errorf("stderr = %q", stderr)
	}
}
