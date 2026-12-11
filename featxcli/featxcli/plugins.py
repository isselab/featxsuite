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

"""Locating a feature's implementation among the registered plugins.

This says what implements a feature, not where it runs: the node a feature is
brought up on comes from :mod:`featxcli.mapping`, which is written down rather
than discovered.

A feature is a class, and a feature bound dynamically is that class loaded as
a plugin: by ``pluginlib`` when it is written in C++ and by ``py_pluginlib``
when it is written in Python. Both announce what they provide in the ament
resource index, under the package that owns the base class the plugin derives
from, so asking the index which package provides a feature is what resolves
it.

That has three consequences worth knowing:

* featx needs no source tree at runtime, only the install space.
* A feature's package is discovered rather than derived from its parent, so no
  hardcoded list of which features are Python is needed.
* A feature whose plugin was never registered is reported as unregistered,
  instead of failing later with a confusing path error.

The two halves are read differently because only one of them has a Python
implementation to lean on: ``py_pluginlib`` is imported and asked, which also
picks up a feature registered through entry points, while the C++ half is read
from the index and the pluginlib XML it points at.
"""

import os
import re
import xml.etree.ElementTree as ET

from ament_index_python.resources import get_resource, get_resources

#: The hosts featxbinder ships, one per language, for features that are given
#: no node of their own. They are ordinary nodes: the mapping names them like
#: any other, and either can be run under another name with `-r __node:=`.
CPP_HOST = "/featx_binder"
PY_HOST = "/featx_py_binder"

#: The resource index type pluginlib registers a C++ feature under, which is
#: named after the package owning the base class.
CPP_GROUP = "featxbinder__pluginlib__plugin"

#: The base class a C++ feature derives from. A package may register plugins
#: of several base classes in one file, so this is what picks ours out.
CPP_BASE_CLASS = "featx::FeatureBase"

#: The package owning the base class a Python feature derives from, and the
#: base class itself. py_pluginlib takes the package to find the registrations
#: and the class to filter them; naming the class rather than importing it
#: keeps rclpy out of the command line.
PY_BASE_PACKAGE = "featxbinder_py"
PY_BASE_CLASS = "featxbinder_py.feature_base.FeatureBase"


class Ambiguous(Exception):
    """More than one package registers a plugin for the same feature."""


class Implementation:
    """Where a feature's plugin lives, and in which language."""

    def __init__(self, feature, package, plugin, language):
        self.feature = feature
        self.package = package
        self.plugin = plugin
        self.language = language

    def __str__(self):
        return f"{self.plugin} in {self.package} ({self.language})"


def find(feature_name):
    """Return the plugin implementing a feature, or None if none does.

    Both registries are searched, so a feature is found wherever it lives
    without featx being told which language implements it.
    """
    wanted = to_pascal_case(feature_name)
    found = []

    for package, plugin, language in _registered():
        if class_of(plugin) == wanted:
            found.append(
                Implementation(feature_name, package, plugin, language))

    if not found:
        return None

    if len(found) > 1:
        where = ", ".join(f"{i.package} ({i.language})" for i in found)
        raise Ambiguous(
            f"feature {feature_name!r} is provided by "
            f"more than one package: {where}"
        )

    return found[0]


def _registered():
    """Yield every registered feature plugin, in either language."""
    for registration in _cpp_registered():
        yield registration

    for registration in _py_registered():
        yield registration


def _cpp_registered():
    """Yield the C++ plugins registered against featx::FeatureBase."""
    try:
        packages = get_resources(CPP_GROUP)
    except Exception:  # noqa: BLE001 - an absent group is not an error
        return

    for package in sorted(packages):
        try:
            content, prefix = get_resource(CPP_GROUP, package)
        except Exception:  # noqa: BLE001 - skip a package we cannot read
            continue

        for entry in _index_entries(content):
            for plugin in _cpp_plugins(os.path.join(prefix, entry)):
                yield package, plugin, "rclcpp"


def _index_entries(content):
    """The description files one index entry names.

    pluginlib separates several of them with a semicolon, and a package that
    writes its marker by hand may use a line each, so both are read.
    """
    for entry in content.replace(";", "\n").splitlines():
        entry = entry.strip()
        if entry and not entry.startswith("#"):
            yield entry


def _cpp_plugins(path):
    """The lookup names a pluginlib description file declares for our base."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return

    libraries = root.findall("library") if root.tag == "class_libraries" else [root]

    for library in libraries:
        for declared in library.findall("class"):
            if (declared.get("base_class_type") or "").strip() != CPP_BASE_CLASS:
                continue

            # pluginlib looks a class up by its `name`, falling back to the
            # type when the registration gives none.
            lookup = (declared.get("name") or declared.get("type") or "").strip()

            if lookup:
                yield lookup


def _py_registered():
    """Yield the Python plugins registered against FeatureBase.

    py_pluginlib does the reading, so a feature registered through entry
    points rather than XML is found here exactly as the host finds it.
    """
    try:
        from py_pluginlib import ClassLoader
    except ImportError:
        return

    try:
        loader = ClassLoader(PY_BASE_PACKAGE, PY_BASE_CLASS)
    except Exception:  # noqa: BLE001 - nothing registered is not an error
        return

    for plugin in loader.get_declared_classes():
        yield loader.get_class_package(plugin), plugin, "rclpy"


def class_of(plugin):
    """The class name a lookup name ends in.

    A plugin is looked up as ``package/Class``, and its type carries a
    namespace in C++ or a module path in Python. What identifies a feature is
    the class alone: the package providing it is discovered rather than
    declared, and the namespace it was registered under is a convention.
    """
    tail = plugin.rsplit("/", 1)[-1]
    tail = tail.rsplit("::", 1)[-1]

    return tail.rsplit(".", 1)[-1]


def to_pascal_case(name):
    """Convert a feature name to the class name convention plugins use."""
    return "".join(word.capitalize() for word in re.split(r"[\s_-]+", name))
