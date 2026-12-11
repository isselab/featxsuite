package main

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/isselab/featxsuite/featx-lsp/internal/emit"
)

// paramModel declares one parameter at a grouping, which hands it to the one
// alternative beneath it. The specification is therefore for to_loading, and
// its destination is navigation, the package that builds to_loading.
const paramModel = `RB-1-BASE:
    xor navigation : flag {static early} ?
        vel_max : double (1.6) bounds<0.0, 3.0>
        to_loading : flag {dynamic late}
    boot : flag {static late}
`

// ownedModel declares a parameter on a plain flag, which keeps it.
const ownedModel = `RB-1-BASE:
    navigation : flag {static early} ?
        vel_max : double (1.6) bounds<0.0, 3.0>
`

const paramConfigs = `navigation true {static early}
vel_max true
to_loading false {dynamic late}
boot false {static late}
`

// model writes a lint-clean model and configuration, and returns the model.
func model(t *testing.T, src, configs string) string {
	t.Helper()

	dir := t.TempDir()
	write(t, dir, "configs.ftx", configs)
	return write(t, dir, "features.ftx", src)
}

// pkg creates a destination package directory with the given build files.
func pkg(t *testing.T, into, name string, files map[string]string) string {
	t.Helper()

	dir := filepath.Join(into, name)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	for file, body := range files {
		write(t, dir, file, body)
	}
	return dir
}

func sync(t *testing.T, into string, write bool, paths ...string) (int, string, string) {
	t.Helper()

	var out, errOut bytes.Buffer
	code := runSync(paths, into, write, &out, &errOut)
	return code, out.String(), errOut.String()
}

func TestSyncCreatesThenLeavesAlone(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"><name>navigation</name></package>\n",
		"CMakeLists.txt": "project(navigation)\ngenerate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	code, stdout, stderr := sync(t, into, true, path)
	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstdout:\n%s\nstderr:\n%s", code, stdout, stderr)
	}
	if !strings.Contains(stdout, "created") {
		t.Errorf("stdout does not report a creation:\n%s", stdout)
	}

	body, err := os.ReadFile(filepath.Join(dest, "config", "to_loading_params.yaml"))
	if err != nil {
		t.Fatalf("specification was not written: %v", err)
	}
	for _, want := range []string{"to_loading:", "vel_max:", "type: double", "bounds<>: [0.0, 3.0]"} {
		if !strings.Contains(string(body), want) {
			t.Errorf("written specification lacks %q:\n%s", want, body)
		}
	}

	// A second run must not churn the file.
	if _, stdout, _ = sync(t, into, true, path); !strings.Contains(stdout, "unchanged") {
		t.Errorf("second run does not report unchanged:\n%s", stdout)
	}
}

func TestSyncRewritesAHandEditedFile(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"><name>navigation</name></package>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	sync(t, into, true, path)

	target := filepath.Join(dest, "config", "to_loading_params.yaml")
	original, err := os.ReadFile(target)
	if err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Dir(target), "to_loading_params.yaml", "vel_max: nonsense\n")

	code, stdout, _ := sync(t, into, true, path)
	if code != 0 {
		t.Fatalf("exit = %d, want 0", code)
	}
	if !strings.Contains(stdout, "updated") {
		t.Errorf("stdout does not report an update:\n%s", stdout)
	}

	body, _ := os.ReadFile(target)
	if !bytes.Equal(body, original) {
		t.Errorf("hand edit was not reverted:\n%s", body)
	}
}

func TestSyncDryRunWritesNothing(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"><name>navigation</name></package>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	code, stdout, _ := sync(t, into, false, path)
	if code != 0 {
		t.Fatalf("exit = %d, want 0", code)
	}
	if !strings.Contains(stdout, "would create") {
		t.Errorf("dry run does not say what it would do:\n%s", stdout)
	}
	if _, err := os.Stat(filepath.Join(dest, "config")); !os.IsNotExist(err) {
		t.Error("dry run created the config directory")
	}
}

func TestSyncReportsAMissingPackage(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir() // nothing in it

	code, stdout, _ := sync(t, into, true, path)

	if code != 1 {
		t.Errorf("exit = %d, want 1 so a build notices", code)
	}
	if !strings.Contains(stdout, "no package") || !strings.Contains(stdout, "to_loading") {
		t.Errorf("stdout does not name the undeliverable flag:\n%s", stdout)
	}
}

