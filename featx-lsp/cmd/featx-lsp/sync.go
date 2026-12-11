package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/isselab/featxsuite/featx-lsp/internal/emit"
	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
	"github.com/isselab/featxsuite/featx-lsp/internal/lint"
)

// action is what syncing one specification would do to its destination.
type action string

const (
	create    action = "create"
	update    action = "update"
	unchanged action = "unchanged"
	missing   action = "no package"
)

// plan is one flag's specification and where it belongs.
type plan struct {
	feature string
	target  string // where the YAML goes, empty when the package is missing
	pkg     string // the destination package directory, empty when missing
	act     action
	yaml    []byte

	// hook records whether the destination already builds the specification.
	// A written file that nothing reads is the failure this reports on.
	hook bool
	kind string // "cmake", "python", or "" when neither was found
}

// runSync delivers each flag's generate_parameter_library specification to the
// package that implements that flag, so that a parameter is declared once in
// the feature model and read from there by whatever uses it.
//
// Without -w it reports what it would do and writes nothing. A flag with no
// package of its own is reported rather than guessed at: its parameters have
// nowhere to go, and creating a directory to hold them would bury that.
func runSync(paths []string, into string, write bool, stdout, stderr io.Writer) int {
	if len(paths) == 0 {
		fmt.Fprintln(stderr, "featx-lsp -sync: no files given")
		return 2
	}

	if into == "" {
		fmt.Fprintln(stderr, "featx-lsp -sync: -into is required; "+
			"give the directory holding the feature packages")
		return 2
	}

	if info, err := os.Stat(into); err != nil || !info.IsDir() {
		fmt.Fprintf(stderr, "featx-lsp -sync: %s is not a directory\n", into)
		return 2
	}

	files, err := expand(paths)
	if err != nil {
		fmt.Fprintf(stderr, "featx-lsp -sync: %v\n", err)
		return 2
	}

	var plans []plan

	for _, path := range paths2models(files, stderr) {
		src, ok := lint.ReadFile(path)
		if !ok {
			fmt.Fprintf(stderr, "featx-lsp -sync: cannot read %s\n", path)
			return 1
		}

		if err := blocking(path, src); err != nil {
			fmt.Fprintf(stderr, "featx-lsp -sync: %v\n", err)
			return 1
		}

		specs, err := emit.Params(ftx.Parse(src))
		if err != nil {
			fmt.Fprintf(stderr, "featx-lsp -sync: %v\n", err)
			return 1
		}

		for _, spec := range specs {
			plans = append(plans, planFor(spec, into))
		}
	}

	if len(plans) == 0 {
		fmt.Fprintln(stderr, "featx-lsp -sync: no flag declares a typed parameter")
		return 2
	}

	return report(plans, orphans(into, plans), write, stdout, stderr)
}

// orphans finds specifications this tool wrote that the model no longer asks
// for, anywhere under the destination rather than only in the packages being
// written to: a parameter that moves between packages leaves its old file
// behind in a package this run never visits.
//
// Only a file carrying the generated marker is a candidate. A package may keep
// parameter schemas of its own, and those are not this tool's to remove.
func orphans(into string, plans []plan) []string {
	keep := make(map[string]bool, len(plans))
	for _, p := range plans {
		if p.target != "" {
			keep[filepath.Clean(p.target)] = true
		}
	}

	matches, err := filepath.Glob(filepath.Join(into, "*", "config", "*_params.yaml"))
	if err != nil {
		return nil
	}

	var out []string

	for _, path := range matches {
		if keep[filepath.Clean(path)] {
			continue
		}

		body, err := os.ReadFile(path)
		if err != nil || !emit.IsGenerated(body) {
			continue
		}

		out = append(out, path)
	}

	sort.Strings(out)
	return out
}

// paths2models keeps the feature models and drops the configurations, which
// declare no parameters.
func paths2models(files []string, stderr io.Writer) []string {
	var out []string
	for _, path := range files {
		src, ok := lint.ReadFile(path)
		if !ok {
			continue
		}
		if ftx.Parse(src).Kind == ftx.KindModel {
			out = append(out, path)
		}
	}
	return out
}

