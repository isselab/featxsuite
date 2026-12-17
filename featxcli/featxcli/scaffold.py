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

"""Writing the packages a feature model implies.

Three files already say everything a feature's implementation needs to be
started from: the model says what features there are and how each may be
bound, the feature-node mapping says which node hosts each one and in which
language, and the ament conventions say what a package of that shape looks
like. Deriving the packages from those is this module, so that adding a
feature to the model is enough to get a class that compiles, registers and
binds, with only its behaviour left to write.

What is derived, and from where:

* **Which packages exist** — one per node in the mapping, named after it,
  because a mapped node is launched as the executable of its own name in the
  package of its own name.
* **Which language** — the mapping's ``language``, since the language of a
  feature nobody has written yet is nowhere else to be found.
* **What is compiled in** — a feature bound ``static early`` whose node is
  named after it, which is the only arrangement that binding allows. It gets a
  header and an ``#ifdef`` in the node's ``main``; every other feature is a
  plugin.
* **What the node is** — a composition with that one feature compiled in, or,
  where nothing is compiled in, a pure host whose reason to exist is that the
  features mapped to it need somewhere to run.
* **Which plugins carry parameters** — a flag the model gives parameters to,
  by the same rule ``featx-lsp -sync`` follows, so the ``config/`` file sync
  delivers has a ``generate_parameter_library`` call waiting for it.

What is not derived is behaviour. Every feature comes out as a class that
initializes, logs and shuts down cleanly, and that is where a person takes
over. So nothing here ever overwrites a file that exists: the generated shape
is a starting point, and a second run fills in what is missing beside work
that has already been done.
"""

import os

from featxcli import mapping
from featxcli import static_binding
from featxcli.plugins import to_pascal_case

#: Where the feature packages live, beside this repository in the same src/.
#: The tool is not tied to one robot, so the directory is a sibling rather
#: than part of this repository, and -into points somewhere else as needed.
DESTINATION = 'packages'

#: The model the packages are derived from, beside the emitted JSON.
MODEL = 'features.ftx'

#: The package owning the C++ base class, the host and static_features.h.
CPP_OWNER = 'featxbinder'

#: The package owning the Python base class and host.
PY_OWNER = 'featxbinder_py'

#: The namespace a generated C++ feature class is written in. pluginlib looks
#: a class up by the name in plugins.xml rather than by its type, so the
#: namespace is a convention; it is the one the warehouse already uses.
CPP_NAMESPACE = 'featx_plugin'

#: How a parameter's value is printed, per model type, so that a generated
#: feature can show that its parameters arrived.
FORMATS = {
    'double': ('%.2f', ''),
    'int': ('%ld', ''),
    'bool': ('%d', ''),
    'string': ('%s', '.c_str()'),
}


class Feature:
    """One flag of the model, with what a generator needs to know about it."""

    def __init__(self, name, mode, time, params):
        self.name = name
        self.mode = mode
        self.time = time

        #: The parameters declared beneath it, as ``(name, type, default)``.
        self.params = params

    @property
    def static_early(self):
        """Whether this feature is compiled in rather than loaded."""
        return self.mode == 'Static' and self.time == 'Early'

    @property
    def class_name(self):
        """The class its implementation must be called."""
        return to_pascal_case(self.name)

    @property
    def binding(self):
        """How the feature binds, in the model's own words."""
        return f'{(self.mode or "?").lower()} {(self.time or "?").lower()}'


class Node:
    """One node of the mapping, and the package that implements it."""

    def __init__(self, name, language, features, compiled, params):
        #: The node, the package and the executable all carry this name.
        self.name = name
        self.language = language

        #: Every feature mapped here, in the mapping's order.
        self.features = features

        #: The one compiled in behind an ``#ifdef``, or None.
        self.compiled = compiled

        #: The features whose parameters the model declares.
        self.params = params

    @property
    def plugins(self):
        """The features loaded rather than compiled in."""
        return [f for f in self.features if f is not self.compiled]

    @property
    def python(self):
        """Whether this node's features are written in rclpy."""
        return self.language == mapping.PYTHON

    def library_of(self, feature):
        """The library a feature's plugin is built as.

        A feature of the node's own name cannot give its library that name:
        the executable has to carry it, since a mapped node is launched as the
        executable of its own name. Only a feature that is not compiled in can
        collide this way, which is why the suffix is not simply always there.
        """
        if feature.name == self.name:
            return feature.name + '_plugin'

        return feature.name


