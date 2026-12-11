package ament

import (
	"os"
	"path/filepath"
	"testing"
)

// cppXML is how a package registers a C++ feature: a pluginlib description
// file naming the class and the base it derives from.
const cppXML = `<library path="lift">
  <class name="elevator/Lift" type="featx_plugin::Lift"
         base_class_type="featx::FeatureBase">
    <description>Raises the shelf.</description>
  </class>
  <class name="elevator/Drop" type="featx_plugin::Drop"
         base_class_type="featx::FeatureBase"/>
</library>
`

// pyXML is the same for a feature written in Python, which py_pluginlib reads
// in the same format with dotted names.
const pyXML = `<library path="py_plugins.boot">
  <class name="py_plugins/Boot" type="py_plugins.boot.Boot"
         base_class_type="featxbinder_py.feature_base.FeatureBase"/>
</library>
`

// prefix builds an install prefix. Each key of plugins is `<group>/<package>`,
// and its value is the description file that package registers; executables
// land in lib/<pkg>/<pkg>.
func prefix(t *testing.T, plugins map[string]string, executables ...string) string {
	t.Helper()

	root := t.TempDir()

	for registration, body := range plugins {
		group, pkg := filepath.Dir(registration), filepath.Base(registration)

		// The description file itself, wherever the package installs it.
		share := filepath.Join(root, "share", pkg)
		if err := os.MkdirAll(share, 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(share, "plugins.xml"), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}

		// The index entry, which only names it, relative to the prefix.
		dir := filepath.Join(root, "share", "ament_index", "resource_index", group)
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
		rel := filepath.Join("share", pkg, "plugins.xml")
		if err := os.WriteFile(filepath.Join(dir, pkg), []byte(rel+"\n"), 0o644); err != nil {
			t.Fatal(err)
		}
	}

	for _, pkg := range executables {
		dir := filepath.Join(root, "lib", pkg)
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, pkg), []byte("#!/bin/sh\n"), 0o755); err != nil {
			t.Fatal(err)
		}
	}

	return root
}

// entryPoints registers a Python feature the other way py_pluginlib allows,
// through setuptools rather than a description file.
func entryPoints(t *testing.T, root, dist, body string) {
	t.Helper()

	dir := filepath.Join(root, "lib", "python3.10", "site-packages", dist+".dist-info")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "entry_points.txt"), []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestClassNameMatchesTheResolversConvention(t *testing.T) {
	cases := map[string]string{
		"lift":        "Lift",
		"to_loading":  "ToLoading",
		"init_checks": "InitChecks",
		"init-checks": "InitChecks",
		"two words":   "TwoWords",
		// The rest of each word is lowercased, as featxcli does, so that the
		// two cannot disagree about whether an implementation exists.
		"RB-1-BASE": "Rb1Base",
		"":          "",
	}

	for feature, want := range cases {
		if got := ClassName(feature); got != want {
			t.Errorf("ClassName(%q) = %q, want %q", feature, got, want)
		}
	}
}

func TestReadFindsPluginsInBothGroups(t *testing.T) {
	root := prefix(t, map[string]string{
		GroupCPP + "/elevator":      cppXML,
		GroupPython + "/py_plugins": pyXML,
	})

	index := Read([]string{root})

	for class, want := range map[string]Registration{
		"Lift": {Package: "elevator", Group: GroupCPP},
		"Drop": {Package: "elevator", Group: GroupCPP},
		"Boot": {Package: "py_plugins", Group: GroupPython},
	} {
		if got := index.Plugins[class]; got != want {
			t.Errorf("Plugins[%q] = %+v, want %+v", class, got, want)
		}
	}
}

// Which group a plugin is in says which language implements it, and a feature
// bound at compile time can only be implemented in the one that compiles.
func TestReadRecordsWhichGroupAPluginCameFrom(t *testing.T) {
	root := prefix(t, map[string]string{
		GroupCPP + "/cpp_pkg":   cppXML,
		GroupPython + "/py_pkg": pyXML,
	})

	index := Read([]string{root})

	if got := index.Plugins["Lift"].Group; got != GroupCPP {
		t.Errorf("Lift group = %q, want %q", got, GroupCPP)
	}
	if got := index.Plugins["Boot"].Group; got != GroupPython {
		t.Errorf("Boot group = %q, want %q", got, GroupPython)
	}
}

func TestReadDropsTheNamespace(t *testing.T) {
	// A feature is resolved by class name, so a package may register under any
	// namespace, and may give no lookup name at all, and still be found.
	root := prefix(t, map[string]string{
		GroupCPP + "/vendor": `<library path="hoist">
  <class type="some_other_ns::Hoist" base_class_type="featx::FeatureBase"/>
</library>
`,
	})

	if _, ok := Read([]string{root}).Plugins["Hoist"]; !ok {
		t.Error("a class in an unexpected namespace was not found")
	}
}