// planFor works out where one specification belongs and what delivering it
// would change.
func planFor(spec emit.ParamFile, into string) plan {
	p := plan{feature: spec.Feature, yaml: spec.YAML}

	// A flag is not always a package of its own: a grouping is built as one,
	// and the alternatives it groups are plugins inside it. So the flag is
	// tried first, then the flags it sits under.
	pkg := ""
	for _, candidate := range append([]string{spec.Feature}, spec.Enclosing...) {
		dir := filepath.Join(into, candidate)

		// A directory is only a package if it declares itself one. Without
		// this a stray directory named after a flag would look like a
		// destination.
		if _, err := os.Stat(filepath.Join(dir, "package.xml")); err == nil {
			pkg = dir
			break
		}
	}

	if pkg == "" {
		p.act = missing
		return p
	}
	p.pkg = pkg
	p.target = filepath.Join(pkg, "config", spec.FileName())
	p.kind, p.hook = buildHook(pkg)

	existing, err := os.ReadFile(p.target)
	switch {
	case err != nil:
		p.act = create
	case bytes.Equal(existing, spec.YAML):
		p.act = unchanged
	default:
		p.act = update
	}

	return p
}

// buildHook reports how a package builds and whether it already generates
// parameters. The two languages wire the library up differently, so the advice
// has to differ too.
func buildHook(pkg string) (kind string, present bool) {
	for _, candidate := range []struct{ file, kind string }{
		{"CMakeLists.txt", "cmake"},
		{"setup.py", "python"},
	} {
		body, err := os.ReadFile(filepath.Join(pkg, candidate.file))
		if err != nil {
			continue
		}
		return candidate.kind, strings.Contains(string(body), "generate_parameter_")
	}
	return "", false
}

// report prints the plan, carries it out when asked, and chooses the exit
// status. A missing package is an error even in a dry run, so that a build
// that depends on these specifications fails rather than drifting.
func report(plans []plan, stale []string, write bool, stdout, stderr io.Writer) int {
	var absent, needHook []plan
	status := 0

	for _, p := range plans {
		if p.act == missing {
			absent = append(absent, p)
			fmt.Fprintf(stdout, "  %-14s %s\n", p.feature, p.act)
			continue
		}

		verb := string(p.act)
		if write && p.act != unchanged {
			if err := os.MkdirAll(filepath.Dir(p.target), 0o755); err != nil {
				fmt.Fprintf(stderr, "featx-lsp -sync: %v\n", err)
				return 1
			}
			if err := os.WriteFile(p.target, p.yaml, 0o644); err != nil {
				fmt.Fprintf(stderr, "featx-lsp -sync: %v\n", err)
				return 1
			}
			verb += "d"
		} else if !write && p.act != unchanged {
			verb = "would " + verb
		}

		fmt.Fprintf(stdout, "  %-14s %-14s %s\n", p.feature, verb, p.target)

		if !p.hook {
			needHook = append(needHook, p)
		}
	}

	for _, path := range stale {
		verb := "would remove"

		if write {
			if err := os.Remove(path); err != nil {
				fmt.Fprintf(stderr, "featx-lsp -sync: %v\n", err)
				return 1
			}
			verb = "removed"
		}

		// The flag is gone from the model, so there is no name to put in the
		// first column; the file is what is left of it.
		fmt.Fprintf(stdout, "  %-14s %-14s %s\n", "-", verb, path)
	}

	if len(absent) > 0 {
		status = 1
		fmt.Fprintln(stdout)
		fmt.Fprintln(stdout, "No package to deliver these to:")
		for _, p := range absent {
			fmt.Fprintf(stdout,
				"  %s declares parameters, but neither it nor any feature it sits under is a package\n",
				p.feature)
		}
		fmt.Fprintln(stdout, "Create the package, or move the parameters under a flag that has one.")
	}

	for _, p := range needHook {
		fmt.Fprintln(stdout)
		fmt.Fprintf(stdout, "%s does not build its specification yet. Add to %s:\n", p.feature, p.pkg)
		fmt.Fprint(stdout, hookAdvice(p))
	}

	return status
}

// hookAdvice is the wiring a package needs before a written specification is
// of any use. It is printed rather than applied, because a CMakeLists is the
// package's to arrange. The target is named rather than left blank: a node is
// built as a target of its own name, whether that is the component library of
// an alternative or the executable of a grouping.
func hookAdvice(p plan) string {
	name := p.feature + "_parameters"
	rel := filepath.Join("config", p.feature+"_params.yaml")

	switch p.kind {
	case "cmake":
		return fmt.Sprintf(""+
			"  package.xml:     <depend>generate_parameter_library</depend>\n"+
			"  CMakeLists.txt:  find_package(generate_parameter_library REQUIRED)\n"+
			"                   generate_parameter_library(%s %s)\n"+
			"                   target_link_libraries(%s %s)\n",
			name, rel, p.feature, name)

	case "python":
		return fmt.Sprintf(""+
			"  package.xml:     <depend>generate_parameter_library_py</depend>\n"+
			"  setup.py:        generate_parameter_module(\"%s\", \"%s\")\n",
			name, rel)

	default:
		return "  (no CMakeLists.txt or setup.py found, so the build system is unclear)\n"
	}
}