def read(model):
    """Every flag of an emitted model, as ``{name: Feature}``.

    Parameters are not flags and get no entry of their own: each is listed on
    the feature it is declared beneath, which is the feature whose node
    declares it.
    """
    out = {}

    def walk(entry):
        for child in entry.get('sub', []):
            if child.get('type') == 'flag':
                out[child['name']] = Feature(
                    child['name'],
                    child.get('bindingModeAllowed'),
                    child.get('bindingTimeAllowed'),
                    parameters_of(child))
                walk(child)

    walk(model or {})

    return out


def parameters_of(flag):
    """A flag's own typed parameters, as ``(name, type, default)``."""
    return [
        (child['name'], child['type'], child.get('default', ''))
        for child in flag.get('sub', [])
        if child.get('type') != 'flag'
    ]


def param_owners(model):
    """Which flags a parameter specification is generated for.

    This has to agree with ``featx-lsp -sync``, which writes those
    specifications, or a package would be given a ``config/`` file nothing
    builds, or a build rule for a file that never arrives. The rule is the
    one the emitter documents: a grouping is a choice point rather than a
    worker, so a parameter written at a grouping describes whichever
    alternative was selected and is declared on each of them instead.
    """
    out = set()

    def walk(entry, inherited):
        own = parameters_of(entry)
        children = [c for c in entry.get('sub', []) if c.get('type') == 'flag']
        is_flag = entry.get('type') == 'flag'

        if entry.get('grouping') and children:
            for child in children:
                walk(child, inherited + own)
            return

        if is_flag and inherited + own:
            out.add(entry['name'])

        for child in children:
            walk(child, [])

    for child in (model or {}).get('sub', []):
        walk(child, [])

    return out


def plan(model, path=None):
    """What each node in the mapping needs, as a list of :class:`Node`.

    A mapped feature the model does not declare is left out rather than
    generated: ``featx-lsp -lint -mapping`` reports that disagreement, and
    writing a class for a feature that is not in the model would entrench it.
    """
    known = read(model)
    owners = param_owners(model)

    out = []

    for name, mapped in mapping.nodes(path).items():
        features = [known[f] for f in mapped if f in known]

        compiled = None
        for feature in features:
            if feature.name == name and feature.static_early:
                compiled = feature

        out.append(Node(
            name=name,
            language=mapping.language_of(name, path),
            features=features,
            compiled=compiled,
            params=[f for f in features if f.name in owners],
        ))

    return out


def missing_from_model(model, path=None):
    """Mapped features the model does not declare, per node."""
    known = read(model)

    return {
        node: [f for f in mapped if f not in known]
        for node, mapped in mapping.nodes(path).items()
        if [f for f in mapped if f not in known]
    }


def unhosted_parameters(node):
    """A node's features whose parameters it has no way to declare.

    The model's parameters reach an implementation through
    ``generate_parameter_library``, which this generator wires up for C++ only.
    A Python feature that declares parameters would come out without them, so
    it is reported instead of being written as though the model said nothing.
    """
    if not node.python:
        return []

    return list(node.params)


def destination(start=None):
    """Where the feature packages go, or None when no workspace encloses us.

    The same walk `ros2 featx start_config` makes, so both verbs agree about
    which workspace they are working in.
    """
    workspace = static_binding.find_workspace(start)

    if workspace is None:
        return None

    return os.path.join(workspace, 'src', DESTINATION)


def fill(template, **values):
    """Substitute ``@NAME@`` placeholders.

    Not ``str.format`` or ``%``: these templates are C++, CMake and Python,
    which between them use braces, ``${}`` and ``%s`` for their own purposes,
    and a template that has to escape the language it generates is a template
    nobody can read.
    """
    out = template

    for key, value in values.items():
        out = out.replace('@' + key.upper() + '@', str(value))

    return out


GENERATED = 'ros2 featx scaffold'

