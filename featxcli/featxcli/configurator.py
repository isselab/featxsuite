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

#!/usr/bin/env python3
import os
import json
import subprocess
from pprint import pprint
from featxcli import hosts

from rclpy.logging import get_logger

logger = get_logger('configurator')

class Configurator:

    def __init__(self) -> None:
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.model_dir = os.path.join(self.base_dir, "model")
        self.all_configs = ""
        self.issue_count = 0

    def readFeatures(self):
        features_path = os.path.join(self.model_dir, "features.json")
        try:
            with open(features_path) as featureSet:
                features_json_data = json.load(featureSet)
                return features_json_data
        except FileNotFoundError:
            logger.info(f"Error: Could not find features file at {features_path}")
        except json.JSONDecodeError:
            logger.info(f"Error: Failed to decode JSON in {features_path}")

    def readConfigs(self):
        configs_path = os.path.join(self.model_dir, "configs.json")
        try:
            with open(configs_path) as configFile:
                configs_json_data = json.load(configFile)
                return configs_json_data
        except FileNotFoundError:
            logger.info(f"Error: Could not find configs file at {configs_path}")
        except json.JSONDecodeError:
            logger.info(f"Error: Failed to decode JSON in {configs_path}")

    def reread(self):
        """Read the configuration again, after another process changed it.

        A load shells out to load what the feature it was given depends on,
        and each of those records its own selection, so what was read before
        is out of date by the time the answer matters.
        """
        self.all_configs = self.readConfigs()

    def get_is_selected(self, name):
        for cfg in self.all_configs['configs']:
            if cfg["name"] == name:
                return cfg["isSelected"]
        return None
    
    def check_for_feature(self, features, name):
        if features.get("name") == name:
            return features.get("name")  # Found the target
        
        #search recursively in "sub" nodes if present
        for child in features.get("sub", []):
            result = self.check_for_feature(child, name)
            if result:
                return result
        
        return None  #not found
    

    def find_feature(self, name):
        features = self.readFeatures()
        return self.check_for_feature(features, name)

    
    def get_binding_time(self, name):
        for cfg in self.all_configs['configs']:
            if cfg["name"] == name:
                return cfg.get("bindingTime")
        return None
    
    def get_binding_mode(self, name):
        for cfg in self.all_configs['configs']:
            if cfg["name"] == name:
                return cfg.get("bindingMode")
        return None
    
    def check_for_parent_feature(self, features, name):
        if "sub" in features:
            parent_feature_name = features['name']
            
            for subObject in features['sub']:
                
                if subObject['name'] == name:
                    return parent_feature_name
                else:
                    result = self.check_for_parent_feature(subObject, name)
                    if result:  #if found in recursion, bubble it up
                        return result
        return None
    
    def get_parent(self, config_name):
        features = self.readFeatures()
        return self.check_for_parent_feature(features, config_name)

    def traverseModel(self, fx_model):

        if "sub" in fx_model:

            #the parent of these children is this node. It has to be a local:
            #each child is recursed into before the next is checked, so an
            #instance field would hold the last subtree visited rather than
            #this node, and every rule below would compare against the wrong
            #feature.
            parent_feature = "" if fx_model['name'] == "root" else fx_model['name']

            for subObject in fx_model['sub']:
                #find config and compare bindings
                for config in self.all_configs['configs']:
                    if config['name'] == subObject['name']:

                        #a parameter has no binding of its own: it is bound with
                        #the node it belongs to, so the configuration gives it no
                        #{mode time} clause and the three binding rules below have
                        #nothing to compare. Only the rules about selection apply.
                        is_parameter = 'bindingTime' not in config or 'bindingMode' not in config

                        if not is_parameter and (config['bindingTime'] != subObject['bindingTimeAllowed'] or config['bindingMode'] != subObject['bindingModeAllowed']):
                            logger.info(f" *Feature ({subObject['name']}): bindings not consistent")
                            self.issue_count = self.issue_count + 1

                        #selected static cannot depend on dynamic
                        if not is_parameter and config['bindingMode'] == "Static" and self.get_is_selected(subObject['name']) == True and self.get_binding_mode(parent_feature) == "Dynamic":
                            logger.info(f" *Static and selected child {subObject['name']} depends on dynamic parent {parent_feature}")
                            self.issue_count = self.issue_count + 1

                        #early feature cannot depend on a late feature unless none are selected or late is selected first
                        if not is_parameter and self.get_binding_time(parent_feature) == "Late" and self.get_binding_time(subObject['name']) == "Early":
                            if self.get_is_selected(parent_feature) == False and self.get_is_selected(subObject['name']) == True:
                                logger.info(f" *Early child feature {subObject['name']} cannot depends on late parent {parent_feature}, unless none are selected or the late is selected first")
                                self.issue_count = self.issue_count + 1

                        #features that exclude each other cannot be select simultaneaosly
                        if subObject['excludes'] != "":
                            excluded = subObject['excludes']
                            excluding = subObject['name']

                            if self.get_is_selected(excluded) == True and self.get_is_selected(excluding) == True:
                                logger.info(f" *{excluded} and {excluding} exclude each other. They cannot be selected simultaneously")
                                self.issue_count = self.issue_count + 1

                #selected feature cannot depend on deselected one
                if self.get_is_selected(parent_feature) == False and self.get_is_selected(subObject['name']) == True:
                    logger.info(f" *Parent {parent_feature} is deselected but child {subObject['name']} is selected")
                    self.issue_count = self.issue_count + 1

                self.traverseModel(subObject)

    def checkRules(self):
        all_features = self.readFeatures()
        self.all_configs = self.readConfigs()
        self.issue_count = 0

        self.traverseModel(all_features)
        logger.info(f"\t--- ({self.issue_count}) issue(s) detected ---")
        return self.issue_count

    def updateConfigModelSelection(self, feature_name, selection_status):
        logger.info("Updating configuration ...")
        current_config =  self.readConfigs()
        for config in current_config['configs']:
            if config['name'] == feature_name:
                config['isSelected'] = selection_status
                configs_file_path = os.path.join(self.model_dir, "configs.json")
    
                with open(configs_file_path, "w") as f:
                    json.dump(current_config, f, indent=4)
                break

        logger.info("Updating dependencies ...")
        
        #do this if only a feature load/selection is triggered
        if selection_status is True:
            self.recursive_dependant_load(feature_name)
        
        logger.info("Configuration updated successfully")

    def recursive_dependant_load(self, feature_name):
        """Load what a feature requires, now that the feature itself is up.

        Each requirement is loaded by the same verb, which brings up whatever
        it is declared beneath before binding it, so there is nothing to
        arrange here: naming it is enough, and the chain of parents sorts
        itself out one level at a time.

        What came of it is read back from the configuration rather than from
        an exit status, because the verb reports what it cannot do and still
        exits cleanly, and a requirement already bound is skipped, which is
        also what stops two features that require each other from loading each
        other forever.
        """
        includes_value = self.find_feature_includes(feature_name)

        if isinstance(includes_value, str):
            includes_value = [includes_value] if includes_value else []

        if not includes_value:
            return

        logger.info(f"Updating the following dependencies: {includes_value}")

        for feature_value in includes_value:
            required = feature_value.strip()
            self.reread()

            early = (self.get_binding_mode(required) == "Static"
                     and self.get_binding_time(required) == "Early")

            if hosts.up(required, static_early=early):
                # Asked of the running system rather than of the
                # configuration, which goes on claiming what a restart left
                # selected but did not bind. This is also what stops two
                # features that require each other from loading each other
                # without end.
                logger.info(f"Dependency {required} is already up")
                continue

            if early:
                # Not up and compiled in, which means absent from the build:
                # the requirement is unmet until a rebuild carries it.
                logger.info(
                    f"Dependency {required} is bound static early and is not up, so "
                    f"selecting it takes a rebuild: set it in configs.ftx and run "
                    f"ros2 featx start_config")
                continue

            logger.info(f"Loading dependency {required} of {feature_name} ...")
            subprocess.run(["ros2", "featx", "load", "-f", required])

            self.reread()

            if self.get_is_selected(required):
                logger.info(f"Dependency {required} selected")
            else:
                logger.info(
                    f"Dependency {required} was not loaded, so {feature_name} is up "
                    f"without it")

    def get_feature_includes(self, features, name):
        
        if features.get("name") == name:
            return features.get("includes")  # Found the target, return includes value
        
        #search recursively in "sub" nodes if present
        for child in features.get("sub", []):
            result = self.get_feature_includes(child, name)
            if result:
                return result
        
        return None  #not found
    
    def find_feature_includes(self, name):
        features = self.readFeatures()
        return self.get_feature_includes(features, name)