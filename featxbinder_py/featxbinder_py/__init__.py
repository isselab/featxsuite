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

"""The rclpy half of feature binding: the base class and the host.

``featxbinder`` owns ``featx::FeatureBase`` for the features written in C++.
This package owns :class:`FeatureBase` for the ones written in Python, and the
host that loads them with ``py_pluginlib``. It is a package of its own because
the base class a Python feature derives from has to be importable from Python,
which an ament_cmake package cannot offer.
"""

from featxbinder_py.feature_base import FeatureBase
from featxbinder_py.host import FeatureHost

__all__ = ['FeatureBase', 'FeatureHost']
