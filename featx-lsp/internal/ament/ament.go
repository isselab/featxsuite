// Package ament reads what a built workspace says it provides.
//
// This is the only part of featx-lsp that looks outside the .ftx files. It
// exists so that a feature declared in a model can be checked against the
// implementation that is supposed to exist for it, which is otherwise only
// discovered when `featx load` fails at runtime.
//
// What it reads is the install space, not the sources: a feature's plugin
// announces itself through the ament resource index when its package is built
// and installed, and a feature bound early is an executable in a package's lib
// directory. Nothing here can say anything useful about a workspace that has
// not been built.
package ament

import (
	"encoding/xml"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

// The resource index types the two plugin systems register a feature under.
// Each is named after the package owning the base class the plugin derives
// from, which is how pluginlib and py_pluginlib both key their entries. Which
// one a plugin is in says which language implements it, and that is not only
// informative: a feature bound at compile time can only be implemented in the
// language that has a compile step.
const (
	GroupCPP    = "featxbinder__pluginlib__plugin"
	GroupPython = "featxbinder_py__py_pluginlib__plugin"
)

// The base class a feature's plugin derives from, in each language. One
// description file may register plugins of several base classes, so this is
// what picks the features out of them.
const (
	BaseCPP    = "featx::FeatureBase"
	BasePython = "featxbinder_py.feature_base.FeatureBase"
)

// Groups are the registrations Read looks for, each with the base class its
// plugins must derive from.
var Groups = []struct{ Name, Base string }{
	{GroupCPP, BaseCPP},
	{GroupPython, BasePython},
}

// Registration is where one plugin came from.
type Registration struct {
	Package string
	Group   string
}

// Index is what a set of install prefixes provides.
type Index struct {
	// Plugins maps a registered class name, without its namespace or module,
	// to where it was registered. The rest of the name is dropped because that
	// is how a feature is resolved: by class name alone.
	Plugins map[string]Registration

	// Executables holds the packages that install an executable named after
	// themselves, which is the shape a feature bound static and early takes.
	Executables map[string]bool

	// Prefixes are where this was read from, for reporting.
	Prefixes []string
}

// Empty reports whether nothing was found at all, which means the workspace is
// unbuilt or unsourced rather than that every feature is unimplemented.
func (i Index) Empty() bool {
	return len(i.Plugins) == 0 && len(i.Executables) == 0
}

// record keeps the first registration of a class, as the loader does: the
// first prefix on the path wins.
func (i Index) record(class, pkg, group string) {
	if class == "" {
		return
	}

	if _, seen := i.Plugins[class]; !seen {
		i.Plugins[class] = Registration{Package: pkg, Group: group}
	}
}

// Prefixes returns the install prefixes on AMENT_PREFIX_PATH, nearest first.
func Prefixes() []string {
	raw := os.Getenv("AMENT_PREFIX_PATH")
	if raw == "" {
		return nil
	}

	var out []string
	for _, p := range strings.Split(raw, string(os.PathListSeparator)) {
		if p != "" {
			out = append(out, p)
		}
	}
	return out
}

// Read collects what the given prefixes provide.
func Read(prefixes []string) Index {
	index := Index{
		Plugins:     map[string]Registration{},
		Executables: map[string]bool{},
		Prefixes:    prefixes,
	}

	for _, prefix := range prefixes {
		for _, group := range Groups {
			readGroup(index, prefix, group.Name, group.Base)
		}

		readEntryPoints(index, prefix)
		readExecutables(index, prefix)
	}

	return index
}

// readGroup records every plugin every package registered in one group.
//
// An index entry does not hold the classes: it names the description files
// that do, by a path relative to the install prefix, which is pluginlib's
// arrangement and the one py_pluginlib followed.
func readGroup(index Index, prefix, group, base string) {
	dir := filepath.Join(prefix, "share", "ament_index", "resource_index", group)

	entries, err := os.ReadDir(dir)
	if err != nil {
		return
	}

	for _, entry := range entries {
		if entry.IsDir() {
			continue
		}

		body, err := os.ReadFile(filepath.Join(dir, entry.Name()))
		if err != nil {
			continue
		}

		for _, rel := range descriptionFiles(string(body)) {
			for _, class := range classesIn(filepath.Join(prefix, rel), base) {
				// The entry is named after the package that registered it.
				index.record(class, entry.Name(), group)
			}
		}
	}
}

// descriptionFiles are the paths one index entry names. pluginlib separates
// several with a semicolon, and a package writing its marker by hand may use a
// line each, so both are read.
func descriptionFiles(body string) []string {
	var out []string

	for _, line := range strings.Split(strings.ReplaceAll(body, ";", "\n"), "\n") {
		if line = strings.TrimSpace(line); line != "" && !strings.HasPrefix(line, "#") {
			out = append(out, line)
		}
	}

	return out
}

// description mirrors a pluginlib description file, whose root element is
// either a <library> or a <class_libraries> wrapping several of them.
type description struct {
	XMLName xml.Name

	Classes   []pluginClass `xml:"class"`
	Libraries []struct {
		Classes []pluginClass `xml:"class"`
	} `xml:"library"`
}

type pluginClass struct {
	Name string `xml:"name,attr"`
	Type string `xml:"type,attr"`
	Base string `xml:"base_class_type,attr"`
}

// classesIn returns the class names a description file declares for one base
// class, as the loader would look them up.
func classesIn(path, base string) []string {
	body, err := os.ReadFile(path)
	if err != nil {
		return nil
	}

	var doc description
	if err := xml.Unmarshal(body, &doc); err != nil {
		return nil
	}

	// Only one of the two is ever filled: which depends on the root element.
	declared := doc.Classes
	for _, library := range doc.Libraries {
		declared = append(declared, library.Classes...)
	}

	var out []string

	for _, class := range declared {
		if strings.TrimSpace(class.Base) != base {
			continue
		}

		// A plugin is looked up by its name, or by its type where the
		// registration gives none.
		lookup := strings.TrimSpace(class.Name)
		if lookup == "" {
			lookup = strings.TrimSpace(class.Type)
		}

		if name := classOf(lookup); name != "" {
			out = append(out, name)
		}
	}

	return out
}

// readEntryPoints records the Python features registered through setuptools
// entry points rather than a description file.
//
// py_pluginlib accepts either, so a model checked against the index alone
// would report a feature that is there as missing. The group a registration
// sits in is named after the base class, which is how py_pluginlib reads them.
func readEntryPoints(index Index, prefix string) {
	patterns := []string{
		filepath.Join(prefix, "lib", "python3*", "site-packages", "*.dist-info", "entry_points.txt"),
		filepath.Join(prefix, "lib", "python3*", "site-packages", "*.egg-info", "entry_points.txt"),
	}

	for _, pattern := range patterns {
		paths, err := filepath.Glob(pattern)
		if err != nil {
			continue
		}

		for _, path := range paths {
			body, err := os.ReadFile(path)
			if err != nil {
				continue
			}

			pkg := distName(filepath.Dir(path))

			for _, class := range entryPointClasses(string(body), BasePython) {
				index.record(class, pkg, GroupPython)
			}
		}
	}
}

// distName is the package a dist-info or egg-info directory belongs to.
func distName(dir string) string {
	name := filepath.Base(dir)
	name = strings.TrimSuffix(name, ".dist-info")
	name = strings.TrimSuffix(name, ".egg-info")

	// A dist-info directory carries the version after a hyphen; a package's
	// own name is spelled with underscores there.
	if i := strings.Index(name, "-"); i >= 0 {
		name = name[:i]
	}

	return name
}

// entryPointClasses reads the names registered in one group of an
// entry_points.txt, which is an INI file with a section per group.
func entryPointClasses(body, group string) []string {
	var out []string
	inGroup := false

	for _, raw := range strings.Split(body, "\n") {
		line := strings.TrimSpace(raw)

		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}

		if strings.HasPrefix(line, "[") && strings.HasSuffix(line, "]") {
			inGroup = strings.TrimSpace(line[1:len(line)-1]) == group
			continue
		}

		if !inGroup {
			continue
		}

		// `lookup_name = module:Class`, where the name is what the loader
		// looks the plugin up by.
		name, sep, _ := cut(line, "=")
		if sep == "" {
			continue
		}

		if class := classOf(strings.TrimSpace(name)); class != "" {
			out = append(out, class)
		}
	}

	return out
}

