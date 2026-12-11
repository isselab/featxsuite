package main

import (
	"fmt"

	"github.com/isselab/featxsuite/featx-lsp/internal/ament"
	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
)

// checkImplementations reports the flags of a model that nothing in a built
// workspace implements.
//
// This is deliberately not one of the model's own diagnostics. The others are
// decided by the .ftx files alone and hold wherever they are read; this one
// depends on what happens to be built and sourced, so an editor would show a
// clean model as broken until the workspace was built, and show it broken
// again whenever someone worked on a different one. It is asked for instead.
//
// Only a flag is checked. A typed feature is a parameter of the flag that
// encloses it, with no class of its own to look for.
func checkImplementations(file *ftx.File, index ament.Index) []ftx.Diagnostic {
	var out []ftx.Diagnostic

	var walk func(ft *ftx.Feature)
	walk = func(ft *ftx.Feature) {
		if ft.Type == ftx.TypeFlag && !ft.IsRoot {
			if d, missing := missingImplementation(ft, index); missing {
				out = append(out, d)
			}
		}

		for _, child := range ft.Children {
			walk(child)
		}
	}

	for _, ft := range file.TopLevel() {
		walk(ft)
	}

	return out
}

// missingImplementation decides whether one flag is implemented, by the
// mechanism its bindings call for: the preprocessor compiles a static early
// feature into an executable, and everything else is a plugin.
func missingImplementation(ft *ftx.Feature, index ament.Index) (ftx.Diagnostic, bool) {
	// A feature bound static and early is compiled into a manual composition
	// and launched, not loaded, so what must exist is an executable named
	// after it rather than a registered plugin.
	if ft.Mode == ftx.ModeStatic && ft.Time == ftx.TimeEarly {
		// Binding statically and early means the feature is absent from the
		// binary when deselected, and that is the preprocessor's doing. An
		// rclpy implementation cannot deliver it: there is no compile step to
		// leave anything out of, so a deselected feature would stay installed
		// and startable. An executable may well exist, because an ament_python
		// console script named after its package lands where one is looked
		// for, which is why this is checked before the executable is.
		if reg, ok := index.Plugins[ament.ClassName(ft.Name)]; ok && reg.Group == ament.GroupPython {
			return ftx.Diagnostic{
				Range:    ft.NameRange,
				Severity: ftx.SeverityError,
				Message: fmt.Sprintf(
					"feature %q is bound static and early, but %q implements it as an rclpy "+
						"plugin; compile-time binding needs a compile step, so a deselected "+
						"feature would stay installed. Bind it static late, or implement it in rclcpp",
					ft.Name, reg.Package),
			}, true
		}

		if index.Executables[ft.Name] {
			return ftx.Diagnostic{}, false
		}

		return ftx.Diagnostic{
			Range:    ft.NameRange,
			Severity: ftx.SeverityError,
			Message: fmt.Sprintf(
				"feature %q is bound static and early, so package %q must install an "+
					"executable %q composing it; nothing does",
				ft.Name, ft.Name, ft.Name),
		}, true
	}

	class := ament.ClassName(ft.Name)

	if _, ok := index.Plugins[class]; ok {
		return ftx.Diagnostic{}, false
	}

	return ftx.Diagnostic{
		Range:    ft.NameRange,
		Severity: ftx.SeverityError,
		Message: fmt.Sprintf(
			"no feature plugin is registered as %q for feature %q; register it with "+
				"pluginlib_export_plugin_description_file, or for rclpy with a "+
				"py_pluginlib registration in the package",
			class, ft.Name),
	}, true
}
