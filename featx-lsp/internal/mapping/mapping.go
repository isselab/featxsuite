// Package mapping reads featxcli's feature-node mapping: which node each
// feature of the model belongs to.
//
// A feature is a class, so it runs on a node rather than being one, and the
// node it runs on is a deployment decision rather than something the model
// knows. featxcli keeps it in `config/feature_node_mapping.yaml`:
//
//	nodes:
//	  elevator:
//	    - elevator
//	    - lift
//	    - drop
//
// Only that shape is read. The file is a list of names under a list of names,
// and a reader of its own is less than a YAML dependency would be: it reports
// a line a person can go and look at, which is the only thing a general
// parser would add here.
package mapping

import (
	"bufio"
	"fmt"
	"os"
	"strings"
)

// Root is the key the nodes sit under.
const Root = "nodes"

// Entry is one feature, under the node it was listed beneath.
type Entry struct {
	Node    string
	Feature string

	// Line is 1-based, so a diagnostic can point into the mapping file.
	Line int
}

// Mapping is a feature-node mapping as it was written.
type Mapping struct {
	Path    string
	Entries []Entry

	// Nodes holds the node names in the order the file lists them, including
	// a node that lists no features.
	Nodes []string
}

// NodeFor reports which node a feature was mapped to.
func (m Mapping) NodeFor(feature string) (string, bool) {
	for _, e := range m.Entries {
		if e.Feature == feature {
			return e.Node, true
		}
	}

	return "", false
}

// Read parses a mapping file.
//
// An unreadable or malformed file is an error rather than an empty mapping:
// the caller asked for this file by name, and silently checking a model
// against nothing would report every feature as unmapped.
func Read(path string) (Mapping, error) {
	f, err := os.Open(path)
	if err != nil {
		return Mapping{}, err
	}
	defer f.Close()

	out := Mapping{Path: path}
	node := ""
	seenRoot := false

	scanner := bufio.NewScanner(f)

	for line := 1; scanner.Scan(); line++ {
		text := strip(scanner.Text())

		if text == "" {
			continue
		}

		indent := len(text) - len(strings.TrimLeft(text, " \t"))
		text = strings.TrimSpace(text)

		switch {
		case indent == 0:
			if text != Root+":" {
				return Mapping{}, fmt.Errorf(
					"%s:%d: expected %q, found %q", path, line, Root+":", text)
			}
			seenRoot = true

		case strings.HasPrefix(text, "- "):
			if node == "" {
				return Mapping{}, fmt.Errorf(
					"%s:%d: %q is listed under no node", path, line, value(text[2:]))
			}

			feature := value(text[2:])
			if feature == "" {
				return Mapping{}, fmt.Errorf("%s:%d: a feature with no name", path, line)
			}

			out.Entries = append(out.Entries, Entry{Node: node, Feature: feature, Line: line})

		case strings.HasSuffix(text, ":"):
			if !seenRoot {
				return Mapping{}, fmt.Errorf(
					"%s:%d: %q comes before %q", path, line, text, Root+":")
			}

			node = value(strings.TrimSuffix(text, ":"))
			if node == "" {
				return Mapping{}, fmt.Errorf("%s:%d: a node with no name", path, line)
			}

			out.Nodes = append(out.Nodes, node)

		default:
			return Mapping{}, fmt.Errorf(
				"%s:%d: expected a node or a %q item, found %q", path, line, "-", text)
		}
	}

	if err := scanner.Err(); err != nil {
		return Mapping{}, err
	}

	if !seenRoot {
		return Mapping{}, fmt.Errorf("%s: no %q", path, Root+":")
	}

	return out, nil
}

// strip removes a comment, whether it is the whole line or follows a value.
func strip(line string) string {
	if i := strings.Index(line, "#"); i >= 0 {
		if i == 0 || line[i-1] == ' ' || line[i-1] == '\t' {
			line = line[:i]
		}
	}

	return strings.TrimRight(line, " \t")
}

// value reads one written name, with the quotes YAML allows taken off.
func value(s string) string {
	s = strings.TrimSpace(s)

	for _, quote := range []string{`"`, `'`} {
		if len(s) >= 2 && strings.HasPrefix(s, quote) && strings.HasSuffix(s, quote) {
			return s[1 : len(s)-1]
		}
	}

	return s
}
