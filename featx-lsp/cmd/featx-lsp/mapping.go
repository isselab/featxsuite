package main

import (
	"fmt"

	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
	"github.com/isselab/featxsuite/featx-lsp/internal/mapping"
)

// located is a diagnostic in a file other than the model being checked, so
// that a mistake in the mapping is reported where it was written.
type located struct {
	Path string
	ftx.Diagnostic
}

// checkMapping reports where a model and featxcli's feature-node mapping
// disagree.
//
// Like the implementations check, this is asked for rather than always run:
// it is about a second file, which a model does not know the whereabouts of.
// What it enforces is that the two say the same thing — every flag has a node
// to run on, and every mapped name is a flag the model declares.
//
// The first result belongs to the model, the second to the mapping.
func checkMapping(file *ftx.File, m mapping.Mapping) ([]ftx.Diagnostic, []located) {
	var inModel []ftx.Diagnostic
	var inMapping []located

	// A flag is a class, and a class with no node has nowhere to run.
	var walk func(ft *ftx.Feature)
	walk = func(ft *ftx.Feature) {
		if ft.Type == ftx.TypeFlag && !ft.IsRoot {
			if _, ok := m.NodeFor(ft.Name); !ok {
				inModel = append(inModel, ftx.Diagnostic{
					Range:    ft.NameRange,
					Severity: ftx.SeverityError,
					Message: fmt.Sprintf(
						"feature %q belongs to no node in %s, so there is nothing to bring "+
							"it up on; list it under the node that should host it",
						ft.Name, m.Path),
				})
			}
		}

		for _, child := range ft.Children {
			walk(child)
		}
	}

	for _, ft := range file.TopLevel() {
		walk(ft)
	}

	at := func(e mapping.Entry, format string, args ...any) located {
		return located{
			Path: m.Path,
			Diagnostic: ftx.Diagnostic{
				// Lines are 0-based in a diagnostic and 1-based in the file.
				Range:    ftx.Range{Line: e.Line - 1},
				Severity: ftx.SeverityError,
				Message:  fmt.Sprintf(format, args...),
			},
		}
	}

	seen := map[string]mapping.Entry{}

	for _, e := range m.Entries {
		if first, ok := seen[e.Feature]; ok {
			inMapping = append(inMapping, at(e,
				"feature %q is already given node %q on line %d; a feature runs on one node",
				e.Feature, first.Node, first.Line))
			continue
		}

		seen[e.Feature] = e

		ft, ok := file.Lookup(e.Feature)

		switch {
		case !ok:
			inMapping = append(inMapping, at(e,
				"feature %q is not declared in the model", e.Feature))

		case ft.IsRoot:
			inMapping = append(inMapping, at(e,
				"%q is the model's root rather than a feature, so no node hosts it",
				e.Feature))

		case ft.Type != ftx.TypeFlag:
			inMapping = append(inMapping, at(e,
				"%q is a %s parameter: it is declared beneath its flag and belongs to "+
					"whatever node that flag does, so it is not mapped itself",
				e.Feature, ft.Type))

		case ft.Mode == ftx.ModeStatic && ft.Time == ftx.TimeEarly && e.Node != e.Feature:
			// Such a feature is compiled into an executable of its own name
			// and launched, so the node it runs on is itself. Mapping it onto
			// another node would name a node it is not in.
			inMapping = append(inMapping, at(e,
				"feature %q is bound static early, so it is compiled into the node of its "+
					"own name; it cannot run on node %q",
				e.Feature, e.Node))

		case ft.Mode == ftx.ModeStatic && ft.Time == ftx.TimeEarly &&
			m.LanguageOf(e.Node) == mapping.Python:
			// There is nothing to compile a Python feature into, so this
			// binding and this language cannot both hold. Saying so here
			// catches it before anything is written: the implementations
			// check can only report it once the class exists.
			inMapping = append(inMapping, at(e,
				"feature %q is bound static early, which is compiled in, but node %q is "+
					"written in %s; bind it dynamically or host it on a %s node",
				e.Feature, e.Node, mapping.Python, mapping.Cpp))
		}
	}

	return inModel, inMapping
}
