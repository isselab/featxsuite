package mapping

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// write puts a mapping on disk and returns its path.
func write(t *testing.T, body string) string {
	t.Helper()

	path := filepath.Join(t.TempDir(), "feature_node_mapping.yaml")
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	return path
}

// The shape the file is written in, comments, blank lines and quotes
// included, since all three appear in a file people edit.
func TestReadReadsTheNodesAndTheirFeatures(t *testing.T) {
	m, err := Read(write(t, `# which features belong to which nodes
nodes:
  elevator:
    - elevator
    - lift   # the one that lifts

  "startup":
    - 'boot'
`))
	if err != nil {
		t.Fatalf("Read: %v", err)
	}

	want := []Entry{
		{Node: "elevator", Feature: "elevator", Line: 4},
		{Node: "elevator", Feature: "lift", Line: 5},
		{Node: "startup", Feature: "boot", Line: 8},
	}

	if len(m.Entries) != len(want) {
		t.Fatalf("read %v, want %v", m.Entries, want)
	}

	for i, e := range m.Entries {
		if e != want[i] {
			t.Errorf("entry %d: got %v, want %v", i, e, want[i])
		}
	}

	if node, ok := m.NodeFor("lift"); !ok || node != "elevator" {
		t.Errorf("NodeFor(lift) = %q, %v", node, ok)
	}

	if _, ok := m.NodeFor("drop"); ok {
		t.Error("NodeFor found a feature the file does not list")
	}
}

// A node that lists nothing is kept, so that a diagnostic can still name it
// as somewhere a feature could go.
// The long form, which is the only way a node says it is written in anything
// but the default language. The features it lists are read exactly as the
// short form's are.
func TestReadReadsALanguageAndTheFeaturesUnderIt(t *testing.T) {
	m, err := Read(write(t, `nodes:
  elevator:
    - lift

  startup:
    language: rclpy
    features:
      - init_checks
      - boot
`))
	if err != nil {
		t.Fatalf("Read: %v", err)
	}

	want := []Entry{
		{Node: "elevator", Feature: "lift", Line: 3},
		{Node: "startup", Feature: "init_checks", Line: 8},
		{Node: "startup", Feature: "boot", Line: 9},
	}

	if len(m.Entries) != len(want) {
		t.Fatalf("Entries = %v, want %v", m.Entries, want)
	}

	for i, e := range m.Entries {
		if e != want[i] {
			t.Errorf("Entries[%d] = %v, want %v", i, e, want[i])
		}
	}

	if got := m.LanguageOf("startup"); got != Python {
		t.Errorf("LanguageOf(startup) = %q, want %q", got, Python)
	}
}

// A node that names no language is C++, and says so when asked rather than
// leaving the caller to know what the default is.
func TestReadGivesEveryNodeALanguage(t *testing.T) {
	m, err := Read(write(t, "nodes:\n  elevator:\n    - lift\n"))
	if err != nil {
		t.Fatalf("Read: %v", err)
	}

	if got := m.Langs["elevator"]; got != Default {
		t.Errorf("Langs[elevator] = %q, want %q", got, Default)
	}

	if got := m.LanguageOf("nowhere"); got != Default {
		t.Errorf("LanguageOf(nowhere) = %q, want %q", got, Default)
	}
}

func TestReadKeepsANodeWithNoFeatures(t *testing.T) {
	m, err := Read(write(t, "nodes:\n  elevator:\n"))
	if err != nil {
		t.Fatalf("Read: %v", err)
	}

	if len(m.Nodes) != 1 || m.Nodes[0] != "elevator" {
		t.Errorf("Nodes = %v, want [elevator]", m.Nodes)
	}
	if len(m.Entries) != 0 {
		t.Errorf("Entries = %v, want none", m.Entries)
	}
}

// Each of these is a way of writing the file that cannot be read as a
// mapping, and the line is reported so that it can be looked at.
func TestReadRejectsWhatItCannotRead(t *testing.T) {
	cases := map[string]struct {
		body string
		want string
	}{
		"a feature under no node": {"nodes:\n    - lift\n", `"lift" is listed under no node`},
		"a node before the root":  {"  elevator:\n", `comes before "nodes:"`},
		"another key at the top":  {"features:\n  - lift\n", `expected "nodes:"`},
		"a line that is neither":  {"nodes:\n  elevator\n", `expected a node or a "-" item`},
		"nothing at all":          {"# empty\n", `no "nodes:"`},
		"a node with no name":     {"nodes:\n  '':\n", "a node with no name"},
		"a feature with no name":  {"nodes:\n  elevator:\n    - ''\n", "a feature with no name"},
		"a language not offered": {
			"nodes:\n  elevator:\n    language: rust\n", `not one of rclcpp, rclpy`},
		"a language under no node": {
			"nodes:\n    language: rclpy\n", `"language:" is under no node`},
		"a language named twice": {
			"nodes:\n  elevator:\n    language: rclpy\n    language: rclcpp\n",
			"already named its language"},
		"features given inline": {
			"nodes:\n  elevator:\n    features: lift\n", "one per line"},
		"features under no node": {
			"nodes:\n    features:\n", `"features:" is under no node`},
	}

	for name, c := range cases {
		_, err := Read(write(t, c.body))

		if err == nil {
			t.Errorf("%s: read without complaint", name)
			continue
		}

		if !strings.Contains(err.Error(), c.want) {
			t.Errorf("%s: %v, want it to mention %q", name, err, c.want)
		}
	}
}

func TestReadReportsAMissingFile(t *testing.T) {
	if _, err := Read(filepath.Join(t.TempDir(), "absent.yaml")); err == nil {
		t.Error("a file that is not there read as an empty mapping")
	}
}
