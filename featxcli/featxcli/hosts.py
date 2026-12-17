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

"""Binding a feature by naming it to the host that loads it.

A feature bound dynamically is a plugin in a host's process, and a host takes
one instruction: the ``features`` parameter, which lists the features it
should have. Binding is therefore reading that list, adding a name and setting
it back; unbinding is the same with the name removed. ``bound`` is the host's
answer — what is actually up — and the two are kept apart because a plugin
that fails to come up was asked for and is not bound.

Every host answers to this, so one code path binds a feature wherever it
belongs: `featx load` takes the node from the feature-node mapping and names
the feature to it, and nothing else differs between one node and another or
between the two languages.

The parameters are read and written over the hosts' own parameter services
rather than by running `ros2 param`, because the value has to carry its type:
a list of feature names is a string array, and an empty one — the last feature
unbound — is a string array too, which a value parsed from a command line
could not say.
"""

import atexit
import time

from featxcli import mapping

from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue

from rclpy.logging import get_logger

from ros2cli.node.direct import DirectNode

from ros2node.api import get_node_names

from ros2param.api import call_get_parameters, call_set_parameters, get_value

logger = get_logger('hosts')

#: The features a host has been asked for.
FEATURES = 'features'

#: The features a host actually has up, which it writes itself.
BOUND = 'bound'

#: Which binding phase the system is in: Early until the hosts are up.
BINDING_TIME = 'bindingTime'


#: How long to wait for a host to act on a changed list, and how often to look.
#: A host reconciles on a timer, so the answer is never immediate.
TIMEOUT = 5.0
INTERVAL = 0.1

#: How long to let the node list fill in before believing it is empty. A node
#: that is up is still discovered rather than known, and this command has only
#: just started.
DISCOVERY_TIMEOUT = 3.0

_direct = None


def node():
    """The node these calls are made from, brought up on first use.

    One node serves the whole command: discovering the hosts takes a moment,
    and binding then waits on `bound`, which is several reads.
    """
    global _direct

    if _direct is None:
        _direct = DirectNode(None)
        atexit.register(_release)

    return _direct.node


def _release():
    """Take the node down again, which also shuts rclpy down."""
    global _direct

    if _direct is not None:
        _direct.__exit__(None, None, None)
        _direct = None


def parameters(host, names):
    """Some of a host's parameters, in order, or None if it does not answer.

    A parameter the host has not set yet reads as None rather than as an
    error: `features` is declared by type and holds nothing until something
    is bound.
    """
    try:
        response = call_get_parameters(
            node=node(), node_name=host, parameter_names=list(names))
    except RuntimeError:
        return None

    return [get_value(parameter_value=value) for value in response.values]


def string_array(host, name):
    """One of a host's string-array parameters, or None if unreadable."""
    values = parameters(host, [name])

    if values is None:
        return None

    if values[0] is None:
        return []

    return [str(value) for value in values[0]]


def all_hosts():
    """Every node a feature may be brought up on, as the mapping names them.

    The mapping is the list: a configuration runs on the nodes its features
    belong to, which is why there is no fixed pair of hosts to ask.
    """
    return mapping.hosts()


def binding_time(host=None):
    """The binding phase the system reports, or None if nothing answers.

    Both hosts carry it and both flip it for the same reason, so the first one
    that answers is believed: the phase belongs to the configuration, not to a
    language, and a configuration may well be running with only one host up.
    """
    for candidate in [host] if host else running():
        values = parameters(candidate, [BINDING_TIME])

        if values is not None and values[0] is not None:
            return str(values[0])

    return None


def nodes():
    """Every node the system reports, by name."""
    return [found.full_name for found in get_node_names(node=node())]


def running(timeout=DISCOVERY_TIMEOUT):
    """The hosts that are up, which is what says a configuration is running.

    Read from the node list rather than by asking each host for a parameter:
    asking a host that is not there is a wait, and this is the check that runs
    before anything else. It is waited for, because a list that is still
    filling in looks exactly like a configuration that is not running.
    """
    deadline = time.monotonic() + timeout

    while True:
        up = set(nodes())
        found = [host for host in all_hosts() if host in up]

        if found or time.monotonic() >= deadline:
            return found

        time.sleep(INTERVAL)


def holding(feature_name):
    """The node that has this feature bound, or None if none has.

    Only the nodes that are up are asked, and every mapped node is asked
    rather than just the one the feature belongs to: a feature that was bound
    before the mapping changed is still found, and so can still be let go.
    """
    for host in running():
        bound = string_array(host, BOUND)

        if bound and feature_name in bound:
            return host

    return None


def up(feature_name, static_early=False):
    """Whether a feature is running, however it was bound.

    A plugin is named in the ``bound`` list of the host holding it. A feature
    bound static early never appears there: it was compiled into an executable
    and brought up with it rather than bound through a host, so what answers
    for it is the node of its own name being up.

    Which is why ``static_early`` has to be told, and only for a feature bound
    that way. A node is named after a feature of the same name whatever its
    binding, so that node is up as soon as the system starts -- it says the
    host is there to bind into, not that anything has been bound.
    """
    if holding(feature_name) is not None:
        return True

    return static_early and f"/{feature_name}" in nodes()


def bind(host, feature_name):
    """Ask a host for a feature. Returns (bound, message)."""
    asked = string_array(host, FEATURES)

    if asked is None:
        return False, f'{host} is not running, so nothing can be bound into it'

    if feature_name in (string_array(host, BOUND) or []):
        return True, f'{feature_name} is already bound'

    ok, message = _set(host, asked + [feature_name])

    if not ok:
        return False, message

    return _await(host, feature_name, wanted=True)


def unbind(host, feature_name):
    """Ask a host to let a feature go. Returns (unbound, message)."""
    asked = string_array(host, FEATURES)

    if asked is None:
        return False, f'{host} is not running, so nothing can be unbound from it'

    ok, message = _set(host, [name for name in asked if name != feature_name])

    if not ok:
        return False, message

    return _await(host, feature_name, wanted=False)


def _set(host, features):
    """Set a host's wanted list, reporting what the host said about it.

    A host refuses a feature it has no plugin for, and the reason it gives is
    the useful part of this: it is the message `featx load` prints.
    """
    parameter = Parameter(
        name=FEATURES,
        value=ParameterValue(
            type=ParameterType.PARAMETER_STRING_ARRAY,
            string_array_value=list(features)))

    try:
        response = call_set_parameters(
            node=node(), node_name=host, parameters=[parameter])
    except RuntimeError as error:
        return False, str(error)

    result = response.results[0]

    if not result.successful:
        return False, result.reason or f'{host} refused the {FEATURES} parameter'

    return True, result.reason


def _await(host, feature_name, wanted):
    """Wait for a host's own list to agree that a feature is up, or not.

    A host reconciles on a timer, so there is a moment after the parameter is
    set in which nothing has happened yet. Waiting for `bound` rather than
    trusting the set is also what catches a plugin that failed to come up: the
    host takes such a feature back out of both lists.
    """
    deadline = time.monotonic() + TIMEOUT

    while time.monotonic() < deadline:
        bound = string_array(host, BOUND)

        if bound is not None and (feature_name in bound) == wanted:
            return True, f'{host} reports {feature_name} ' + (
                'bound' if wanted else 'unbound')

        if wanted and feature_name not in (string_array(host, FEATURES) or []):
            # The host dropped it again, which it only does when the plugin
            # could not be brought up. Its log says why.
            return False, (
                f'{host} could not bring {feature_name} up; its log says why')

        time.sleep(INTERVAL)

    return False, f'{host} did not report {feature_name} within {TIMEOUT:g}s'
