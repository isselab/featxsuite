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

import os

import pytest

from featxcli import scaffold


def flag(name, mode='Dynamic', time='Late', sub=None):
    """One flag of an emitted model."""
    out = {
        'name': name,
        'type': 'flag',
        'bindingModeAllowed': mode,
        'bindingTimeAllowed': time,
    }

    if sub is not None:
        out['sub'] = sub

    return out


def param(name, kind='double', default='1.0'):
    """One typed parameter of an emitted model."""
    return {'name': name, 'type': kind, 'default': default}


# A model with each arrangement that changes what gets written: a feature
# compiled in, one of the node's own name that is not, an xor whose
# parameters belong to its alternatives, and a plain flag holding its own.
MODEL = {
    'name': 'root',
    'modelName': 'TEST',
    'sub': [
        dict(flag('elevator', 'Static', 'Early', [
            flag('lift'),
            flag('drop'),
        ])),
        dict(flag('navigation', 'Static', 'Early', [
            param('navigation_mode', 'string', '"autonomous"'),
            flag('navigation_velocity', 'Static', 'Late', [
                param('vel_min'),
                param('vel_max'),
            ]),
            flag('navigation_path', 'Static', 'Late', [
                flag('to_base'),
            ]),
        ]), grouping='xor'),
        dict(flag('localization', 'Static', 'Late', [
            flag('pose', 'Static', 'Late'),
        ])),
        flag('boot', 'Static', 'Late'),
    ],
}

MAPPING = """nodes:
  elevator:
    - elevator
    - lift
    - drop

  navigation:
    - navigation
    - navigation_velocity
    - navigation_path
    - to_base

  localization:
    - localization
    - pose

  startup:
    language: rclpy
    features:
      - boot
"""


@pytest.fixture
def mapping_file(tmp_path):
    """The mapping on disk, which is how the readers take it."""
    path = tmp_path / 'feature_node_mapping.yaml'
    path.write_text(MAPPING)

    return str(path)


@pytest.fixture
def nodes(mapping_file):
    """The plan, by node name."""
    return {node.name: node for node in scaffold.plan(MODEL, mapping_file)}


class TestReadingTheModel:

    def test_every_flag_is_read_and_nothing_else(self):
        found = scaffold.read(MODEL)

        assert 'navigation_velocity' in found
        assert 'to_base' in found
        # A parameter is declared beneath its flag; it is not a feature.
        assert 'vel_min' not in found
        assert 'navigation_mode' not in found

    def test_a_feature_carries_the_binding_the_model_allows(self):
        found = scaffold.read(MODEL)

        assert found['elevator'].static_early
        assert not found['navigation_velocity'].static_early
        assert found['navigation_velocity'].binding == 'static late'

    def test_a_class_name_is_the_feature_name_in_pascal_case(self):
        assert scaffold.read(MODEL)['navigation_velocity'].class_name == 'NavigationVelocity'

    def test_parameters_are_listed_on_the_flag_they_sit_under(self):
        found = scaffold.read(MODEL)

        assert [p[0] for p in found['navigation_velocity'].params] == ['vel_min', 'vel_max']
        assert found['navigation_path'].params == []


class TestWhichFlagsGetParameters:
    # This has to agree with featx-lsp -sync, which writes the files the
    # generated build reads.

    def test_a_grouping_hands_its_parameters_to_each_alternative(self):
        # navigation_mode is written at the xor, so it is declared on both
        # alternatives rather than on the grouping.
        assert scaffold.param_owners(MODEL) == {'navigation_velocity', 'navigation_path'}

    def test_a_flag_with_no_parameters_anywhere_above_it_gets_none(self):
        owners = scaffold.param_owners(MODEL)

        for feature in ('elevator', 'lift', 'localization', 'pose', 'boot', 'to_base'):
            assert feature not in owners