PACKAGE_XML = '''<?xml version="1.0"?>
<?xml-model href="http://download.ros.org/schema/package_format3.xsd" \
schematypens="http://www.w3.org/2001/XMLSchema"?>
<package format="3">
  <name>@PACKAGE@</name>
  <version>0.0.0</version>
  <description>@DESCRIPTION@</description>
  <maintainer email="@EMAIL@">@MAINTAINER@</maintainer>
  <license>@LICENSE@</license>

@DEPENDS@
  <export>
    <build_type>@BUILD_TYPE@</build_type>
  </export>
</package>
'''

CMAKELISTS = '''cmake_minimum_required(VERSION 3.8)
project(@PACKAGE@)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# find dependencies
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(pluginlib REQUIRED)
find_package(featxbinder REQUIRED)   # featx::FeatureBase and featx::FeatureHost
@FIND_PARAMS@@INCLUDES@
# The features bound late: one plugin library each.
@LIBRARIES@
@TARGET_DEPENDS@
@PARAMS@# One call for the package, naming featxbinder as the package that owns the
# base class: that is what names the ament index entry `featx load` reads.
pluginlib_export_plugin_description_file(featxbinder plugins.xml)

@NODE_COMMENT@
add_executable(@PACKAGE@ src/@MAIN@.cpp)
ament_target_dependencies(@PACKAGE@ rclcpp featxbinder)
@INSTALL_INCLUDE@
install(TARGETS
@INSTALL_TARGETS@
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION lib/${PROJECT_NAME}
)

ament_package()
'''

CPP_PLUGINS_XML = '''<!-- The features this package provides as plugins, read by pluginlib through
     the ament resource index. The base class says where the registration is
     looked for: featxbinder__pluginlib__plugin. -->
<class_libraries>
@LIBRARIES@</class_libraries>
'''

CPP_PLUGIN_ENTRY = '''  <library path="@LIBRARY@">
    <class name="@PACKAGE@/@CLASS@" type="@NAMESPACE@::@CLASS@"
           base_class_type="featx::FeatureBase">
      <description>The @FEATURE@ feature.</description>
    </class>
  </library>
'''

CPP_HEADER = '''#ifndef @GUARD@
#define @GUARD@

#include <string>

#include "featxbinder/feature_base.hpp"
#include "rclcpp/rclcpp.hpp"

/// The `@FEATURE@` feature.
///
/// Bound `@BINDING@`, so it is compiled into the executable of its own name
/// behind its `#ifdef` rather than loaded as a plugin. It is the same kind of
/// class as any other feature all the same: a `featx::FeatureBase` that is
/// handed a node rather than being one.
class @CLASS@ : public featx::FeatureBase
{
public:
  void initialize(
    const rclcpp::Node::SharedPtr & node,
    const std::string & name) override
  {
    node_ = node;
    RCLCPP_INFO(node_->get_logger(), "Hello from the %s feature", name.c_str());
  }

  void shutdown() override
  {
    node_.reset();
  }

private:
  rclcpp::Node::SharedPtr node_;
};

#endif  // @GUARD@
'''

CPP_PLUGIN = '''@MEMORY@#include <string>

#include "featxbinder/feature_base.hpp"
#include "rclcpp/rclcpp.hpp"
@PARAM_INCLUDE@
namespace @NAMESPACE@
{

/// The `@FEATURE@` feature.
///
/// Bound `@BINDING@`, so it is loaded as a plugin rather than compiled in.
/// There is no node of its own here and no NodeOptions: the host's node is
/// handed to initialize, and whatever this feature publishes, subscribes to or
/// declares belongs to that node.
class @CLASS@ : public featx::FeatureBase
{
public:
  void initialize(
    const rclcpp::Node::SharedPtr & node,
    const std::string & name) override
  {
    node_ = node;@PARAM_INIT@
    RCLCPP_INFO(node_->get_logger(), "Hello from the %s feature", name.c_str());@PARAM_LOG@
  }

  void shutdown() override
  {
@PARAM_RESET@    node_.reset();
  }

private:
  rclcpp::Node::SharedPtr node_;@PARAM_MEMBERS@
};

}  // namespace @NAMESPACE@

#include "pluginlib/class_list_macros.hpp"
PLUGINLIB_EXPORT_CLASS(@NAMESPACE@::@CLASS@, featx::FeatureBase)
'''

