"""Bring up the nodes the features belong to, and the features bound early.

Two things are launched here, and both are read rather than listed.

The **hosts** are the nodes featxcli's `config/feature_node_mapping.yaml`
names. A feature is a class, so it runs on a node, and that file says which
node each feature runs on; a node that is named there has to be up for
`featx load` to have anything to name a feature to. A mapped node is launched
as the executable of its own name in the package of its own name, which is the
convention the mapping is written in — `elevator` hosts its features in
package `elevator`. The two nodes this package and `featxbinder_py` provide,
`featx_binder` and `featx_py_binder`, are the exception, being ours; map a
feature to one of them by name and it comes up like any other host.

The **early features** are launched beside them, as nodes of their own. Which
features those are is read from the configuration model, so this file and
`featx load` cannot disagree about what is selected. Editing the configuration
is enough to change what comes up. Early and static also means compiled in:
such a feature is behind its own `#ifdef` and is only in the binary when the
configuration selected it before the build. The late ones are bound
afterwards, with `featx load`.

The two lists usually overlap, since the node a group of features belongs to
is normally the one its early feature is compiled into. Such a node is
launched once, and it both brings its own feature up and hosts the others.
"""

import os

from ament_index_python.packages import PackageNotFoundError, get_package_prefix
from featxcli import mapping
from featxcli.configurator import Configurator
from launch import LaunchDescription
from launch.actions import LogInfo
from launch_ros.actions import Node

#: The hosts featxbinder and featxbinder_py provide themselves, by node name.
#: Every other mapped node is launched from the package of its own name.
OWN_HOSTS = {
    'featx_binder': ('featxbinder', 'featx_binder'),
    'featx_py_binder': ('featxbinder_py', 'featx_py_binder'),
}


def early_features():
    """The features the configuration selects for early binding."""
    configs = Configurator().readConfigs()

    if not configs:
        # readConfigs logs what went wrong. Failing here is deliberate:
        # bringing up nothing at all is worse than refusing to launch.
        raise RuntimeError(
            "could not read the configuration model, so the early features "
            "are unknown"
        )

    # A parameter has no binding of its own and so no bindingTime: it is
    # bound with the flag it belongs to, never launched as a node.
    return [
        config["name"]
        for config in configs["configs"]
        if config.get("bindingTime") == "Early" and config["isSelected"]
    ]


def executable_of(node_name):
    """Where a node's executable is installed, or None if it is not.

    By convention a node is the executable of its own name in the package of
    its own name; the hosts this suite ships are listed instead, since they
    are named after what they do rather than after a feature.
    """
    package, executable = OWN_HOSTS.get(node_name, (node_name, node_name))

    try:
        prefix = get_package_prefix(package)
    except PackageNotFoundError:
        return None

    for candidate in (os.path.join(prefix, "lib", package, executable),
                      os.path.join(prefix, "lib", executable)):
        if os.path.isfile(candidate):
            return package, executable

    return None


def check_bindable_early(feature):
    """Fail early, and legibly, for a feature that cannot be a standalone node.

    An early feature is compiled into an executable named after it, in a
    package named after it. That holds for the groupings in the model, which
    are one package each, but not for a feature that only ships plugins: those
    are bound later into the node they belong to, and launching one as a node
    would fail inside ros2 with nothing to say which feature was at fault.
    """
    if executable_of(feature) is None:
        raise RuntimeError(
            f"feature {feature!r} is selected for early binding, but no "
            f"{feature!r} executable is installed from a package of that "
            f"name, so it has no node to launch. A feature that only provides "
            f"a plugin is bound late, with `featx load`"
        )

    return feature


def generate_launch_description():
    early = [check_bindable_early(feature) for feature in early_features()]

    actions = [
        Node(package=feature, executable=feature, name=feature, output='screen')
        for feature in early
    ]

    for node_name in mapping.nodes():
        if node_name in early:
            # Already launched above: its own feature is compiled into it, and
            # the host it owns picks the rest of its features up.
            continue

        found = executable_of(node_name)

        if found is None:
            # Not fatal: a node that is not written yet costs only the
            # features mapped to it, and saying so is more use than refusing
            # to bring the rest of the configuration up.
            actions.append(LogInfo(
                msg=f"featx: node '{node_name}' is in the feature-node mapping "
                    f"but installs no executable of that name, so the features "
                    f"mapped to it cannot be bound"))
            continue

        package, executable = found
        actions.append(
            Node(package=package, executable=executable,
                 name=node_name, output='screen'))

    return LaunchDescription(actions)