class TestPlanningAPackagePerNode:

    def test_a_node_is_named_after_the_feature_compiled_into_it(self, nodes):
        assert nodes['elevator'].compiled.name == 'elevator'
        assert [f.name for f in nodes['elevator'].plugins] == ['lift', 'drop']

    def test_a_static_late_feature_of_the_nodes_name_is_a_plugin_too(self, nodes):
        # Nothing is compiled in, so the node is a pure host.
        assert nodes['localization'].compiled is None
        assert [f.name for f in nodes['localization'].plugins] == ['localization', 'pose']

    def test_the_language_comes_from_the_mapping(self, nodes):
        assert nodes['startup'].python
        assert not nodes['elevator'].python

    def test_a_library_is_renamed_only_where_it_would_take_the_executables_name(self, nodes):
        node = nodes['localization']

        assert node.library_of(node.plugins[0]) == 'localization_plugin'
        assert node.library_of(node.plugins[1]) == 'pose'

    def test_a_mapped_feature_the_model_does_not_declare_is_reported(self, tmp_path):
        path = tmp_path / 'mapping.yaml'
        path.write_text("nodes:\n  elevator:\n    - elevator\n    - absent\n")

        assert scaffold.missing_from_model(MODEL, str(path)) == {'elevator': ['absent']}


class TestTheFilesAPackageIsMadeOf:

    def written(self, node):
        return scaffold.files(node, 'someone', 'someone@example.com', 'Apache-2.0')

    def test_a_cpp_package_with_a_feature_compiled_in(self, nodes):
        files = self.written(nodes['elevator'])

        assert set(files) == {
            os.path.join('elevator', 'CMakeLists.txt'),
            os.path.join('elevator', 'package.xml'),
            os.path.join('elevator', 'plugins.xml'),
            os.path.join('elevator', 'include', 'elevator', 'elevator.hpp'),
            os.path.join('elevator', 'src', 'elevator.cpp'),
            os.path.join('elevator', 'src', 'lift.cpp'),
            os.path.join('elevator', 'src', 'drop.cpp'),
        }

    def test_a_pure_host_gets_no_header_and_a_host_main(self, nodes):
        files = self.written(nodes['localization'])

        assert os.path.join('localization', 'src', 'host.cpp') in files
        assert not [path for path in files if 'include' in path]
        assert 'include_directories' not in files[os.path.join('localization', 'CMakeLists.txt')]

    def test_the_composition_guards_the_compiled_feature_with_its_macro(self, nodes):
        main = self.written(nodes['elevator'])[os.path.join('elevator', 'src', 'elevator.cpp')]

        assert '#ifdef ELEVATOR' in main
        assert '#include "elevator/elevator.hpp"' in main
        assert 'elevator.initialize(node, "elevator");' in main

    def test_plugins_xml_names_the_library_the_build_makes(self, nodes):
        node = nodes['localization']
        files = self.written(node)

        description = files[os.path.join('localization', 'plugins.xml')]
        build = files[os.path.join('localization', 'CMakeLists.txt')]

        assert '<library path="localization_plugin">' in description
        assert 'add_library(localization_plugin SHARED src/localization.cpp)' in build

    def test_a_parameterised_feature_is_wired_to_its_specification(self, nodes):
        files = self.written(nodes['navigation'])

        build = files[os.path.join('navigation', 'CMakeLists.txt')]
        source = files[os.path.join('navigation', 'src', 'navigation_velocity.cpp')]

        assert 'find_package(generate_parameter_library REQUIRED)' in build
        assert ('generate_parameter_library(navigation_velocity_parameters '
                'config/navigation_velocity_params.yaml)') in build
        assert 'target_link_libraries(navigation_velocity navigation_velocity_parameters)' in build
        assert '#include "navigation/navigation_velocity_parameters.hpp"' in source
        assert 'navigation_velocity::ParamListener' in source

    def test_a_feature_without_parameters_has_no_listener(self, nodes):
        source = self.written(nodes['elevator'])[os.path.join('elevator', 'src', 'lift.cpp')]

        assert 'ParamListener' not in source
        assert 'PLUGINLIB_EXPORT_CLASS(featx_plugin::Lift, featx::FeatureBase)' in source

    def test_a_python_package_registers_through_py_pluginlib(self, nodes):
        files = self.written(nodes['startup'])
        pkg = 'startup'

        assert set(files) == {
            os.path.join(pkg, 'package.xml'),
            os.path.join(pkg, 'plugins.xml'),
            os.path.join(pkg, 'setup.py'),
            os.path.join(pkg, 'setup.cfg'),
            os.path.join(pkg, 'resource', pkg),
            os.path.join(pkg, 'resource', 'featxbinder_py__py_pluginlib__plugin', pkg),
            os.path.join(pkg, pkg, '__init__.py'),
            os.path.join(pkg, pkg, 'host.py'),
            os.path.join(pkg, pkg, 'boot.py'),
        }

        marker = files[os.path.join(
            pkg, 'resource', 'featxbinder_py__py_pluginlib__plugin', pkg)]

        assert marker == "share/startup/plugins.xml\n"

    def test_a_python_feature_derives_from_the_rclpy_base_class(self, nodes):
        source = self.written(nodes['startup'])[
            os.path.join('startup', 'startup', 'boot.py')]

        assert 'from featxbinder_py import FeatureBase' in source
        assert 'class Boot(FeatureBase):' in source

    def test_the_maintainer_is_whoever_was_given(self, nodes):
        assert ('<maintainer email="someone@example.com">someone</maintainer>'
                in self.written(nodes['elevator'])[os.path.join('elevator', 'package.xml')])