CPP_PARAM_INIT = '''

    // The parameters come from the feature model, generated from
    // config/@FEATURE@_params.yaml. The listener declares them on the host's
    // node beneath this feature's own name, so a sibling feature declaring a
    // parameter of the same name does not collide.
    param_listener_ = std::make_shared<@FEATURE@::ParamListener>(
      node_->get_node_parameters_interface(), name);
    params_ = param_listener_->get_params();
'''

CPP_PARAM_MEMBERS = '''
  std::shared_ptr<@FEATURE@::ParamListener> param_listener_;
  @FEATURE@::Params params_;'''

CPP_COMPOSITION = '''/// The node the `@PACKAGE@` features run on.
///
/// It does both of the things a node can do for features. `@COMPILED@` itself is
/// bound `@BINDING@`, so it is compiled in behind its `#ifdef` and brought
/// up here by hand; @PLUGIN_PROSE@ @PLUGIN_VERB@ plugins, and the
/// `featx::FeatureHost` this node owns brings up whichever of them
/// `featx load` names to it.

#include <memory>

#include "featxbinder/feature_host.hpp"
#include "featxbinder/static_features.h"
#include "rclcpp/rclcpp.hpp"

#ifdef @MACRO@
    #include "@PACKAGE@/@COMPILED@.hpp"
#else
    #pragma message("Static feature @CLASS@ not selected")
#endif

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);

  auto node = rclcpp::Node::make_shared("@PACKAGE@");

  #ifdef @MACRO@
  @CLASS@ @COMPILED@;
  @COMPILED@.initialize(node, "@COMPILED@");
  #endif

  // Whatever else the mapping gives /@PACKAGE@: @PLUGIN_LIST@.
  featx::FeatureHost host(node);

  RCLCPP_INFO(
    node->get_logger(), "%s running with %zu feature plugin(s) registered",
    node->get_name(), host.registered());

  // Several features share this process, so they are spun on several threads
  // rather than taking turns behind each other's callbacks.
  rclcpp::executors::MultiThreadedExecutor executor;
  executor.add_node(node);
  executor.spin();

  #ifdef @MACRO@
  @COMPILED@.shutdown();
  #endif

  rclcpp::shutdown();
  return 0;
}
'''

CPP_HOST = '''/// The node the `@PACKAGE@` features run on.
///
/// Nothing is compiled into this node: no feature mapped to it is bound
/// `static early`, so every one of them is a plugin brought up by the
/// `featx::FeatureHost` this node owns. That makes the node a pure host — the
/// executable exists so that the features the mapping gives /@PACKAGE@ have
/// somewhere to run.

#include <memory>

#include "featxbinder/feature_host.hpp"
#include "rclcpp/rclcpp.hpp"

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);

  auto node = rclcpp::Node::make_shared("@PACKAGE@");

  // Whatever the mapping gives /@PACKAGE@: @PLUGIN_LIST@.
  featx::FeatureHost host(node);

  RCLCPP_INFO(
    node->get_logger(), "%s running with %zu feature plugin(s) registered",
    node->get_name(), host.registered());

  // Several features share this process, so they are spun on several threads
  // rather than taking turns behind each other's callbacks.
  rclcpp::executors::MultiThreadedExecutor executor;
  executor.add_node(node);
  executor.spin();

  rclcpp::shutdown();
  return 0;
}
'''

PY_SETUP = '''from py_pluginlib.export import plugin_description_data_files

from setuptools import find_packages, setup

package_name = '@PACKAGE@'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        # The features this package provides, as py_pluginlib plugins. The
        # helper installs plugins.xml and keeps the ament index marker under
        # resource/ in step with it; the marker is committed, so a build never
        # has to write into the source tree.
    ] + plugin_description_data_files(package_name, '@PY_OWNER@', 'plugins.xml'),
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='@MAINTAINER@',
    maintainer_email='@EMAIL@',
    description='@DESCRIPTION@',
    license='@LICENSE@',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            # The node the mapping names. The features themselves are classes
            # the host loads, so they have no script of their own.
            '@PACKAGE@ = @PACKAGE@.host:main',
        ],
    },
)
'''

