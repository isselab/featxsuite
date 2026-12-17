package main

import (
	"strings"
	"testing"

	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
	"github.com/isselab/featxsuite/featx-lsp/internal/mapping"
)

const mapModel = `RB-1-BASE:
    xor elevator : flag {static early} ?
        max_height : double (2.0) bounds<0.0, 4.0>
        lift : flag {dynamic late}
    boot : flag {static late}
`

// mapped builds a mapping as if it had been read, one entry per line given.
func mapped(pairs ...[2]string) mapping.Mapping {
	m := mapping.Mapping{Path: "feature_node_mapping.yaml"}

	for i, pair := range pairs {
		m.Entries = append(m.Entries, mapping.Entry{
			Node: pair[0], Feature: pair[1], Line: i + 1,
		})
		m.Nodes = append(m.Nodes, pair[0])
	}

	return m
}

// checkMap runs the check and returns the messages, the model's first.
func checkMap(src string, m mapping.Mapping) ([]string, []string) {
	inModel, inMapping := checkMapping(ftx.Parse(src), m)

	var model, file []string

	for _, d := range inModel {
		model = append(model, d.Message)
	}
	for _, d := range inMapping {
		file = append(file, d.Message)
	}

	return model, file
}

// Every flag has a node and every mapped name is a flag: nothing to say.
func TestMappingAgreesWithTheModel(t *testing.T) {
	model, file := checkMap(mapModel, mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"startup", "boot"},
	))

	if len(model) != 0 || len(file) != 0 {
		t.Errorf("a mapping that agrees reported %v and %v", model, file)
	}
}

// A flag with no entry has nowhere to run, which is the whole point of the
// file, so it is reported against the model.
func TestMappingReportsAFlagWithNoNode(t *testing.T) {
	model, _ := checkMap(mapModel, mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
	))

	if len(model) != 1 || !strings.Contains(model[0], `feature "boot" belongs to no node`) {
		t.Errorf("got %v, want boot reported", model)
	}
}

// A parameter is declared beneath its flag and bound with it, so it is not a
// thing a node hosts.
func TestMappingReportsAParameter(t *testing.T) {
	_, file := checkMap(mapModel, mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"elevator", "max_height"},
		[2]string{"startup", "boot"},
	))

	if len(file) != 1 || !strings.Contains(file[0], `"max_height" is a double parameter`) {
		t.Errorf("got %v, want max_height reported", file)
	}
}

// The mapping is checked in both directions: a name the model does not
// declare is a mistake in the mapping, reported at its own line.
func TestMappingReportsAFeatureTheModelDoesNotDeclare(t *testing.T) {
	_, file := checkMap(mapModel, mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"elevator", "lowerer"},
		[2]string{"startup", "boot"},
	))

	if len(file) != 1 || !strings.Contains(file[0], `"lowerer" is not declared in the model`) {
		t.Errorf("got %v, want lowerer reported", file)
	}

	if _, lines := checkMapping(ftx.Parse(mapModel), mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"elevator", "lowerer"},
		[2]string{"startup", "boot"},
	)); len(lines) != 1 || lines[0].Range.Line != 2 {
		t.Errorf("reported at line %v, want the third line of the mapping", lines)
	}
}

// A feature runs on one node, so two entries for it is a contradiction
// rather than two homes.
func TestMappingReportsAFeatureListedTwice(t *testing.T) {
	_, file := checkMap(mapModel, mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"startup", "boot"},
		[2]string{"startup", "lift"},
	))

	if len(file) != 1 || !strings.Contains(file[0], `"lift" is already given node "elevator"`) {
		t.Errorf("got %v, want the second lift reported", file)
	}
}

// A static early feature is compiled into an executable of its own name, so
// it is that node; it cannot be hosted by another.
func TestMappingReportsAStaticEarlyFeatureOnAnotherNode(t *testing.T) {
	_, file := checkMap(mapModel, mapped(
		[2]string{"shelf", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"startup", "boot"},
	))

	if len(file) != 1 || !strings.Contains(file[0], `it cannot run on node "shelf"`) {
		t.Errorf("got %v, want elevator reported", file)
	}
}

// A static early feature is compiled in, and there is nothing to compile a
// Python one into, so the binding and the node's language contradict.
func TestMappingReportsAStaticEarlyFeatureOnAPythonNode(t *testing.T) {
	m := mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"startup", "boot"},
	)
	m.Langs = map[string]string{"elevator": mapping.Python}

	_, file := checkMap(mapModel, m)

	if len(file) != 1 || !strings.Contains(file[0], "written in rclpy") {
		t.Errorf("got %v, want elevator reported", file)
	}
}

// The same mapping in C++ is the ordinary arrangement and says nothing.
func TestMappingAcceptsAStaticEarlyFeatureOnItsOwnCppNode(t *testing.T) {
	m := mapped(
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"startup", "boot"},
	)
	m.Langs = map[string]string{"startup": mapping.Python}

	if model, file := checkMap(mapModel, m); len(model) != 0 || len(file) != 0 {
		t.Errorf("got %v and %v, want nothing reported", model, file)
	}
}

// The model's root is not a feature anything hosts.
func TestMappingReportsTheRoot(t *testing.T) {
	_, file := checkMap(mapModel, mapped(
		[2]string{"elevator", "RB-1-BASE"},
		[2]string{"elevator", "elevator"},
		[2]string{"elevator", "lift"},
		[2]string{"startup", "boot"},
	))

	if len(file) != 1 || !strings.Contains(file[0], "is the model's root") {
		t.Errorf("got %v, want the root reported", file)
	}
}
