package main

import (
	"strings"
	"testing"

	"github.com/isselab/featxsuite/featx-lsp/internal/ament"
	"github.com/isselab/featxsuite/featx-lsp/internal/ftx"
)

// index builds what a built workspace would report, without touching disk.
// Plugins listed here are C++; pyIndex builds the rclpy equivalent.
func index(plugins []string, executables ...string) ament.Index {
	return indexIn(ament.GroupCPP, plugins, executables...)
}

func pyIndex(plugins []string, executables ...string) ament.Index {
	return indexIn(ament.GroupPython, plugins, executables...)
}

func indexIn(group string, plugins []string, executables ...string) ament.Index {
	i := ament.Index{
		Plugins:     map[string]ament.Registration{},
		Executables: map[string]bool{},
		Prefixes:    []string{"/fake"},
	}
	for _, p := range plugins {
		i.Plugins[p] = ament.Registration{Package: "somepkg", Group: group}
	}
	for _, e := range executables {
		i.Executables[e] = true
	}
	return i
}

func check(t *testing.T, src string, i ament.Index) []string {
	t.Helper()

	var out []string
	for _, d := range checkImplementations(ftx.Parse(src), i) {
		out = append(out, d.Message)
	}
	return out
}

const implModel = `RB-1-BASE:
    xor elevator : flag {static early} ?
        max_height : double (2.0) bounds<0.0, 4.0>
        lift : flag {dynamic late}
    boot : flag {static late}
`

func TestImplementationsSatisfiedByTheRightMechanism(t *testing.T) {
	// elevator is static early, so an executable; lift and boot are loaded, so
	// plugins.
	got := check(t, implModel, index([]string{"Lift", "Boot"}, "elevator"))

	if len(got) != 0 {
		t.Errorf("a fully implemented model reported: %v", got)
	}
}

func TestImplementationsStaticEarlyNeedsAnExecutableNotAComponent(t *testing.T) {
	// Registering a plugin called Elevator does not make it bindable: it is
	// compiled into a manual composition and launched, never loaded.
	got := check(t, implModel, index([]string{"Elevator", "Lift", "Boot"}))

	if len(got) != 1 {
		t.Fatalf("want one finding for elevator, got %v", got)
	}
	if !strings.Contains(got[0], "elevator") || !strings.Contains(got[0], "executable") {
		t.Errorf("finding does not explain what is missing: %q", got[0])
	}
}

func TestImplementationsLoadedFeatureNeedsAPluginNotAnExecutable(t *testing.T) {
	// The converse: an executable named lift is not something featx load can
	// bind.
	got := check(t, implModel, index(nil, "elevator", "lift", "boot"))

	if len(got) != 2 {
		t.Fatalf("want findings for lift and boot, got %v", got)
	}
	for _, message := range got {
		if !strings.Contains(message, "no feature plugin is registered") {
			t.Errorf("finding does not say a plugin is missing: %q", message)
		}
	}
}

// The name is the only link between a feature and its implementation, so a
// class named anything else leaves the feature unimplemented.
func TestImplementationsReportTheClassNameItLookedFor(t *testing.T) {
	got := check(t, `RB-1-BASE:
    to_loading : flag {dynamic late}
`, index([]string{"Toloading"}))

	if len(got) != 1 {
		t.Fatalf("want one finding, got %v", got)
	}
	if !strings.Contains(got[0], `"ToLoading"`) {
		t.Errorf("finding does not name the expected class: %q", got[0])
	}
}

// A typed feature is a parameter of the flag that encloses it. There is no
// code to look for, and demanding one would make every parameter an error.
func TestImplementationsIgnoreTypedFeatures(t *testing.T) {
	got := check(t, `RB-1-BASE:
    elevator : flag {static early} ?
        max_height : double (2.0)
        label : string (fast)
        offsets : double_array (0.0, 0.0)
        verbose : bool (true)
        retries : int (3)
`, index(nil, "elevator"))

	if len(got) != 0 {
		t.Errorf("a parameter was asked for an implementation: %v", got)
	}
}

