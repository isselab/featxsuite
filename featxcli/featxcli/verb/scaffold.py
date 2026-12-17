# Copyright 2026 Jude Gyimah
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The verb that writes the packages the feature model implies."""

import os
import shutil
import subprocess

from rclpy.logging import get_logger
from ros2cli.verb import VerbExtension

from featxcli import mapping, scaffold
from featxcli.configurator import Configurator

configurator = Configurator()
logger = get_logger('scaffold')

#: The tool that delivers a feature's parameters into the package that
#: implements it. It is a Go program, installed separately from this one.
SYNC = 'featx-lsp'


class ScaffoldVerb(VerbExtension):
    """The verb for writing the feature packages the model implies."""

    def add_arguments(self, parser, cli_name):
        parser.add_argument(
            '--into', type=str, default=None,
            help='the directory holding the feature packages '
                 '(default: src/packages beside this repository)')
        parser.add_argument(
            '--maintainer', type=str, default=None,
            help='the name for each package.xml (default: git config user.name)')
        parser.add_argument(
            '--email', type=str, default=None,
            help='the address for each package.xml (default: git config user.email)')
        parser.add_argument(
            '--license', type=str, default='Apache-2.0',
            help='the license each package declares (default: Apache-2.0)')
        parser.add_argument(
            '--dry-run', action='store_true',
            help='report what would be written without writing anything')
        parser.add_argument(
            '--force', action='store_true',
            help='rewrite a file whose contents have drifted from the generated '
                 'shape, discarding what was changed in it')

    def main(self, *, args):
        features = configurator.readFeatures()

        if not features:
            return 1

        into = args.into or scaffold.destination()

        if into is None:
            logger.info(
                f'No workspace found above {os.getcwd()}: looked for a src/ holding '
                f'{scaffold.CPP_OWNER}. Pass --into with the directory holding the '
                f'feature packages.')
            return 1

        if not os.path.isdir(into):
            logger.info(
                f'{into} is not a directory. The feature packages live beside this '
                f'repository rather than inside it, so create it or pass --into.')
            return 1

        logger.info(f'Writing feature packages into {into}')

        # A mapped feature the model does not declare has no binding and no
        # parameters to generate from, so it is named rather than guessed at.
        for node, absent in scaffold.missing_from_model(features).items():
            logger.info(
                f"Node '{node}' is mapped features the model does not declare, which "
                f"are left out: {', '.join(absent)}. `featx-lsp -lint -mapping` says "
                f"where.")

        maintainer, email = self.who(args, into)

        plans = scaffold.plan(features)
        parameterised = False
        written_any = False

        for node in plans:
            wanted = scaffold.files(node, maintainer, email, args.license)

            if args.dry_run:
                written, kept = sorted(
                    path for path in wanted
                    if not os.path.exists(os.path.join(into, path))), []
            else:
                written, kept = scaffold.write(into, wanted, args.force)

            self.report(node, written, kept, args.dry_run)

            written_any = written_any or bool(written)

            if node.params and not node.python:
                parameterised = True

            for feature in scaffold.unhosted_parameters(node):
                logger.info(
                    f"  {feature.name} declares parameters, and this generator wires "
                    f"those up for {mapping.CPP} only, so the class came out without "
                    f"them. Host it on an {mapping.CPP} node, or declare them by hand.")

        if parameterised and not args.dry_run:
            self.sync(into)

        self.whats_next(into, plans, args.dry_run, written_any)

        return 0

    def who(self, args, into):
        """Who the generated packages name as their maintainer.

        Taken from the git configuration of the destination rather than
        written into this tool: the packages belong to whoever is building the
        robot, and this repository has no business carrying their address.
        """
        maintainer = args.maintainer or self.git('user.name', into) or 'TODO'
        email = args.email or self.git('user.email', into) or 'todo@todo.todo'

        return maintainer, email

    def git(self, key, cwd):
        """One git configuration value, or None where git cannot say."""
        try:
            done = subprocess.run(
                ['git', 'config', '--get', key],
                cwd=cwd, capture_output=True, text=True, check=False)
        except OSError:
            return None

        value = done.stdout.strip()

        return value or None

    def report(self, node, written, kept, dry_run):
        """What one node's package now holds."""
        verb = 'would write' if dry_run else 'wrote'

        if not written and not kept:
            logger.info(f'{node.name}: nothing to write')
            return

        if written:
            logger.info(
                f'{node.name} ({node.language}): {verb} {len(written)} file(s)')
            for path in written:
                logger.info(f'    {path}')

        if kept:
            logger.info(f'{node.name}: kept {len(kept)} file(s) already written')

    def sync(self, into):
        """Deliver each parameterised feature's specification into its package.

        The generated build reads `config/<feature>_params.yaml`, so a package
        with parameters does not compile until those arrive. featx-lsp writes
        them, and it is a separate program: when it is not installed the build
        would fail with a missing file, so say that here instead.
        """
        model = os.path.join(configurator.model_dir, scaffold.MODEL)

        if not os.path.isfile(model):
            logger.info(
                f'{scaffold.MODEL} is not installed beside the emitted model, so the '
                f'parameter specifications cannot be delivered. Run '
                f'`{SYNC} -sync -w -into {into}` against your checkout of the model.')
            return

        if shutil.which(SYNC) is None:
            logger.info(
                f'{SYNC} is not on PATH, so the parameter specifications were not '
                f'delivered and the packages that declare parameters will not build '
                f'yet. Install it, then run `{SYNC} -sync -w -into {into} {model}`.')
            return

        logger.info('Delivering the parameters the model declares ...')

        subprocess.run([SYNC, '-sync', '-w', '-into', into, model], check=False)

    def whats_next(self, into, plans, dry_run, written_any):
        """What has to happen before the features can be bound."""
        if dry_run:
            logger.info('Nothing was written: --dry-run.')
            return

        if not written_any:
            logger.info('Every file was already there, so nothing changed.')
            return

        packages = ' '.join(node.name for node in plans)

        logger.info(
            f'Next: build them, then start the configuration.\n'
            f'    colcon build --packages-select {packages}\n'
            f'    ros2 featx start_config\n'
            f'Each feature is a class that logs and does nothing else; the behaviour '
            f'is yours to write, and a second run of this verb will not touch it.')
