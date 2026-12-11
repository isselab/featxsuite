package ftx

import "strings"

// Format renders the document in canonical form, indented IndentUnit columns
// per nesting level.
//
// A model opens with its root feature and writes each entry as
//
//	[grouping ]name : type [{mode time}] [(value)] [?]
//
// with the feature's constraints on their own lines one level further in. A
// configuration opens with its header and writes
//
//	name on|off [{mode time}] [(value)]
//
// It reports false and formats nothing if the document has syntax errors,
// since the parse tree would not faithfully represent what the author wrote.
func Format(f *File) (string, bool) {
	if f.Kind == KindUnknown {
		return "", false
	}

	for _, d := range f.Diagnostics {
		if d.Severity == SeverityError {
			return "", false
		}
	}

	var sb strings.Builder

	// A model's entries sit one level in from its root line; a configuration
	// has no line above its entries, so they start at column 0.
	depth := 0

	if f.Kind == KindModel {
		if f.ModelName == "" {
			return "", false
		}
		sb.WriteString(f.ModelName + ":\n")
		depth = 1
	}

	for _, ft := range f.TopLevel() {
		if !writeEntry(&sb, f.Kind, ft, depth) {
			return "", false
		}
	}

	return sb.String(), true
}

func writeEntry(sb *strings.Builder, kind Kind, ft *Feature, depth int) bool {
	if ft.Name == "" {
		return false
	}
	if kind == KindModel && ft.Type == TypeUnset {
		return false
	}
	if ft.HasBindings && (ft.Mode == ModeUnset || ft.Time == TimeUnset) {
		return false
	}

	indent := strings.Repeat(" ", depth*IndentUnit)
	sb.WriteString(indent)

	if ft.Grouping != GroupNone {
		sb.WriteString(ft.Grouping.String())
		sb.WriteByte(' ')
	}

	sb.WriteString(ft.Name)

	if kind == KindModel {
		writeModelTail(sb, ft)
	} else {
		writeConfigTail(sb, ft)
	}

	sb.WriteByte('\n')

	// A validator the author put on its own line stays there, one level in
	// from the parameter it constrains.
	for _, group := range ft.ValidatorLines() {
		sb.WriteString(strings.Repeat(" ", (depth+1)*IndentUnit))
		sb.WriteString(validatorsText(group))
		sb.WriteByte('\n')
	}

	// A constraint is written one level in from the feature it applies to.
	for _, c := range ft.Constraints {
		sb.WriteString(strings.Repeat(" ", (depth+1)*IndentUnit))
		if c.Negated {
			sb.WriteByte('!')
		}
		sb.WriteByte('[')
		sb.WriteString(strings.Join(names(c.Operands), " "+c.Op.String()+" "))
		sb.WriteString("]\n")
	}

	for _, child := range ft.Children {
		if !writeEntry(sb, kind, child, depth+1) {
			return false
		}
	}

	return true
}

// writeModelTail writes `: type [{mode time}] [(value)] [?]`.
func writeModelTail(sb *strings.Builder, ft *Feature) {
	sb.WriteString(" : ")
	sb.WriteString(ft.Type.String())

	if ft.HasBindings {
		sb.WriteString(" {" + ft.Mode.String() + " " + ft.Time.String() + "}")
	}
	if ft.HasDefault {
		sb.WriteString(" (" + ft.DefaultText() + ")")
	}
	if v := ft.ValidatorText(); v != "" {
		sb.WriteString(" " + v)
	}
	if ft.Optional {
		sb.WriteString(" ?")
	}
}

// writeConfigTail writes `on|off [{mode time}] [(value)]`.
//
// Every entry is switched, so one is written even where the source left it
// out: a configuration says of each feature that it is on or off, and
// formatting an older file that leaned on an absent marker is what migrates
// it.
func writeConfigTail(sb *strings.Builder, ft *Feature) {
	sb.WriteByte(' ')

	switch {
	case ft.Optional:
		// Model-only, and Analyze says so; it is kept rather than rewritten
		// as a switch, which would be a guess at what was meant.
		sb.WriteByte('?')
	case ft.Selected:
		sb.WriteString("true")
	default:
		sb.WriteString("false")
	}

	if ft.HasBindings {
		sb.WriteString(" {" + ft.Mode.String() + " " + ft.Time.String() + "}")
	}
	if ft.HasDefault {
		sb.WriteString(" (" + ft.DefaultText() + ")")
	}
}