func TestSyncIgnoresADirectoryWithoutAPackageXML(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	pkg(t, into, "navigation", map[string]string{"README.md": "not a package\n"})

	code, stdout, _ := sync(t, into, true, path)

	if code != 1 {
		t.Errorf("exit = %d, want 1: a bare directory is not a package", code)
	}
	if !strings.Contains(stdout, "no package") {
		t.Errorf("stdout treats a bare directory as a destination:\n%s", stdout)
	}
}

func TestSyncAdvisesTheBuildHookOnlyWhenAbsent(t *testing.T) {
	path := model(t, paramModel, paramConfigs)

	t.Run("cmake without the hook", func(t *testing.T) {
		into := t.TempDir()
		pkg(t, into, "navigation", map[string]string{
			"package.xml":    "<package format=\"3\"/>\n",
			"CMakeLists.txt": "project(navigation)\n",
		})

		_, stdout, _ := sync(t, into, true, path)
		for _, want := range []string{"generate_parameter_library(", "target_link_libraries", "<depend>"} {
			if !strings.Contains(stdout, want) {
				t.Errorf("advice lacks %q:\n%s", want, stdout)
			}
		}
	})

	t.Run("python without the hook", func(t *testing.T) {
		into := t.TempDir()
		pkg(t, into, "navigation", map[string]string{
			"package.xml": "<package format=\"3\"/>\n",
			"setup.py":    "from setuptools import setup\n",
		})

		_, stdout, _ := sync(t, into, true, path)
		if !strings.Contains(stdout, "generate_parameter_module") {
			t.Errorf("a python package was given cmake advice:\n%s", stdout)
		}
	})

	t.Run("hook already present", func(t *testing.T) {
		into := t.TempDir()
		pkg(t, into, "navigation", map[string]string{
			"package.xml":    "<package format=\"3\"/>\n",
			"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
		})

		_, stdout, _ := sync(t, into, true, path)
		if strings.Contains(stdout, "does not build its specification") {
			t.Errorf("advice given for a package that already has the hook:\n%s", stdout)
		}
	})
}

func TestSyncRejectsABadDestination(t *testing.T) {
	path := model(t, paramModel, paramConfigs)

	t.Run("missing -into", func(t *testing.T) {
		if code, _, stderr := sync(t, "", true, path); code != 2 {
			t.Errorf("exit = %d, want 2; stderr: %s", code, stderr)
		}
	})

	t.Run("-into is not a directory", func(t *testing.T) {
		if code, _, stderr := sync(t, filepath.Join(t.TempDir(), "nope"), true, path); code != 2 {
			t.Errorf("exit = %d, want 2; stderr: %s", code, stderr)
		}
	})

	t.Run("no files", func(t *testing.T) {
		if code, _, stderr := sync(t, t.TempDir(), true); code != 2 {
			t.Errorf("exit = %d, want 2; stderr: %s", code, stderr)
		}
	})
}

func TestSyncRefusesAModelThatWouldNotLint(t *testing.T) {
	// to_loading requires a feature that the model never declares.
	broken := `RB-1-BASE:
    xor navigation : flag {static early} ?
        vel_max : double (1.6) bounds<0.0, 3.0>
        to_loading : flag {dynamic late}
            [nonexistent]
`
	path := model(t, broken, paramConfigs)
	into := t.TempDir()
	pkg(t, into, "navigation", map[string]string{"package.xml": "<package format=\"3\"/>\n"})

	code, _, stderr := sync(t, into, true, path)

	if code != 1 {
		t.Errorf("exit = %d, want 1: a model with errors must not be delivered", code)
	}
	if stderr == "" {
		t.Error("nothing explained why the model was rejected")
	}
	if _, err := os.Stat(filepath.Join(into, "navigation", "config")); !os.IsNotExist(err) {
		t.Error("a rejected model still wrote its specification")
	}
}

func TestSyncSkipsAConfigurationFile(t *testing.T) {
	dir := t.TempDir()
	configs := write(t, dir, "configs.ftx", paramConfigs)
	into := t.TempDir()

	// A configuration declares no parameters, so there is nothing to deliver.
	if code, _, stderr := sync(t, into, true, configs); code != 2 {
		t.Errorf("exit = %d, want 2; stderr: %s", code, stderr)
	}
}

func TestSyncFindsThePackageOfTheEnclosingFeature(t *testing.T) {
	// to_loading is not a package: it is a plugin inside navigation, which
	// is. The specification must land there rather than be reported missing.
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	code, stdout, _ := sync(t, into, true, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstdout:\n%s", code, stdout)
	}
	if _, err := os.Stat(filepath.Join(dest, "config", "to_loading_params.yaml")); err != nil {
		t.Errorf("specification did not land in the enclosing package: %v", err)
	}
}