// classOf is the class name a lookup name ends in.
//
// A plugin is looked up as `package/Class`, and its type carries a namespace
// in C++ or a module path in Python. What identifies a feature is the class
// alone: the package providing it is discovered rather than declared, and the
// namespace it was registered under is a convention.
func classOf(lookup string) string {
	tail := lookup

	if i := strings.LastIndex(tail, "/"); i >= 0 {
		tail = tail[i+1:]
	}
	if i := strings.LastIndex(tail, "::"); i >= 0 {
		tail = tail[i+2:]
	}
	if i := strings.LastIndex(tail, "."); i >= 0 {
		tail = tail[i+1:]
	}

	return strings.TrimSpace(tail)
}

// readExecutables records packages installing an executable of their own name,
// which is where ros2 run looks and so where a manual composition lands.
func readExecutables(index Index, prefix string) {
	lib := filepath.Join(prefix, "lib")

	entries, err := os.ReadDir(lib)
	if err != nil {
		return
	}

	for _, entry := range entries {
		if !entry.IsDir() {
			continue
		}

		pkg := entry.Name()
		if info, err := os.Stat(filepath.Join(lib, pkg, pkg)); err == nil && !info.IsDir() {
			index.Executables[pkg] = true
		}
	}
}

var separators = regexp.MustCompile(`[\s_-]+`)

// ClassName is the class a feature's implementation must be called.
//
// It matches what featxcli does when it resolves a feature, including
// lowercasing the rest of each word, so that the two cannot disagree about
// whether an implementation exists.
func ClassName(feature string) string {
	var sb strings.Builder

	for _, word := range separators.Split(feature, -1) {
		if word == "" {
			continue
		}
		sb.WriteString(strings.ToUpper(word[:1]))
		sb.WriteString(strings.ToLower(word[1:]))
	}

	return sb.String()
}

// cut is strings.Cut, kept local so the package builds on the Go version in
// go.mod without relying on a newer standard library.
func cut(s, sep string) (before, found, after string) {
	if i := strings.Index(s, sep); i >= 0 {
		return s[:i], sep, s[i+len(sep):]
	}
	return s, "", ""
}
