package main

import (
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"

	"github.com/isselab/featxsuite/featx-lsp/internal/ament"
	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
	"github.com/isselab/featxsuite/featx-lsp/internal/lint"
	"github.com/isselab/featxsuite/featx-lsp/internal/mapping"
)

// runLint checks the given files, or every .ftx file under the given
// directories, and writes findings in `path:line:col: severity: message` form.
// It returns the process exit status: non-zero when any error was found.
//
// With implementations set it also checks each flag against what the sourced
// workspace provides, and with mappingPath set against featxcli's feature-node
// mapping. Both are off by default because they answer a different question:
// the other checks are about the model and hold anywhere, while these are about
// the workspace in front of you and a file elsewhere in it.
func runLint(
	paths []string, implementations bool, mappingPath string,
	stdout, stderr io.Writer,
) int {
	if len(paths) == 0 {
		fmt.Fprintln(stderr, "featx-lsp -lint: no files given")
		return 2
	}

	files, err := expand(paths)
	if err != nil {
		fmt.Fprintf(stderr, "featx-lsp -lint: %v\n", err)
		return 2
	}

	if len(files) == 0 {
		fmt.Fprintf(stderr, "featx-lsp -lint: no %s files found\n", lint.Ext)
		return 2
	}

	var index ament.Index

	if implementations {
		index = ament.Read(ament.Prefixes())

		if index.Empty() {
			// Reporting every feature as unimplemented would be the wrong
			// answer to give: nothing is built, or nothing is sourced.
			fmt.Fprintln(stderr, "featx-lsp -lint -implementations: nothing is installed "+
				"on AMENT_PREFIX_PATH, so there is nothing to check against. Build the "+
				"workspace and source its install/setup.bash.")
			return 2
		}
	}

	var nodes mapping.Mapping

	if mappingPath != "" {
		var err error

		if nodes, err = mapping.Read(mappingPath); err != nil {
			fmt.Fprintf(stderr, "featx-lsp -lint -mapping: %v\n", err)
			return 2
		}
	}

	var errors, warnings int

	for _, path := range files {
		src, ok := lint.ReadFile(path)
		if !ok {
			fmt.Fprintf(stderr, "featx-lsp -lint: cannot read %s\n", path)
			errors++
			continue
		}

		diagnostics := lint.Check(path, src, lint.ReadFile)
		var elsewhere []located

		if implementations || mappingPath != "" {
			// Both of these are about a feature model; a configuration has
			// neither an implementation nor a node of its own to check.
			if file := ftx.Parse(src); file.Kind == ftx.KindModel {
				if implementations {
					diagnostics = append(diagnostics, checkImplementations(file, index)...)
				}

				if mappingPath != "" {
					inModel, inMapping := checkMapping(file, nodes)
					diagnostics = append(diagnostics, inModel...)
					elsewhere = append(elsewhere, inMapping...)
				}
			}
		}

		for _, d := range diagnostics {
			count(d.Severity, &errors, &warnings)
			printDiagnostic(stdout, path, d)
		}

		// The mapping's own mistakes are reported in the mapping, so that the
		// line they name is a line of the file they are about.
		for _, d := range elsewhere {
			count(d.Severity, &errors, &warnings)
			printDiagnostic(stdout, d.Path, d.Diagnostic)
		}
	}

	fmt.Fprintf(stderr, "checked %d file(s): %d error(s), %d warning(s)\n",
		len(files), errors, warnings)

	if errors > 0 {
		return 1
	}
	return 0
}

// expand turns the arguments into a list of files to check, walking any
// directories among them.
func expand(paths []string) ([]string, error) {
	var out []string
	seen := make(map[string]bool)

	add := func(p string) {
		abs, err := filepath.Abs(p)
		if err != nil {
			abs = p
		}
		if !seen[abs] {
			seen[abs] = true
			out = append(out, abs)
		}
	}

	for _, p := range paths {
		info, err := os.Stat(p)
		if err != nil {
			return nil, err
		}

		if !info.IsDir() {
			add(p)
			continue
		}

		walkErr := filepath.WalkDir(p, func(path string, d os.DirEntry, err error) error {
			if err != nil {
				return err
			}
			if !d.IsDir() && filepath.Ext(path) == lint.Ext {
				add(path)
			}
			return nil
		})
		if walkErr != nil {
			return nil, walkErr
		}
	}

	sort.Strings(out)
	return out, nil
}

// count tallies one finding, for the summary line and the exit status.
func count(s ftx.Severity, errors, warnings *int) {
	switch s {
	case ftx.SeverityError:
		*errors++
	case ftx.SeverityWarning:
		*warnings++
	}
}

// printDiagnostic writes one finding in `path:line:col: severity: message` form.
// Positions are 0-based inside the analyser and 1-based for humans and for
// editors parsing this output.
func printDiagnostic(w io.Writer, path string, d ftx.Diagnostic) {
	fmt.Fprintf(w, "%s:%d:%d: %s: %s\n",
		path, d.Range.Line+1, d.Range.StartChar+1, label(d.Severity), d.Message)
}

func label(s ftx.Severity) string {
	switch s {
	case ftx.SeverityError:
		return "error"
	case ftx.SeverityWarning:
		return "warning"
	case ftx.SeverityInformation:
		return "info"
	default:
		return "hint"
	}
}
