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

"""A node that is nothing but a host for Python features.

A feature is a class, so it needs a node to run on, and featxcli's
``config/feature_node_mapping.yaml`` says which node each feature belongs to.
Usually that is a node of the feature's own package -- ``boot`` and
``init_checks`` on ``py_plugin_executor`` -- and such a node hosts its
features by owning a :class:`featxbinder_py.host.FeatureHost`, which is all
this process does.

It is here for the features that are given no node of their own, and as the
one thing you can always run: being an ordinary node, it answers to
``-r __node:=<name>``, so it can stand in for a node that is not written yet::

    ros2 run featxbinder_py featx_py_binder
    ros2 run featxbinder_py featx_py_binder --ros-args -r __node:=py_plugin_executor

``featxbinder``'s ``featx_binder`` is the same thing for the features written
in C++. What the host expects of a feature, and the parameters it is driven
by, are documented on :class:`featxbinder_py.host.FeatureHost`.
"""

from featxbinder_py.host import FeatureHost

import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node


def main(args=None):
    rclpy.init(args=args)

    node = Node('featx_py_binder')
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
