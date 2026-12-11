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

"""The base class every feature written in Python implements.

This is the rclpy counterpart of ``featx::FeatureBase``, and deliberately the
same two methods: a feature is a class, it is brought up on the binder's node
under its own name, and it is taken down again. A feature therefore reads the
same in either language, and ``featx load`` binds it by the same steps.
"""

import abc


class FeatureBase(abc.ABC):
    """A feature: a class the binder hosts, not a node of its own."""

    @abc.abstractmethod
    def initialize(self, node, name):
        """Bring the feature up.

        :param node: the binder's node, which hosts whatever the feature
            creates — publishers, subscriptions, timers, parameters.
        :param name: the feature's name in the model, which is also the prefix
            its parameters are declared under.
        """

    def shutdown(self):
        """Release whatever initialize() created.

        Called when the feature is unbound, before the instance is dropped. A
        feature that holds nothing beyond its own members needs nothing here,
        which is why this is not abstract. What does need undoing is whatever
        outlives the instance: a subscription or a timer created on the
        binder's node belongs to that node and goes on running until it is
        destroyed.
        """
