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
//	  startup:
//	    language: rclpy
//	    features:
//	      - startup
//	      - init_checks
//	      - boot
//
// A node is a list of features, or - when its features are not written in the
// default language - a "language:" and a "features:" holding that same list.
// Only those two shapes are read. The file is a list of names under a list of
// names, and a reader of its own is less than a YAML dependency would be: it
// reports a line a person can go and look at, which is the only thing a
// general parser would add here.
package mapping

import (
	"bufio"
	"fmt"
	"os"
	"strings"
)

// Root is the key the nodes sit under.
const Root = "nodes"

// The keys a node may carry instead of listing its features directly.
const (
	KeyLanguage = "language"
	KeyFeatures = "features"
)

// The languages a node's features can be written in. They are named after the
// client library the host uses, which is also how `featx load` reports a
// binding, so one word means the same thing everywhere.
const (
	Cpp    = "rclcpp"
	Python = "rclpy"
)

// Default is the language of a node that does not name one. C++ is the
// default because featxbinder's host is the one a `static early` feature can
// be compiled into; rclpy cannot host those at all.
const Default = Cpp

// Languages lists what may be written, for a message that has to name them.
var Languages = []string{Cpp, Python}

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

	// Langs is the language of every node in Nodes, the ones that named none
	// included: a reader asking what to generate should never have to know
	// what the default is.
	Langs map[string]string
}

// LanguageOf reports the language a node's features are written in. A node the
// mapping does not name reads as the default, since that is what a generator
// would use were it added.
func (m Mapping) LanguageOf(node string) string {
	if lang, ok := m.Langs[node]; ok {
		return lang
	}

	return Default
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

	out := Mapping{Path: path, Langs: map[string]string{}}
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

		case isKey(text, KeyFeatures):
			// The list that follows is this node's, so there is nothing to
			// record here; saying it is how a node also names its language.
			if node == "" {
				return Mapping{}, fmt.Errorf(
					"%s:%d: %q is under no node", path, line, KeyFeatures+":")
			}

			if rest := keyValue(text, KeyFeatures); rest != "" {
				return Mapping{}, fmt.Errorf(
					"%s:%d: %q must list its features one per line, not %q",
					path, line, KeyFeatures+":", rest)
			}

		case isKey(text, KeyLanguage):
			if node == "" {
				return Mapping{}, fmt.Errorf(
					"%s:%d: %q is under no node", path, line, KeyLanguage+":")
			}

			if _, named := out.Langs[node]; named {
				return Mapping{}, fmt.Errorf(
					"%s:%d: node %q already named its language; it has one",
					path, line, node)
			}

			lang := keyValue(text, KeyLanguage)
			if !known(lang) {
				return Mapping{}, fmt.Errorf(
					"%s:%d: node %q is written in %q, which is not one of %s",
					path, line, node, lang, strings.Join(Languages, ", "))
			}

			out.Langs[node] = lang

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

	// Every node gets a language, so that nothing downstream repeats the
	// choice of default.
	for _, n := range out.Nodes {
		if _, named := out.Langs[n]; !named {
			out.Langs[n] = Default
		}
	}

	return out, nil
}

// isKey reports whether a line writes the given key, as `key:` or `key: value`.
//
// A node named `language` or `features` is unreachable because of this, which
// is the price of reading the file without a YAML parser: indentation alone
// would tell a key from a node, and this reader deliberately does not count
// it. Both words are poor node names anyway, and Read says so rather than
// quietly reading one as a key.
func isKey(text, key string) bool {
	rest, found := strings.CutPrefix(text, key)
	if !found {
		return false
	}

	return strings.HasPrefix(strings.TrimLeft(rest, " \t"), ":")
}

// keyValue is what a key line says, empty when it says nothing.
func keyValue(text, key string) string {
	rest := strings.TrimPrefix(text, key)
	rest = strings.TrimLeft(rest, " \t")

	return value(strings.TrimPrefix(rest, ":"))
}

// known reports whether a language is one this suite can generate and host.
func known(lang string) bool {
	for _, candidate := range Languages {
		if lang == candidate {
			return true
		}
	}

	return false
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
