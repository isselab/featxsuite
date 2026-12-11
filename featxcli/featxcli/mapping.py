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

"""Which node a feature belongs to.

A feature is a class, so it runs on a node rather than being one.
``config/feature_node_mapping.yaml`` says which node: the features listed
under a node are the ones that node brings up, the first of them usually being
the feature the node is named after.

The mapping is read rather than derived. Which package implements a feature is
discoverable — it is in the ament resource index, which :mod:`featxcli.plugins`
reads — but which node a feature should run on is a deployment decision: two
features from one package may belong on different nodes, and a node may host
features from several packages. So it is written down, and a feature missing
from the file is an error rather than a guess: a class with no node has nowhere
to run.
"""

import os

import yaml

#: The file, beside this module in the installed package.
FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'config', 'feature_node_mapping.yaml')

#: The key the nodes sit under.
ROOT = 'nodes'


class Malformed(Exception):
    """The mapping file is not a mapping of node names to feature lists."""


def nodes(path=None):
    """The mapping as ``{node name: [feature name]}``.

    A missing file reads as an empty mapping, which every caller already has
    to handle: it means no feature has a node, and each says so in its own
    terms rather than failing here.
    """
    path = path or FILE

    if not os.path.isfile(path):
        return {}

    with open(path, encoding='utf-8') as f:
        loaded = yaml.safe_load(f) or {}

    if not isinstance(loaded, dict):
        raise Malformed(f'{path}: expected {ROOT!r} at the top level')

    found = loaded.get(ROOT) or {}

    if not isinstance(found, dict):
        raise Malformed(f'{path}: {ROOT!r} must hold a node per key')

    out = {}

    for node, features in found.items():
        if features is None:
            features = []

        if not isinstance(features, list):
            raise Malformed(
                f'{path}: node {node!r} must list its features, one per line')

        out[str(node)] = [str(feature) for feature in features]

    return out


def node_for(feature_name, path=None):
    """The node a feature belongs to, as a ROS name, or None if unmapped."""
    for node, features in nodes(path).items():
        if feature_name in features:
            return absolute(node)

    return None


def hosts(path=None):
    """Every node the mapping names, as ROS names, in the file's order."""
    return [absolute(node) for node in nodes(path)]


def features_of(node_name, path=None):
    """The features mapped to one node, named absolutely or not."""
    wanted = absolute(node_name)

    for node, features in nodes(path).items():
        if absolute(node) == wanted:
            return list(features)

    return []


def absolute(node_name):
    """A node name as ROS gives it, so the file may leave the slash out."""
    return node_name if node_name.startswith('/') else '/' + node_name


def unmapped(feature_name, path=None):
    """What to tell someone whose feature has no node."""
    return (
        f'feature {feature_name!r} is not in {os.path.basename(path or FILE)}, '
        f'so there is no node to bring it up on. Add it under the node that '
        f'should host it, or under one of {", ".join(hosts(path)) or "no node"}')
