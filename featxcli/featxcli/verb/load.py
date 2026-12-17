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

import subprocess

from featxcli import hosts, mapping, plugins
from featxcli.configurator import Configurator

from rclpy.logging import get_logger

from ros2cli.verb import VerbExtension

configurator = Configurator()
logger = get_logger('load')

#: What get_parent answers for a feature declared at the top of the model.
ROOT = "root"


def static_early(feature_name):
    """Whether a feature is compiled in rather than bound at runtime."""
    return (configurator.get_binding_mode(feature_name) == "Static"
            and configurator.get_binding_time(feature_name) == "Early")


class LoadVerb(VerbExtension):
    """The verb for selecting a configured feature."""

    def add_arguments(self, parser, cli_name):
        parser.add_argument(
            '-f', '--feature', type=str, required=True,
            help='Loading a configured feature into a configuration')

    def run_ros2_featx_load_command(self, feature_name):
        conflicts = configurator.checkRules()

        if conflicts != 0:
            logger.info("Fix issue(s), build and rerun the command again")
            return

        if not hosts.running():
            logger.info("Configuration is not running. Run ros2 featx start_config")
            return

        binding_time = hosts.binding_time()

        if binding_time is None:
            logger.info("Could not read the live bindingTime value")
            return

        if binding_time != "Late":
            logger.info("Binding time not late. Cannot run this command at compile time")
            return

        fmode = configurator.get_binding_mode(feature_name)
        ftime = configurator.get_binding_time(feature_name)

        if fmode == "Static" and ftime == "Early":
            # Bound by the preprocessor: it is in the binary and launched with
            # the system, or it is absent from the binary altogether. Either
            # way there is nothing to load.
            if hosts.up(feature_name, static_early=True):
                logger.info(
                    f"The feature {feature_name} you are attempting to select has "
                    f"been bound static and loaded at compile time.")
            else:
                logger.info(
                    f"Warning: Cannot load a static early feature({feature_name}) "
                    f"at runtime!")

            return

        if not self.bring_up_parent(feature_name):
            return

        logger.info(f"*** Loading feature: {feature_name}...***")
        self.load_plugin(feature_name)

    def bring_up_parent(self, feature_name):
        """Select the feature this one is declared beneath, before binding it.

        A feature is selected inside its parent: the model forbids a selected
        child beneath a deselected parent, and that rule is checked before
        every command. So the order matters and only one order works. Binding
        the child first makes the configuration invalid, and the command that
        would put it right -- loading the parent -- is then refused by the
        check, which is the state this reports instead of creating.

        Only the immediate parent is handled here. Loading it runs this verb
        again, which brings up its own parent, so the whole chain comes up
        outermost first.

        Returns False when the parent cannot be brought up, in which case
        nothing is bound.
        """
        parent = configurator.get_parent(feature_name)

        if parent is None or parent == ROOT:
            return True

        if self.is_up(parent):
            return True

        # A static early parent is compiled in or it is absent, so no command
        # can bring it up now, however the child is bound.
        if static_early(parent):
            logger.info(
                f"{feature_name} is declared beneath {parent}, which is not up and is "
                f"bound static early: it is compiled in rather than loaded, so it "
                f"cannot be brought up now. Select {parent} in configs.ftx and run "
                f"ros2 featx start_config.")
            return False

        logger.info(
            f"{feature_name} is declared beneath {parent}, which is not up. "
            f"Loading {parent} first ...")

        subprocess.run(["ros2", "featx", "load", "-f", parent.strip()])

        # Whether it worked is read back rather than taken from the exit
        # status: the verb reports what it cannot do and still exits cleanly.
        configurator.reread()

        if not self.is_up(parent):
            logger.info(
                f"{parent} was not brought up, so {feature_name} was left alone: a "
                f"feature cannot be selected while the feature it sits beneath is not.")
            return False

        return True

    def is_up(self, feature_name):
        """Whether a feature is both bound and on the books.

        Two different questions, and both have to be yes. The configuration
        alone does not answer it: a restart brings up only what is compiled
        in, so the configuration goes on claiming the dynamic features it was
        left selecting while nothing has them bound.
        """
        return bool(configurator.get_is_selected(feature_name)) and \
            hosts.up(feature_name, static_early=static_early(feature_name))

    def load_plugin(self, feature_name):
        """Bind the plugin implementing a feature into the node it belongs to.

        Two questions are answered separately: the resource index says which
        package implements the feature, and the feature-node mapping says
        which node it runs on. Naming the feature to that node does the rest,
        in either language.
        """
        try:
            impl = plugins.find(feature_name)
        except plugins.Ambiguous as e:
            logger.info(str(e))
            return

        if impl is None:
            logger.info(
                f"No plugin is registered for feature {feature_name}. An rclcpp feature "
                f"registers with pluginlib_export_plugin_description_file, an rclpy one "
                f"with a py_pluginlib registration in its package."
            )
            return

        if hosts.holding(feature_name) is not None:
            logger.info(f"FeatX plugin {feature_name} has already been loaded")
            return

        node = mapping.node_for(feature_name)

        if node is None:
            # Guessing a host would put the feature on a node that nothing
            # else of its package runs on, so the mapping is answered for.
            logger.info(mapping.unmapped(feature_name))
            return

        logger.info(f"Binding {impl} into {node}")

        bound, message = hosts.bind(node, feature_name)

        if message:
            logger.info(message)

        if bound:
            configurator.updateConfigModelSelection(feature_name, True)
            logger.info(f"{feature_name} loaded successfully.\n")

    def check_if_feature_exists(self, feature_name):
        return configurator.find_feature(feature_name)

    def check_if_config_exists(self, name_target):
        cparsed = configurator.readConfigs()
        match = next((cfg["name"] for cfg in cparsed["configs"]
                      if cfg["name"] == name_target), None)
        return match

    def main(self, *, args):

        feature_exists = self.check_if_feature_exists(args.feature)

        if feature_exists:
            logger.info(f"{feature_exists} feature exists")
            config_exists = self.check_if_config_exists(args.feature)

            if config_exists:
                logger.info(f"{feature_exists} configuration exists\n")
                self.run_ros2_featx_load_command(args.feature)
            else:
                logger.info(
                    f"Configuration for {feature_exists} doesnot exist. If it is not "
                    f"an abstract feature, add a configuration in model/configs.json")
        else:
            logger.info(
                f"\t--- Feature({str(args.feature)}) has not been defined in "
                f"features.json ---")