func TestSyncLeavesAPlainNodesParametersWithIt(t *testing.T) {
	// navigation has no grouping here, so it keeps its own parameter.
	path := model(t, ownedModel, "navigation true {static early}\nvel_max on\n")
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/navigation_params.yaml)\n",
	})

	code, stdout, _ := sync(t, into, true, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstdout:\n%s", code, stdout)
	}
	body, err := os.ReadFile(filepath.Join(dest, "config", "navigation_params.yaml"))
	if err != nil {
		t.Fatalf("specification was not written for the flag itself: %v", err)
	}
	if !strings.Contains(string(body), "navigation:") {
		t.Errorf("specification is not keyed on navigation:\n%s", body)
	}
}

func TestSyncNamesTheTargetInItsAdvice(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "project(navigation)\n",
	})

	_, stdout, _ := sync(t, into, true, path)

	// A flag is built as a target of its own name, so the advice can say so
	// instead of leaving a placeholder.
	if !strings.Contains(stdout, "target_link_libraries(to_loading to_loading_parameters)") {
		t.Errorf("advice does not name the target:\n%s", stdout)
	}
}

// generated writes a specification carrying the marker, as a previous run
// would have left it.
func generated(t *testing.T, dir, name, body string) string {
	t.Helper()
	return write(t, dir, name, emit.Preamble+body)
}

func TestSyncPrunesItsOwnStaleSpecifications(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	sync(t, into, true, path)

	// A parameter that was attributed elsewhere left this behind.
	config := filepath.Join(dest, "config")
	orphan := generated(t, config, "navigation_params.yaml", "navigation:\n  vel_max:\n")

	code, stdout, _ := sync(t, into, true, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0\nstdout:\n%s", code, stdout)
	}
	if !strings.Contains(stdout, "removed") {
		t.Errorf("stdout does not report the removal:\n%s", stdout)
	}
	if _, err := os.Stat(orphan); !os.IsNotExist(err) {
		t.Error("the stale specification was not removed")
	}
	// What the model does ask for must survive.
	if _, err := os.Stat(filepath.Join(config, "to_loading_params.yaml")); err != nil {
		t.Errorf("a live specification was removed: %v", err)
	}
}

func TestSyncLeavesSchemasItDidNotWrite(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	sync(t, into, true, path)

	// A package may keep parameter schemas of its own. Matching the filename
	// is not enough to claim one.
	config := filepath.Join(dest, "config")
	mine := write(t, config, "handwritten_params.yaml", "something:\n  of_my_own:\n")

	code, stdout, _ := sync(t, into, true, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0", code)
	}
	if _, err := os.Stat(mine); err != nil {
		t.Errorf("a hand-written schema was removed: %v\nstdout:\n%s", err, stdout)
	}
}

func TestSyncDryRunPrunesNothing(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	dest := pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	sync(t, into, true, path)
	orphan := generated(t, filepath.Join(dest, "config"), "navigation_params.yaml", "navigation:\n")

	code, stdout, _ := sync(t, into, false, path)

	if code != 0 {
		t.Fatalf("exit = %d, want 0", code)
	}
	if !strings.Contains(stdout, "would remove") {
		t.Errorf("dry run does not say what it would remove:\n%s", stdout)
	}
	if _, err := os.Stat(orphan); err != nil {
		t.Error("dry run removed the file")
	}
}

func TestSyncPrunesAcrossPackages(t *testing.T) {
	path := model(t, paramModel, paramConfigs)
	into := t.TempDir()
	pkg(t, into, "navigation", map[string]string{
		"package.xml":    "<package format=\"3\"/>\n",
		"CMakeLists.txt": "generate_parameter_library(p config/to_loading_params.yaml)\n",
	})

	// A parameter that moved between packages leaves its old file in a package
	// this run never writes to, so pruning cannot look only where it writes.
	elsewhere := pkg(t, into, "elevator", map[string]string{
		"package.xml": "<package format=\"3\"/>\n",
	})
	config := filepath.Join(elsewhere, "config")
	if err := os.MkdirAll(config, 0o755); err != nil {
		t.Fatal(err)
	}
	orphan := generated(t, config, "lift_params.yaml", "lift:\n  height:\n")

	sync(t, into, true, path)

	if _, err := os.Stat(orphan); !os.IsNotExist(err) {
		t.Error("a stale specification in another package was not removed")
	}
}
