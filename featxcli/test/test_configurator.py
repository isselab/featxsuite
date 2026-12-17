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
import json
import os
import tempfile
from unittest.mock import mock_open, patch

import pytest

from featxcli.configurator import Configurator


class TestConfigurator:
    @pytest.fixture
    def temp_model_dir(self):
        """Create a temporary directory structure for testing"""
        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = os.path.join(temp_dir, "model")
            os.makedirs(model_dir)
            yield temp_dir, model_dir

    @pytest.fixture
    def sample_features_data(self):
        """Sample features.json data for testing"""
        return {
            "name": "root",
            "sub": [
                {
                    "name": "FeatureA",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "",
                    "sub": [
                        {
                            "name": "FeatureA1",
                            "bindingTimeAllowed": "Late",
                            "bindingModeAllowed": "Dynamic",
                            "excludes": "",
                        }
                    ],
                },
                {
                    "name": "FeatureB",
                    "bindingTimeAllowed": "Late",
                    "bindingModeAllowed": "Dynamic",
                    "excludes": "FeatureC",
                },
                {
                    "name": "FeatureC",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "",
                },
            ],
        }

    @pytest.fixture
    def sample_configs_data(self):
        """Sample configs.json data for testing"""
        return {
            "configs": [
                {
                    "name": "FeatureA",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
                {
                    "name": "FeatureA1",
                    "isSelected": True,
                    "bindingTime": "Late",
                    "bindingMode": "Dynamic",
                },
                {
                    "name": "FeatureB",
                    "isSelected": False,
                    "bindingTime": "Late",
                    "bindingMode": "Dynamic",
                },
                {
                    "name": "FeatureC",
                    "isSelected": False,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
            ]
        }

    def test_init(self):
        """Test Configurator initialization"""
        configurator = Configurator()

        assert hasattr(configurator, "base_dir")
        assert hasattr(configurator, "model_dir")
        assert hasattr(configurator, "all_configs")
        assert hasattr(configurator, "issue_count")
        assert configurator.all_configs == ""
        assert configurator.issue_count == 0

    def test_readFeatures_success(self, temp_model_dir, sample_features_data):
        """Test successful reading of features.json"""
        temp_dir, model_dir = temp_model_dir
        features_path = os.path.join(model_dir, "features.json")

        # Write sample data to features.json
        with open(features_path, "w") as f:
            json.dump(sample_features_data, f)

        # Mock the base_dir and model_dir
        with patch.object(Configurator, "__init__", lambda x: None):
            configurator = Configurator()
            configurator.base_dir = temp_dir
            configurator.model_dir = model_dir
            configurator.all_configs = ""
            configurator.issue_count = 0

            result = configurator.readFeatures()
            assert result == sample_features_data

    def test_readFeatures_file_not_found(self, temp_model_dir, capfd):
        """Test readFeatures when features.json doesn't exist"""
        temp_dir, model_dir = temp_model_dir

        with patch.object(Configurator, "__init__", lambda x: None):
            configurator = Configurator()
            configurator.base_dir = temp_dir
            configurator.model_dir = model_dir
            configurator.all_configs = ""
            configurator.issue_count = 0

            result = configurator.readFeatures()
            captured = capfd.readouterr()

            assert result is None
            assert "Error: Could not find features file" in captured.err

    def test_readFeatures_invalid_json(self, temp_model_dir, capfd):
        """Test readFeatures with invalid JSON"""
        temp_dir, model_dir = temp_model_dir
        features_path = os.path.join(model_dir, "features.json")

        # Write invalid JSON
        with open(features_path, "w") as f:
            f.write("invalid json {")

        with patch.object(Configurator, "__init__", lambda x: None):
            configurator = Configurator()
            configurator.base_dir = temp_dir
            configurator.model_dir = model_dir
            configurator.all_configs = ""
            configurator.issue_count = 0

            result = configurator.readFeatures()
            captured = capfd.readouterr()

            assert result is None
            assert "Error: Failed to decode JSON" in captured.err

    def test_readConfigs_success(self, temp_model_dir, sample_configs_data):
        """Test successful reading of configs.json"""
        temp_dir, model_dir = temp_model_dir
        configs_path = os.path.join(model_dir, "configs.json")

        # Write sample data to configs.json
        with open(configs_path, "w") as f:
            json.dump(sample_configs_data, f)

        with patch.object(Configurator, "__init__", lambda x: None):
            configurator = Configurator()
            configurator.base_dir = temp_dir
            configurator.model_dir = model_dir
            configurator.all_configs = ""
            configurator.issue_count = 0

            result = configurator.readConfigs()
            assert result == sample_configs_data

    def test_readConfigs_file_not_found(self, temp_model_dir, capfd):
        """Test readConfigs when configs.json doesn't exist"""
        temp_dir, model_dir = temp_model_dir

        with patch.object(Configurator, "__init__", lambda x: None):
            configurator = Configurator()
            configurator.base_dir = temp_dir
            configurator.model_dir = model_dir
            configurator.all_configs = ""
            configurator.issue_count = 0

            result = configurator.readConfigs()
            captured = capfd.readouterr()

            assert result is None
            assert "Error: Could not find configs file" in captured.err

    def test_get_is_selected(self, sample_configs_data):
        """Test get_is_selected method"""
        configurator = Configurator()
        configurator.all_configs = sample_configs_data

        assert configurator.get_is_selected("FeatureA") is True
        assert configurator.get_is_selected("FeatureB") is False
        assert configurator.get_is_selected("NonExistent") is None

    def test_get_binding_time(self, sample_configs_data):
        """Test get_binding_time method"""
        configurator = Configurator()
        configurator.all_configs = sample_configs_data

        assert configurator.get_binding_time("FeatureA") == "Early"
        assert configurator.get_binding_time("FeatureB") == "Late"
        assert configurator.get_binding_time("NonExistent") is None

    def test_get_binding_mode(self, sample_configs_data):
        """Test get_binding_mode method"""
        configurator = Configurator()
        configurator.all_configs = sample_configs_data

        assert configurator.get_binding_mode("FeatureA") == "Static"
        assert configurator.get_binding_mode("FeatureB") == "Dynamic"
        assert configurator.get_binding_mode("NonExistent") is None

    def test_traverseModel_binding_inconsistency(
            self, sample_configs_data, capfd):
        """Test traverseModel detects binding inconsistencies"""
        configurator = Configurator()
        configurator.all_configs = sample_configs_data

        # Create a feature model with inconsistent bindings
        fx_model = {
            "name": "root",
            "sub": [
                {
                    "name": "FeatureA",
                    # Different from config (Early)
                    "bindingTimeAllowed": "Late",
                    # Different from config (Static)
                    "bindingModeAllowed": "Dynamic",
                    "excludes": "",
                }
            ],
        }

        configurator.traverseModel(fx_model)
        captured = capfd.readouterr()

        assert " *Feature (FeatureA): bindings not consistent" in captured.err

    def test_traverseModel_static_depends_on_dynamic(
            self, sample_configs_data, capfd):
        """Test traverseModel detects static child depending on dynamic parent"""
        # Modify configs to create the problematic scenario
        configs_with_issue = {
            "configs": [
                {
                    "name": "ParentFeature",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Dynamic",
                },
                {
                    "name": "ChildFeature",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
            ]
        }

        configurator = Configurator()
        configurator.all_configs = configs_with_issue

        fx_model = {
            "name": "ParentFeature",
            "sub": [
                {
                    "name": "ChildFeature",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "",
                }
            ],
        }

        configurator.traverseModel(fx_model)
        captured = capfd.readouterr()

        assert (
            " *Static and selected child ChildFeature depends on dynamic parent ParentFeature"
            in captured.err
        )

    def test_traverseModel_early_depends_on_late(self, capfd):
        """Test traverseModel detects early child depending on late parent"""
        configs_with_issue = {
            "configs": [
                {
                    "name": "ParentFeature",
                    "isSelected": False,
                    "bindingTime": "Late",
                    "bindingMode": "Dynamic",
                },
                {
                    "name": "ChildFeature",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
            ]
        }

        configurator = Configurator()
        configurator.all_configs = configs_with_issue

        fx_model = {
            "name": "ParentFeature",
            "sub": [
                {
                    "name": "ChildFeature",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "",
                }
            ],
        }

        configurator.traverseModel(fx_model)
        captured = capfd.readouterr()

        assert (
            " *Early child feature ChildFeature cannot depends on late parent ParentFeature"
            in captured.err
        )

    def test_traverseModel_mutual_exclusion(self, capfd):
        """Test traverseModel detects mutually exclusive features both selected"""
        configs_with_issue = {
            "configs": [
                {
                    "name": "FeatureA",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
                {
                    "name": "FeatureB",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
            ]
        }

        configurator = Configurator()
        configurator.all_configs = configs_with_issue

        fx_model = {
            "name": "root",
            "sub": [
                {
                    "name": "FeatureA",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "FeatureB",
                }
            ],
        }

        configurator.traverseModel(fx_model)
        captured = capfd.readouterr()

        assert (
            " *FeatureB and FeatureA exclude each other. They cannot be selected simultaneously"
            in captured.err
        )

    def test_traverseModel_selected_child_deselected_parent(self, capfd):
        """Test traverseModel detects selected child with deselected parent"""
        configs_with_issue = {
            "configs": [
                {
                    "name": "ParentFeature",
                    "isSelected": False,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
                {
                    "name": "ChildFeature",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                },
            ]
        }

        configurator = Configurator()
        configurator.all_configs = configs_with_issue

        fx_model = {
            "name": "ParentFeature",
            "sub": [
                {
                    "name": "ChildFeature",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "",
                }
            ],
        }

        configurator.traverseModel(fx_model)
        captured = capfd.readouterr()

        assert (
            " *Parent ParentFeature is deselected but child ChildFeature is selected"
            in captured.err
        )

    @patch.object(Configurator, "readFeatures")
    @patch.object(Configurator, "readConfigs")
    @patch.object(Configurator, "traverseModel")
    def test_checkRules_integration(
        self, mock_traverse, mock_read_configs, mock_read_features
    ):
        """Test checkRules method calls all necessary components"""
        mock_features = {"name": "root", "sub": []}
        mock_configs = {"configs": []}

        mock_read_features.return_value = mock_features
        mock_read_configs.return_value = mock_configs

        configurator = Configurator()
        configurator.checkRules()

        mock_read_features.assert_called_once()
        mock_read_configs.assert_called_once()
        mock_traverse.assert_called_once_with(mock_features)
        assert configurator.all_configs == mock_configs

    def test_full_integration_valid_model(
        self, temp_model_dir, sample_features_data, sample_configs_data
    ):
        """Test full integration with valid feature model"""
        temp_dir, model_dir = temp_model_dir

        # Write test files
        with open(os.path.join(model_dir, "features.json"), "w") as f:
            json.dump(sample_features_data, f)
        with open(os.path.join(model_dir, "configs.json"), "w") as f:
            json.dump(sample_configs_data, f)

        # Mock the initialization to use our temp directory
        with patch.object(Configurator, "__init__", lambda x: None):
            configurator = Configurator()
            configurator.base_dir = temp_dir
            configurator.model_dir = model_dir
            configurator.all_configs = ""
            configurator.issue_count = 0

            # Should not raise any exceptions or print errors for valid model
            configurator.checkRules()

    def test_empty_excludes_handling(self):
        """Test that empty excludes field is handled properly"""
        configs = {
            "configs": [
                {
                    "name": "FeatureA",
                    "isSelected": True,
                    "bindingTime": "Early",
                    "bindingMode": "Static",
                }
            ]
        }

        configurator = Configurator()
        configurator.all_configs = configs

        fx_model = {
            "name": "root",
            "sub": [
                {
                    "name": "FeatureA",
                    "bindingTimeAllowed": "Early",
                    "bindingModeAllowed": "Static",
                    "excludes": "",  # Empty excludes should not cause issues
                }
            ],
        }

        # Should not raise any exceptions
        configurator.traverseModel(fx_model)

    def test_check_for_feature_found_top_level(self, sample_features_data):
        """Test finding a top-level feature"""
        configurator = Configurator()
        result = configurator.check_for_feature(
            sample_features_data, "FeatureA")
        assert result == "FeatureA"

    def test_check_for_feature_found_nested(self, sample_features_data):
        """Test finding a deeply nested feature"""
        configurator = Configurator()
        result = configurator.check_for_feature(
            sample_features_data, "FeatureA1")
        assert result == "FeatureA1"

    def test_check_for_feature_not_found(self, sample_features_data):
        """Test feature that does not exist"""
        configurator = Configurator()
        result = configurator.check_for_feature(
            sample_features_data, "NonExistentFeature"
        )
        assert result is None

    def test_check_for_feature_root(self, sample_features_data):
        """Test finding the root feature itself"""
        configurator = Configurator()
        result = configurator.check_for_feature(sample_features_data, "root")
        assert result == "root"


class TestLoadingWhatAFeatureRequires:
    """What happens to a feature's requirements once the feature is up.

    Each one is loaded by the same verb, which brings up whatever it is
    declared beneath on its own, so nothing is arranged here beyond naming
    them -- and a requirement that cannot be loaded at runtime is reported
    rather than asked for.
    """

    @pytest.fixture
    def configurator(self):
        """A configurator reading a model of one feature with requirements."""
        features = {
            'name': 'root',
            'sub': [
                {'name': 'alpha', 'includes': ['beta', 'gamma'], 'excludes': ''},
                {'name': 'beta', 'includes': '', 'excludes': ''},
                {'name': 'gamma', 'includes': '', 'excludes': ''},
            ],
        }
        configs = {
            'configs': [
                {'name': 'alpha', 'isSelected': True,
                 'bindingMode': 'Dynamic', 'bindingTime': 'Late'},
                {'name': 'beta', 'isSelected': False,
                 'bindingMode': 'Dynamic', 'bindingTime': 'Late'},
                {'name': 'gamma', 'isSelected': False,
                 'bindingMode': 'Static', 'bindingTime': 'Early'},
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            model_dir = os.path.join(temp_dir, 'model')
            os.makedirs(model_dir)

            for name, data in (('features.json', features),
                               ('configs.json', configs)):
                with open(os.path.join(model_dir, name), 'w') as f:
                    json.dump(data, f)

            with patch.object(Configurator, '__init__', lambda x: None):
                made = Configurator()
                made.base_dir = temp_dir
                made.model_dir = model_dir
                made.all_configs = ''
                made.issue_count = 0
                yield made

    def loads(self, configurator, feature, up=()):
        """The commands run while loading what a feature requires.

        ``up`` is what the running system already has, which is a different
        question from what the configuration records.
        """
        with patch('featxcli.configurator.subprocess.run') as run, \
                patch('featxcli.configurator.hosts.up',
                      side_effect=lambda name, static_early=False: name in up):
            configurator.recursive_dependant_load(feature)

        return [call.args[0] for call in run.call_args_list]

    def test_a_requirement_that_can_be_loaded_is_loaded(self, configurator):
        assert self.loads(configurator, 'alpha') == [
            ['ros2', 'featx', 'load', '-f', 'beta']
        ]

    def test_a_static_early_requirement_is_reported_not_requested(self, configurator):
        # gamma is compiled in, so if it is not up it is absent from the
        # build and no command can bring it up now.
        assert ['ros2', 'featx', 'load', '-f', 'gamma'] not in \
            self.loads(configurator, 'alpha')

    def test_a_requirement_already_up_is_left_alone(self, configurator):
        # Which is also what keeps two features that require each other from
        # loading one another without end.
        assert self.loads(configurator, 'alpha', up=['beta', 'gamma']) == []

    def test_a_requirement_the_configuration_claims_is_still_loaded(self):
        # The record is not the system: a restart brings up only what is
        # compiled in and leaves the rest selected but unbound.
        features = {
            'name': 'root',
            'sub': [{'name': 'alpha', 'includes': ['beta'], 'excludes': ''}],
        }
        configs = {
            'configs': [
                {'name': 'alpha', 'isSelected': True,
                 'bindingMode': 'Dynamic', 'bindingTime': 'Late'},
                {'name': 'beta', 'isSelected': True,
                 'bindingMode': 'Dynamic', 'bindingTime': 'Late'},
            ]
        }

        with patch.object(Configurator, 'readFeatures', return_value=features), \
                patch.object(Configurator, 'readConfigs', return_value=configs):
            made = Configurator()

            assert self.loads(made, 'alpha') == [
                ['ros2', 'featx', 'load', '-f', 'beta']
            ]

    def test_a_feature_requiring_nothing_runs_nothing(self, configurator):
        assert self.loads(configurator, 'beta') == []


class TestTheRuleCheckAnswersForNow:
    """A check run twice in one process reports what is wrong now, twice."""

    def test_issues_are_counted_afresh_on_each_check(self):
        features = {
            'name': 'root',
            'sub': [{'name': 'parent', 'excludes': '',
                     'bindingTimeAllowed': 'Late', 'bindingModeAllowed': 'Dynamic',
                     'sub': [{'name': 'child', 'excludes': '',
                              'bindingTimeAllowed': 'Late',
                              'bindingModeAllowed': 'Dynamic'}]}],
        }
        configs = {
            'configs': [
                {'name': 'parent', 'isSelected': False,
                 'bindingMode': 'Dynamic', 'bindingTime': 'Late'},
                {'name': 'child', 'isSelected': True,
                 'bindingMode': 'Dynamic', 'bindingTime': 'Late'},
            ]
        }

        with patch.object(Configurator, 'readFeatures', return_value=features), \
                patch.object(Configurator, 'readConfigs', return_value=configs):
            configurator = Configurator()

            first = configurator.checkRules()
            second = configurator.checkRules()

        assert first == 1
        assert second == first