class TestWritingWithoutOverwriting:

    def test_a_file_that_is_not_there_is_written(self, tmp_path):
        written, kept = scaffold.write(str(tmp_path), {'a/b.txt': "hello\n"})

        assert written == ['a/b.txt']
        assert kept == []
        assert (tmp_path / 'a' / 'b.txt').read_text() == "hello\n"

    def test_work_already_done_is_kept(self, tmp_path):
        (tmp_path / 'a').mkdir()
        (tmp_path / 'a' / 'b.txt').write_text("mine\n")

        written, kept = scaffold.write(str(tmp_path), {'a/b.txt': "generated\n"})

        assert written == []
        assert kept == ['a/b.txt']
        assert (tmp_path / 'a' / 'b.txt').read_text() == "mine\n"

    def test_force_takes_a_file_back_to_the_generated_shape(self, tmp_path):
        (tmp_path / 'a').mkdir()
        (tmp_path / 'a' / 'b.txt').write_text("mine\n")

        written, kept = scaffold.write(str(tmp_path), {'a/b.txt': "generated\n"}, force=True)

        assert written == ['a/b.txt']
        assert (tmp_path / 'a' / 'b.txt').read_text() == "generated\n"

    def test_force_leaves_an_unchanged_file_alone(self, tmp_path):
        (tmp_path / 'a').mkdir()
        (tmp_path / 'a' / 'b.txt').write_text("generated\n")

        written, kept = scaffold.write(str(tmp_path), {'a/b.txt': "generated\n"}, force=True)

        assert written == []
        assert kept == ['a/b.txt']

    def test_a_second_run_adds_only_what_is_new(self, tmp_path):
        scaffold.write(str(tmp_path), {'a.txt': "one\n"})
        written, kept = scaffold.write(str(tmp_path), {'a.txt': "one\n", 'b.txt': "two\n"})

        assert written == ['b.txt']
        assert kept == ['a.txt']


class TestParametersWithNowhereToGo:

    def test_a_python_feature_with_parameters_is_reported(self, nodes, tmp_path):
        path = tmp_path / 'mapping.yaml'
        path.write_text(
            "nodes:\n  startup:\n    language: rclpy\n"
            "    features:\n      - navigation_velocity\n")

        node = scaffold.plan(MODEL, str(path))[0]

        assert [f.name for f in scaffold.unhosted_parameters(node)] == ['navigation_velocity']

    def test_a_cpp_feature_with_parameters_is_not(self, nodes):
        assert scaffold.unhosted_parameters(nodes['navigation']) == []
