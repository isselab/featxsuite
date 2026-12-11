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

from featxcli import hosts, mapping
from featxcli.configurator import Configurator

from rclpy.logging import get_logger

from ros2cli.verb import VerbExtension

configurator = Configurator()
logger = get_logger('unload')


class UnloadVerb(VerbExtension):
    """The verb for deselecting a configured feature."""

    def add_arguments(self, parser, cli_name):
        parser.add_argument(
            '-f', '--feature', type=str, required=True,
            help='Unloading a configured feature from a configuration')

    def run_ros2_featx_unload_command(self, feature_name):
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

        if fmode == "Static":
            logger.info("Warning: Cannot unload a static feature at runtime!")
            return

        # A feature that others require goes only when they have gone.
        include_list = configurator.find_feature_includes(feature_name)

        if isinstance(include_list, str):
            if len(include_list) > 0:
                logger.info(f"Unloading dependant: {include_list}")
                self.shut_feature_down(include_list)

        elif isinstance(include_list, list):
            for dependant in include_list:
                logger.info(f"Unloading dependant: {dependant}")
                self.shut_feature_down(dependant)

        self.shut_feature_down(feature_name)

    def shut_feature_down(self, feature_name):
        """Let a feature go from the node that is holding it.

        Both languages are plugins, so there is one path: find the node that
        reports the feature bound, and take the name back out of the list it
        was asked for by.
        """
        logger.info(f"*** Unloading feature: {feature_name}...***")

        host = hosts.holding(feature_name)

        if host is None:
            node = mapping.node_for(feature_name)

            logger.info(
                f"{feature_name} is not bound on {node}" if node
                else mapping.unmapped(feature_name))
            return

        unbound, message = hosts.unbind(host, feature_name)

        if message:
            logger.info(message)

        if unbound:
            configurator.updateConfigModelSelection(feature_name, False)
            logger.info(f"{feature_name} unloaded successfully.")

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
                self.run_ros2_featx_unload_command(args.feature)
            else:
                logger.info(
                    f"Configuration for {feature_exists} doesnot exist. If it is not "
                    f"an abstract feature, add a configuration in model/configs.json")
        else:
            logger.info(
                f"\t--- Feature({str(args.feature)}) has not been defined in "
                f"features.json ---")