// A package may register plugins of several base classes in one file, and only
// those deriving from featx's own are features.
func TestReadIgnoresAnotherBaseClass(t *testing.T) {
	root := prefix(t, map[string]string{
		GroupCPP + "/mixed": `<class_libraries>
  <library path="lift">
    <class name="elevator/Lift" type="featx_plugin::Lift"
           base_class_type="featx::FeatureBase"/>
  </library>
  <library path="planner">
    <class name="elevator/Planner" type="other::Planner"
           base_class_type="nav2_core::Planner"/>
  </library>
</class_libraries>
`,
	})

	index := Read([]string{root})

	if _, ok := index.Plugins["Lift"]; !ok {
		t.Error("a feature wrapped in <class_libraries> was not found")
	}
	if _, ok := index.Plugins["Planner"]; ok {
		t.Error("a plugin of another base class was counted as a feature")
	}
}

func TestReadSkipsAnUnreadableDescription(t *testing.T) {
	// A marker naming a file that is not there, or not XML, leaves the rest of
	// the workspace readable.
	root := prefix(t, map[string]string{
		GroupCPP + "/broken": "<library path=\"x\"><class\n",
		GroupCPP + "/good":   cppXML,
	})

	index := Read([]string{root})

	if _, ok := index.Plugins["Lift"]; !ok {
		t.Error("a malformed description file stopped the others being read")
	}
}

// py_pluginlib accepts a registration through setuptools as well as through a
// description file, so a model checked against the index alone would report a
// feature that is there as missing.
func TestReadFindsEntryPointRegistrations(t *testing.T) {
	root := prefix(t, nil)

	entryPoints(t, root, "py_plugins-0.0.1", `[console_scripts]
something = py_plugins.cli:main

[`+BasePython+`]
py_plugins/Detach = py_plugins.detach:Detach
`)

	index := Read([]string{root})

	want := Registration{Package: "py_plugins", Group: GroupPython}
	if got := index.Plugins["Detach"]; got != want {
		t.Errorf("Plugins[Detach] = %+v, want %+v", got, want)
	}
	if _, ok := index.Plugins["something"]; ok {
		t.Error("a console script was read as a feature plugin")
	}
}

func TestReadFindsExecutablesOnlyWhenNamedAfterThePackage(t *testing.T) {
	root := prefix(t, nil, "elevator", "navigation")

	// A package whose lib directory holds something else does not count: a
	// manual composition is installed as lib/<pkg>/<pkg>.
	other := filepath.Join(root, "lib", "localization")
	if err := os.MkdirAll(other, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(other, "something_else"), []byte(""), 0o755); err != nil {
		t.Fatal(err)
	}

	index := Read([]string{root})

	for _, want := range []string{"elevator", "navigation"} {
		if !index.Executables[want] {
			t.Errorf("executable %q not found", want)
		}
	}
	if index.Executables["localization"] {
		t.Error("a package with no eponymous executable was counted")
	}
}

func TestReadAcrossPrefixesPrefersTheFirst(t *testing.T) {
	// AMENT_PREFIX_PATH is ordered, and the loader takes the first match, so
	// this must agree with it.
	first := prefix(t, map[string]string{GroupCPP + "/mine": cppXML})
	second := prefix(t, map[string]string{GroupCPP + "/theirs": cppXML})

	if got := Read([]string{first, second}).Plugins["Lift"].Package; got != "mine" {
		t.Errorf("Plugins[Lift].Package = %q, want mine (the first prefix)", got)
	}
}

func TestEmptyDistinguishesNothingBuiltFromNothingFound(t *testing.T) {
	if !Read(nil).Empty() {
		t.Error("an index read from no prefixes should be empty")
	}
	if !Read([]string{t.TempDir()}).Empty() {
		t.Error("an index read from an empty prefix should be empty")
	}

	root := prefix(t, nil, "elevator")
	if Read([]string{root}).Empty() {
		t.Error("an index with an executable is not empty")
	}
}

func TestReadIgnoresAMissingPrefix(t *testing.T) {
	// A stale entry on AMENT_PREFIX_PATH must not stop the rest being read.
	root := prefix(t, map[string]string{GroupCPP + "/pkg": cppXML})

	index := Read([]string{filepath.Join(root, "gone"), root})

	if _, ok := index.Plugins["Lift"]; !ok {
		t.Error("a missing prefix prevented the others being read")
	}
}

func TestPrefixesSplitsThePath(t *testing.T) {
	t.Setenv("AMENT_PREFIX_PATH", "/one"+string(os.PathListSeparator)+"/two")

	got := Prefixes()
	if len(got) != 2 || got[0] != "/one" || got[1] != "/two" {
		t.Errorf("Prefixes() = %v, want [/one /two]", got)
	}

	t.Setenv("AMENT_PREFIX_PATH", "")
	if got := Prefixes(); got != nil {
		t.Errorf("Prefixes() = %v, want nil when unset", got)
	}
}
