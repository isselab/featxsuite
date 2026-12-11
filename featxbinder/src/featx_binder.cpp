// Copyright 2026 Jude Gyimah
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

/// A node that is nothing but a host for C++ features.
///
/// A feature is a class, so it needs a node to run on, and
/// `featxcli`'s `config/feature_node_mapping.yaml` says which node each
/// feature belongs to. Usually that is a node of the feature's own package —
/// `lift` and `drop` on `elevator` — and such a node hosts its features by
/// owning a `featx::FeatureHost`, which is all this process does.
///
/// It is here for the features that are given no node of their own, and as the
/// one thing you can always run: being an ordinary node, it answers to
/// `-r __node:=<name>`, so it can stand in for a node that is not written yet.
///
///     ros2 run featxbinder featx_binder
///     ros2 run featxbinder featx_binder --ros-args -r __node:=elevator
///
/// `featxbinder_py`'s `featx_py_binder` is the same thing for the features
/// written in Python. What the host expects of a feature, and the parameters
/// it is driven by, are documented on `featx::FeatureHost`.

#include <memory>

#include "featxbinder/feature_host.hpp"
#include "rclcpp/rclcpp.hpp"

int main(int argc, char ** argv)
{
  rclcpp::init(argc, argv);

  auto node = rclcpp::Node::make_shared("featx_binder");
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
