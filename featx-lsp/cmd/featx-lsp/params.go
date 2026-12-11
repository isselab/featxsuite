package main

import (
	"fmt"
	"io"
	"os"
	"path/filepath"

	"github.com/isselab/featxsuite/featx-lsp/internal/emit"
	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
	"github.com/isselab/featxsuite/featx-lsp/internal/lint"
)

// runParams renders a feature model's typed parameters as
// generate_parameter_library specifications, one file per flag.
//
// Like -emit it prints to stdout and needs -w to write, since the output is
// meant to be committed into the packages that consume it.
func runParams(paths []string, write bool, stdout, stderr io.Writer) int {
	if len(paths) == 0 {
		fmt.Fprintln(stderr, "featx-lsp -params: no files given")
		return 2
	}

	files, err := expand(paths)
	if err != nil {
		fmt.Fprintf(stderr, "featx-lsp -params: %v\n", err)
		return 2
	}

	var rendered int

	for _, path := range files {
		src, ok := lint.ReadFile(path)
		if !ok {
			fmt.Fprintf(stderr, "featx-lsp -params: cannot read %s\n", path)
			return 1
		}

		file := ftx.Parse(src)
		if file.Kind != ftx.KindModel {
			continue // a configuration declares no parameters
		}

		if err := blocking(path, src); err != nil {
			fmt.Fprintf(stderr, "featx-lsp -params: %v\n", err)
			return 1
		}

		specs, err := emit.Params(file)
		if err != nil {
			fmt.Fprintf(stderr, "featx-lsp -params: %v\n", err)
			return 1
		}

		for _, spec := range specs {
			rendered++

			if !write {
				fmt.Fprintf(stdout, "# %s\n", spec.FileName())
				if _, err := stdout.Write(spec.YAML); err != nil {
					fmt.Fprintf(stderr, "featx-lsp -params: %v\n", err)
					return 1
				}
				continue
			}

			target := filepath.Join(filepath.Dir(path), spec.FileName())
			if err := os.WriteFile(target, spec.YAML, 0o644); err != nil {
				fmt.Fprintf(stderr, "featx-lsp -params: %v\n", err)
				return 1
			}

			fmt.Fprintf(stderr, "wrote %s\n", target)
		}
	}

	if rendered == 0 {
		fmt.Fprintln(stderr, "featx-lsp -params: no flag declares a typed parameter")
		return 2
	}

	return 0
}