PY_SETUP_CFG = '''[develop]
script_dir=$base/lib/@PACKAGE@
[install]
install_scripts=$base/lib/@PACKAGE@
'''

PY_PLUGINS_XML = '''<!-- The Python features this package provides, read by py_pluginlib through
     the ament resource index. The base class says where the registration is
     looked for: @PY_OWNER@__py_pluginlib__plugin. -->
<class_libraries>
@LIBRARIES@</class_libraries>
'''

PY_PLUGIN_ENTRY = '''  <library path="@PACKAGE@.@FEATURE@">
    <class name="@PACKAGE@/@CLASS@"
           type="@PACKAGE@.@FEATURE@.@CLASS@"
           base_class_type="@PY_OWNER@.feature_base.FeatureBase">
      <description>The @FEATURE@ feature.</description>
    </class>
  </library>
'''

PY_PLUGIN = '''"""The ``@FEATURE@`` feature."""

from @PY_OWNER@ import FeatureBase


class @CLASS@(FeatureBase):
    """A feature, so a class rather than a node.

    Bound ``@BINDING@``. It is handed the host's node by :meth:`initialize`,
    and whatever it publishes, subscribes to or declares belongs to that node.
    Its parameters, if it had any, would sit beneath ``name``.
    """

    def __init__(self):
        self.node = None

    def initialize(self, node, name):
        self.node = node
        node.get_logger().info(f'{name} feature activated')

    def shutdown(self):
        self.node = None
'''

PY_HOST = '''"""The node the Python features run on.

``@PACKAGE@`` is the node featxcli's ``feature_node_mapping.yaml`` gives
@PLUGIN_PROSE@ to, so it has to be up for `featx load` to have anything to name
them to. A node hosts features by owning a
:class:`@PY_OWNER@.host.FeatureHost`, and that is all this process is.

None of these features is bound ``static early`` -- a Python feature cannot be
-- so there is nothing compiled in here: every feature this node brings up is
a plugin the host loads.
"""

from @PY_OWNER@ import FeatureHost

import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node


def main(args=None):
    rclpy.init(args=args)

    node = Node('@PACKAGE@')
    host = FeatureHost(node)

    node.get_logger().info(
        f'{node.get_name()} running with '
        f'{host.registered()} feature plugin(s) registered')

    # Several features share this process, so they are spun on several threads
    # rather than taking turns behind each other's callbacks.
    executor = MultiThreadedExecutor()
    executor.add_node(node)

    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        host.unbind_all()
        node.destroy_node()

        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
'''


def prose(names, empty='nothing'):
    """A list of names as English, for a comment a person reads."""
    names = list(names)

    if not names:
        return empty
    if len(names) == 1:
        return names[0]

    return ', '.join(names[:-1]) + ' and ' + names[-1]


def files(node, maintainer, email, license_name):
    """Every file a node's package is made of, as ``{relative path: text}``.

    Paths are relative to the directory holding the feature packages, so the
    first segment is the package's own name. Nothing is read or written here:
    a plan goes in and text comes out, which is what makes the shape of a
    generated package something a test can state.
    """
    if node.python:
        return _python_files(node, maintainer, email, license_name)

    return _cpp_files(node, maintainer, email, license_name)


def _common(node, maintainer, email, license_name):
    """The substitutions every file of a package shares."""
    return {
        'package': node.name,
        'maintainer': maintainer,
        'email': email,
        'license': license_name,
        'py_owner': PY_OWNER,
        'namespace': CPP_NAMESPACE,
        'plugin_list': ', '.join(f.name for f in node.plugins) or 'nothing',
        'plugin_prose': prose(f.name for f in node.plugins),
        'plugin_verb': 'is' if len(node.plugins) == 1 else 'are',
    }


def _describe(node):
    """What the package.xml says this package is."""
    names = prose(f.name for f in node.features)

    if node.compiled is not None:
        return (f'The {node.name} features: the node {node.name} runs on, '
                f'and {prose(f.name for f in node.plugins)} as plugins')

    return f'The node {node.name} and the features it hosts: {names}'


