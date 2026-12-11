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

from featxcli import hosts, mapping, plugins
from featxcli.configurator import Configurator

from rclpy.logging import get_logger

from ros2cli.verb import VerbExtension

configurator = Configurator()
logger = get_logger('load')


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
            if self.already_bound(feature_name):
                logger.info(
                    f"The feature {feature_name} you are attempting to select has "
                    f"been bound static and loaded at compile time.")
            else:
                logger.info(
                    f"Warning: Cannot load a static early feature({feature_name}) "
                    f"at runtime!")

            return

        logger.info(f"*** Loading feature: {feature_name}...***")
        self.load_plugin(feature_name)

    def already_bound(self, feature_name):
        """Whether the feature is up, as a plugin or as a launched node."""
        if hosts.holding(feature_name) is not None:
            return True

        if f"/{feature_name}" in hosts.nodes():
            logger.info("Found static feature running as node")
            return True

        return False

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
