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

"""Hosting on one node the Python features that are bound dynamically.

A feature is a class, so it runs on a node rather than being one. A node that
gives features a home owns a :class:`FeatureHost`, and that is the whole of
what it takes: the host declares the parameters, loads the plugins with
``py_pluginlib`` and brings each one up on the node it was given.

Which features are bound is said by one parameter, ``features``::

    ros2 param set /py_plugin_executor features "['boot', 'init_checks']"

A name that appears in that list is bound, a name that disappears is unbound,
and which plugin implements a name is found from the name itself in
``PascalCase``. A second parameter, ``bound``, is the host's own answer: the
features that are actually up, which is not the same list as the one that was
asked for. ``featx::FeatureHost`` is the same thing for rclcpp, parameter for
parameter, which is what lets ``featx load`` treat the two languages alike.

Which node a feature belongs to is not this class's business. It binds
whatever it is named, and featxcli's feature-node mapping decides which host
gets asked.
"""

import re

from featxbinder_py.feature_base import FeatureBase

from py_pluginlib import ClassLoader
from py_pluginlib.exceptions import PluginlibException

from rcl_interfaces.msg import SetParametersResult

from rclpy.parameter import Parameter

#: The package that owns FeatureBase, which is the ament resource type
#: py_pluginlib reads a feature's registration from.
BASE_PACKAGE = 'featxbinder_py'

#: How often what is bound is brought into line with what is wanted.
RECONCILE_PERIOD = 0.1

_SEPARATORS = re.compile(r'[\s_-]+')


def class_name(feature):
    """The class a feature's plugin must be named.

    ``to_loading`` is implemented by ``ToLoading``. featxcli, featx-lsp and
    the rclcpp host derive it the same way, lowercasing the rest of each word
    included, so none of them can disagree about which class to look for.
    """
    return ''.join(word.capitalize() for word in _SEPARATORS.split(feature) if word)


class FeatureHost:
    """Brings features up on the node it is given."""

    def __init__(self, node):
        self._node = node
        self._loader = ClassLoader(BASE_PACKAGE, FeatureBase)
        self._bound = {}
        self._published = None

        node.declare_parameter('bindingTime', 'Early')
        node.declare_parameter('features', Parameter.Type.STRING_ARRAY)
        node.declare_parameter('bound', Parameter.Type.STRING_ARRAY)

        node.add_on_set_parameters_callback(self._validate)

        # A feature named on the command line is honoured, and was set before
        # the callback above existed, so the wanted list starts from whatever
        # the parameter already holds. Declaring it by type alone leaves it
        # uninitialized until something is bound, which `get_parameter` refuses
        # to read at all, so it is read through `get_parameter_or` and an empty
        # list is written in its place.
        wanted = node.get_parameter_or('features').value

        if wanted is None:
            wanted = []
            node.set_parameters(
                [Parameter('features', Parameter.Type.STRING_ARRAY, [])])

        self._desired = list(wanted)

        # The configuration is up, which is what makes a late binding legal.
        node.set_parameters([Parameter('bindingTime', Parameter.Type.STRING, 'Late')])

        # Binding happens here rather than in the parameter callback, which
        # only validates: one code path then brings up a feature named on the
        # command line and one named later over ROS.
        self._timer = node.create_timer(RECONCILE_PERIOD, self._reconcile)

    def registered(self):
        """How many feature plugins this host can load."""
        return len(self._loader.get_declared_classes())

    def unbind_all(self):
        """Shut every bound feature down, for when the node itself is going."""
        self._desired = []
        self._reconcile()

    def _validate(self, params):
        """Check a ``features`` list before it is accepted.

        Refusing an unknown name here is what lets `featx load` report the
        mistake: the parameter set fails with the reason, instead of
        succeeding and leaving the failure in this process's log.
        """
        for param in params:
            if param.name != 'features':
                continue

            wanted = list(param.value or [])

            for name in wanted:
                if self._lookup_for(name) is None:
                    return SetParametersResult(
                        successful=False,
                        reason=f"no feature plugin is registered as "
                               f"'{class_name(name)}' for feature '{name}'")

            self._desired = wanted

        return SetParametersResult(successful=True)

    def _reconcile(self):
        """Bring what is bound into line with what is wanted."""
        wanted = list(self._desired)

        # Unbind first, so replacing a feature within one set never has the
        # old and the new instance up at the same time.
        for name in [n for n in self._bound if n not in wanted]:
            self._node.get_logger().info(f'Unbinding feature {name}')
            feature, lookup = self._bound.pop(name)

            try:
                feature.shutdown()
            except Exception as e:  # noqa: BLE001 - a feature must not take the host down
                self._node.get_logger().error(f'{name} failed to shut down cleanly: {e}')

            # As close as Python gets to closing the library: the module stays
            # imported, and only this loader's reference to the class is
            # dropped. See py_pluginlib's unload_class.
            self._loader.unload_class(lookup)

        for name in wanted:
            if name not in self._bound:
                self._bind(name)

        self._publish_bound()

    def _publish_bound(self):
        """Say which features are up, for whoever asked for them."""
        names = sorted(self._bound)

        # Written only when it changes, rather than at every tick.
        if names != self._published:
            self._published = names
            self._node.set_parameters(
                [Parameter('bound', Parameter.Type.STRING_ARRAY, names)])

    def _bind(self, name):
        lookup = self._lookup_for(name)

        if lookup is None:
            self._drop(name, f"no plugin is registered as '{class_name(name)}'")
            return

        try:
            feature = self._loader.create_instance(lookup)
            feature.initialize(self._node, name)
        except PluginlibException as e:
            self._drop(name, str(e))
            return
        except Exception as e:  # noqa: BLE001 - a feature must not take the host down
            self._drop(name, f'{type(e).__name__}: {e}')
            return

        self._bound[name] = (feature, lookup)
        self._node.get_logger().info(f'Bound feature {name} from plugin {lookup}')

    def _drop(self, name, why):
        """Take a feature that could not be bound back out of the list.

        The parameter is the record of what is bound, so leaving a name in it
        that nothing is running for would make it a record of what was asked
        for instead. `featx load` reads the list back and so reports the
        failure.
        """
        self._node.get_logger().error(f'Could not bind feature {name}: {why}')

        self._desired = [wanted for wanted in self._desired if wanted != name]
        self._node.set_parameters(
            [Parameter('features', Parameter.Type.STRING_ARRAY, self._desired)])

    def _lookup_for(self, feature):
        """The registered plugin implementing a feature, or None if none does."""
        wanted = class_name(feature)

        for declared in self._loader.get_declared_classes():
            # py_pluginlib looks a class up as `package/Class`, as pluginlib
            # does. What identifies a feature is the class alone: the package
            # providing it is discovered rather than declared.
            if declared.rsplit('/', 1)[-1].rsplit('.', 1)[-1] == wanted:
                return declared

        return None