def _depends(items):
    """A package.xml dependency block, one tag per line."""
    return ''.join(f'  <depend>{item}</depend>\n' for item in items)


def _cpp_files(node, maintainer, email, license_name):
    shared = _common(node, maintainer, email, license_name)
    out = {}

    def path(*parts):
        return os.path.join(node.name, *parts)

    # --- the package itself ------------------------------------------- #
    depends = ['rclcpp', 'pluginlib', CPP_OWNER]

    if node.params:
        depends.append('generate_parameter_library')

    out[path('package.xml')] = fill(
        PACKAGE_XML,
        **shared,
        description=_describe(node),
        build_type='ament_cmake',
        depends='  <buildtool_depend>ament_cmake</buildtool_depend>\n\n'
                + _depends(depends))

    # --- the features bound late -------------------------------------- #
    entries = ''

    for feature in node.plugins:
        library = node.library_of(feature)

        entries += fill(
            CPP_PLUGIN_ENTRY, **shared,
            library=library, feature=feature.name, **{'class': feature.class_name})

        out[path('src', feature.name + '.cpp')] = _cpp_plugin(node, feature, shared)

    if node.plugins:
        out[path('plugins.xml')] = fill(CPP_PLUGINS_XML, libraries=entries)

    # --- the feature compiled in -------------------------------------- #
    if node.compiled is not None:
        guard = f'{node.name.upper()}__{node.compiled.name.upper()}_HPP_'

        out[path('include', node.name, node.compiled.name + '.hpp')] = fill(
            CPP_HEADER, guard=guard, feature=node.compiled.name,
            binding=node.compiled.binding,
            **{'class': node.compiled.class_name})

        out[path('src', node.name + '.cpp')] = fill(
            CPP_COMPOSITION, **shared,
            compiled=node.compiled.name,
            macro=node.compiled.name.upper(),
            binding=node.compiled.binding,
            **{'class': node.compiled.class_name})
    else:
        out[path('src', 'host.cpp')] = fill(CPP_HOST, **shared)

    out[path('CMakeLists.txt')] = _cmakelists(node, shared)

    return out


def _cpp_plugin(node, feature, shared):
    """One C++ feature, with its parameters wired up when it has any."""
    parameterised = feature in node.params

    if not parameterised:
        return fill(
            CPP_PLUGIN, **shared, feature=feature.name, binding=feature.binding,
            memory='', param_include='', param_init='', param_log='', param_reset='',
            param_members='', **{'class': feature.class_name})

    log = ''

    # One parameter is printed, so that a generated feature shows its
    # parameters arriving rather than only declaring them.
    if feature.params:
        name, kind, _ = feature.params[0]
        spec, accessor = FORMATS.get(kind, ('%s', ''))
        log = (f'\n    RCLCPP_INFO(node_->get_logger(), "{name} is {spec}", '
               f'params_.{name}{accessor});')

    return fill(
        CPP_PLUGIN, **shared, feature=feature.name, binding=feature.binding,
        memory='#include <memory>\n',
        param_include=f'#include "{node.name}/{feature.name}_parameters.hpp"\n',
        param_init=fill(CPP_PARAM_INIT, feature=feature.name),
        param_log=log,
        param_reset='    param_listener_.reset();\n',
        param_members=fill(CPP_PARAM_MEMBERS, feature=feature.name),
        **{'class': feature.class_name})


