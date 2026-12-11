// Command featx-lsp is a Language Server Protocol server for the FeatX
// feature-modelling DSL (.ftx). It speaks LSP over stdin and stdout, so logs
// go to stderr to keep the protocol stream clean.
//
// With -lint it instead checks the files or directories named on the command
// line and exits, which is the form to use from a terminal, a pre-commit hook
// or CI:
//
//	featx-lsp -lint featxcli/featxcli/model
package main

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"os"

	"github.com/isselab/featxsuite/featx-lsp/internal/jsonrpc"
	"github.com/isselab/featxsuite/featx-lsp/internal/server"
)

type options struct {
	version bool
	quiet   bool
	lint    bool
	impls   bool
	emit    bool
	params  bool
	sync    bool
	mapping string
	into    string
	write   bool
	paths   []string
}

// parseFlags reads the command line. It is separate from main so that the
// accepted flags can be tested: a flag an LSP client passes but the server
// rejects kills the process before it serves anything, and the client sees
// only a broken pipe.
func parseFlags(name string, args []string, out io.Writer) (options, error) {
	fs := flag.NewFlagSet(name, flag.ContinueOnError)
	fs.SetOutput(out)

	var o options
	fs.BoolVar(&o.version, "version", false, "print the version and exit")
	fs.BoolVar(&o.quiet, "quiet", false, "discard logs instead of writing them to stderr")
	fs.BoolVar(&o.lint, "lint", false, "check the named .ftx files or directories and exit")
	fs.BoolVar(&o.impls, "implementations", false,
		"with -lint, also check that each flag has an implementation in the sourced workspace")
	fs.StringVar(&o.mapping, "mapping", "",
		"with -lint, also check the model against a feature-node mapping file")
	fs.BoolVar(&o.emit, "emit", false, "render the named .ftx files as featx JSON and exit")
	fs.BoolVar(&o.params, "params", false,
		"render a model's typed parameters as generate_parameter_library YAML and exit")
	fs.BoolVar(&o.sync, "sync", false,
		"deliver a model's parameter specifications into the packages that implement its flags")
	fs.StringVar(&o.into, "into", "",
		"with -sync, the directory holding the feature packages")
	fs.BoolVar(&o.write, "w", false,
		"with -emit, -params or -sync, write files instead of only reporting")

	// LSP clients append a transport flag when they launch a server. stdio is
	// the only transport this one speaks, so the flag is accepted and ignored.
	fs.Bool("stdio", false, "accepted and ignored: stdio is the only transport")

	if err := fs.Parse(args); err != nil {
		return o, err
	}

	o.paths = fs.Args()
	return o, nil
}

func main() {
	opts, err := parseFlags(os.Args[0], os.Args[1:], os.Stderr)
	if err != nil {
		if errors.Is(err, flag.ErrHelp) {
			os.Exit(0)
		}
		os.Exit(2)
	}

	if opts.version {
		fmt.Printf("%s %s\n", server.Name, server.Version)
		return
	}

	if opts.lint {
		os.Exit(runLint(opts.paths, opts.impls, opts.mapping, os.Stdout, os.Stderr))
	}

	if opts.emit {
		os.Exit(runEmit(opts.paths, opts.write, os.Stdout, os.Stderr))
	}

	if opts.params {
		os.Exit(runParams(opts.paths, opts.write, os.Stdout, os.Stderr))
	}

	if opts.sync {
		os.Exit(runSync(opts.paths, opts.into, opts.write, os.Stdout, os.Stderr))
	}

	var logw io.Writer = os.Stderr
	if opts.quiet {
		logw = io.Discard
	}

	srv := server.New(jsonrpc.NewConn(os.Stdin, os.Stdout), logw)

	switch err := srv.Run(); {
	case err == nil:
		// The client closed the stream without shutting down cleanly.
		os.Exit(0)

	case errors.Is(err, server.ErrExit):
		// The specification asks for a non-zero status when exit arrives
		// without a preceding shutdown request.
		if srv.ShutdownRequested() {
			os.Exit(0)
		}
		os.Exit(1)

	default:
		fmt.Fprintf(os.Stderr, "%s: %v\n", server.Name, err)
		os.Exit(1)
	}
}
