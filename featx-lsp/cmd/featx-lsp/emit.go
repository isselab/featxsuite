package main

import (
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"github.com/isselab/featxsuite/featx-lsp/internal/emit"
	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
	"github.com/isselab/featxsuite/featx-lsp/internal/lint"
)

// runEmit renders .ftx documents as the JSON the featx toolchain reads.
//
// Following gofmt, the default is to print to stdout and -w is required to
// overwrite files, so that generating over a hand-maintained features.json is
// always a deliberate act.
func runEmit(paths []string, write bool, stdout, stderr io.Writer) int {
	if len(paths) == 0 {
		fmt.Fprintln(stderr, "featx-lsp -emit: no files given")
		return 2
	}

	files, err := expand(paths)
	if err != nil {
		fmt.Fprintf(stderr, "featx-lsp -emit: %v\n", err)
		return 2
	}

	if len(files) == 0 {
		fmt.Fprintf(stderr, "featx-lsp -emit: no %s files found\n", lint.Ext)
		return 2
	}

	if len(files) > 1 && !write {
		fmt.Fprintf(stderr,
			"featx-lsp -emit: %d files would be rendered; pass -w to write them in place\n", len(files))
		return 2
	}

	for _, path := range files {
		src, ok := lint.ReadFile(path)
		if !ok {
			fmt.Fprintf(stderr, "featx-lsp -emit: cannot read %s\n", path)
			return 1
		}

		out, err := render(path, src)
		if err != nil {
			fmt.Fprintf(stderr, "featx-lsp -emit: %v\n", err)
			return 1
		}

		if !write {
			if _, err := stdout.Write(out); err != nil {
				fmt.Fprintf(stderr, "featx-lsp -emit: %v\n", err)
				return 1
			}
			continue
		}

		target := strings.TrimSuffix(path, filepath.Ext(path)) + ".json"
		if err := os.WriteFile(target, out, 0o644); err != nil {
			fmt.Fprintf(stderr, "featx-lsp -emit: %v\n", err)
			return 1
		}

		fmt.Fprintf(stderr, "wrote %s\n", target)
	}

	return 0
}

// blocking reports the errors that stop a document being rendered, so that a
// half-typed model can never overwrite a working generated file.
//
// It goes through lint.Check rather than ftx.Analyze so that generation and
// checking agree: a configuration that -lint rejects for contradicting its
// model must not be rendered either.
func blocking(path, src string) error {
	var found []string

	for _, d := range lint.Check(path, src, lint.ReadFile) {
		if d.Severity == ftx.SeverityError {
			found = append(found,
				fmt.Sprintf("%s:%d:%d: %s", path, d.Range.Line+1, d.Range.StartChar+1, d.Message))
		}
	}

	if len(found) > 0 {
		return fmt.Errorf("%s has errors and was not rendered:\n  %s",
			path, strings.Join(found, "\n  "))
	}

	return nil
}

// render parses one document and emits the JSON for its kind.
func render(path, src string) ([]byte, error) {
	if err := blocking(path, src); err != nil {
		return nil, err
	}

	file := ftx.Parse(src)

	switch file.Kind {
	case ftx.KindModel:
		return emit.Model(file)
	case ftx.KindConfig:
		return emit.Config(file)
	default:
		return nil, fmt.Errorf("%s: not a feature model or configuration", path)
	}
}