// The root is the model's name, not a feature: nothing binds or implements it.
func TestImplementationsIgnoreTheRoot(t *testing.T) {
	got := check(t, `RB-1-BASE:
    elevator : flag {static early} ?
`, index(nil, "elevator"))

	for _, message := range got {
		if strings.Contains(message, "RB-1-BASE") {
			t.Errorf("the root was treated as a feature: %q", message)
		}
	}
}

func TestImplementationsCheckEveryDepth(t *testing.T) {
	got := check(t, `RB-1-BASE:
    xor navigation : flag {static early} ?
        to_loading : flag {dynamic late}
    localization : flag {static late}
        pose : flag {static late}
`, index(nil, "navigation"))

	// to_loading, localization and pose are all unimplemented here.
	if len(got) != 3 {
		t.Errorf("want three findings across the tree, got %v", got)
	}
}

func TestImplementationsAreErrorsNotWarnings(t *testing.T) {
	for _, d := range checkImplementations(ftx.Parse(implModel), index(nil)) {
		if d.Severity != ftx.SeverityError {
			t.Errorf("severity = %v, want error: %s", d.Severity, d.Message)
		}
		// The finding has to point somewhere, or an editor cannot place it.
		if d.Range.Line == 0 && d.Range.StartChar == 0 {
			t.Errorf("finding has no position: %s", d.Message)
		}
	}
}

func TestImplementationsSkipAConfiguration(t *testing.T) {
	// A configuration declares no features, so there is nothing to look up.
	got := check(t, "elevator true {static early}\nlift * {dynamic late}\n", index(nil))

	if len(got) != 0 {
		t.Errorf("a configuration produced findings: %v", got)
	}
}

// A feature bound static and early is absent from the binary when deselected,
// which is the preprocessor's doing. rclpy has no compile step, so it cannot
// deliver that however the package is arranged.
func TestImplementationsRejectStaticEarlyImplementedInPython(t *testing.T) {
	got := check(t, `RB-1-BASE:
    gripper : flag {static early} ?
`, pyIndex([]string{"Gripper"}))

	if len(got) != 1 {
		t.Fatalf("want one finding, got %v", got)
	}
	for _, want := range []string{"rclpy", "static late", "rclcpp"} {
		if !strings.Contains(got[0], want) {
			t.Errorf("finding does not mention %q: %q", want, got[0])
		}
	}
}

// An ament_python console script named after its package lands exactly where a
// manual composition is looked for, so the executable existing must not be
// taken as the feature being bindable at compile time.
func TestImplementationsRejectPythonStaticEarlyEvenWithAnExecutable(t *testing.T) {
	i := pyIndex([]string{"Gripper"}, "gripper")

	got := check(t, `RB-1-BASE:
    gripper : flag {static early} ?
`, i)

	if len(got) != 1 {
		t.Fatalf("an executable masked the finding: %v", got)
	}
	if !strings.Contains(got[0], "rclpy") {
		t.Errorf("wrong finding reported: %q", got[0])
	}
}

// The rule is about compile-time binding only. Python is a first-class choice
// for everything bound at runtime.
func TestImplementationsAllowPythonForEveryOtherBinding(t *testing.T) {
	got := check(t, `RB-1-BASE:
    boot : flag {static late}
    probe : flag {dynamic early}
    detach : flag {dynamic late}
`, pyIndex([]string{"Boot", "Probe", "Detach"}))

	if len(got) != 0 {
		t.Errorf("a runtime-bound python feature was rejected: %v", got)
	}
}

// And C++ remains fine for static early, which is the whole point.
func TestImplementationsAllowCppStaticEarly(t *testing.T) {
	i := index([]string{"Gripper"}, "gripper")

	if got := check(t, `RB-1-BASE:
    gripper : flag {static early} ?
`, i); len(got) != 0 {
		t.Errorf("a C++ manual composition was rejected: %v", got)
	}
}