def _cmakelists(node, shared):
    """The build, which has to name every library and every parameter file."""
    libraries = ''
    depends = ''
    params = ''
    targets = [node.name]

    for feature in node.plugins:
        library = node.library_of(feature)
        targets.append(library)

        libraries += f'add_library({library} SHARED src/{feature.name}.cpp)\n'
        depends += f'ament_target_dependencies({library} rclcpp pluginlib {CPP_OWNER})\n'

    for feature in node.params:
        library = node.library_of(feature)

        params += (
            f'generate_parameter_library({feature.name}_parameters '
            f'config/{feature.name}_params.yaml)\n'
            f'target_link_libraries({library} {feature.name}_parameters)\n')

    if params:
        params = (
            '# Each feature\'s parameters come from the feature model, delivered by\n'
            '# `featx-lsp -sync`. Edit the model, not these files.\n'
            + params + '\n')

    if node.compiled is not None:
        node_comment = (f'# The node the features run on, with `{node.compiled.name}` '
                        f'itself compiled into it.')
        includes = '\ninclude_directories(include)\n'
        install_include = '\ninstall(\n  DIRECTORY include/\n  DESTINATION include/\n)\n'
    else:
        node_comment = ('# The node the features run on. It is nothing but a host, so it '
                        'has no\n# feature of its own compiled in and no static_features.h.')
        includes = ''
        install_include = ''

    body = fill(
        CMAKELISTS, **shared,
        find_params='find_package(generate_parameter_library REQUIRED)\n'
                    if node.params else '',
        includes=includes,
        libraries=libraries,
        target_depends=depends,
        params=params,
        node_comment=node_comment,
        main=node.name if node.compiled is not None else 'host',
        install_include=install_include,
        install_targets='\n'.join(f'  {target}' for target in targets))

    # A node with nothing to load needs no description file and no export.
    if not node.plugins:
        body = body.replace(
            '# One call for the package, naming featxbinder as the package that owns the\n'
            '# base class: that is what names the ament index entry `featx load` reads.\n'
            'pluginlib_export_plugin_description_file(featxbinder plugins.xml)\n\n', '')
        body = body.replace('# The features bound late: one plugin library each.\n\n\n', '')

    return body


def _python_files(node, maintainer, email, license_name):
    shared = _common(node, maintainer, email, license_name)
    out = {}

    def path(*parts):
        return os.path.join(node.name, *parts)

    out[path('package.xml')] = fill(
        PACKAGE_XML, **shared,
        description=_describe(node),
        build_type='ament_python',
        depends=(_depends(['rclpy', 'py_pluginlib', PY_OWNER])
                 + '\n  <test_depend>python3-pytest</test_depend>\n'))

    out[path('setup.py')] = fill(PY_SETUP, **shared, description=_describe(node))
    out[path('setup.cfg')] = fill(PY_SETUP_CFG, **shared)

    # The ament index marker saying the package exists, and the one saying it
    # registers plugins. Both are committed so that no build writes into the
    # source tree.
    out[path('resource', node.name)] = ''
    out[path('resource', PY_OWNER + '__py_pluginlib__plugin', node.name)] = (
        f'share/{node.name}/plugins.xml\n')

    out[path(node.name, '__init__.py')] = ''
    out[path(node.name, 'host.py')] = fill(PY_HOST, **shared)

    entries = ''

    for feature in node.plugins:
        entries += fill(
            PY_PLUGIN_ENTRY, **shared, feature=feature.name,
            **{'class': feature.class_name})

        out[path(node.name, feature.name + '.py')] = fill(
            PY_PLUGIN, **shared, feature=feature.name, binding=feature.binding,
            **{'class': feature.class_name})

    if node.plugins:
        out[path('plugins.xml')] = fill(PY_PLUGINS_XML, **shared, libraries=entries)

    return out


def write(root, wanted, force=False):
    """Put the generated files on disk, leaving written work alone.

    A file that exists is kept, not overwritten: everything here is a starting
    point, and the behaviour a person adds to it is the part that matters. The
    report says which files were written and which were already there, so a
    second run after a change to the model reads as what it is — the new
    features arriving beside the old ones.

    ``force`` rewrites a file whose content has drifted from the generated
    shape, for taking a package back to it deliberately.

    Returns ``(written, kept)``, both sorted lists of relative paths.
    """
    written = []
    kept = []

    for relative in sorted(wanted):
        target = os.path.join(root, relative)

        if os.path.exists(target):
            if not force or _read_text(target) == wanted[relative]:
                kept.append(relative)
                continue

        parent = os.path.dirname(target)

        if parent:
            os.makedirs(parent, exist_ok=True)

        with open(target, 'w', encoding='utf-8') as f:
            f.write(wanted[relative])

        written.append(relative)

    return written, kept


def _read_text(path):
    """A file's text, or None where it cannot be read as text."""
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None
