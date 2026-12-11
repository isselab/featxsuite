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

#ifndef FEATXBINDER__FEATURE_BASE_HPP_
#define FEATXBINDER__FEATURE_BASE_HPP_

#include <string>

#include "rclcpp/rclcpp.hpp"

namespace featx
{

/// The base class every feature implements.
///
/// A feature is a class, not a node. It is bound dynamically by being loaded
/// as a pluginlib plugin into the binder's process and brought up on the
/// binder's node, which is why `initialize` is handed that node and the
/// feature's own name: everything the feature publishes, subscribes to or
/// declares belongs to that node, and its parameters sit beneath its name.
///
/// `py_pluginlib` carries the same two methods for a feature written in
/// Python, so a feature reads the same in either language and `featx load`
/// binds it by the same steps.
class FeatureBase
{
public:
  virtual ~FeatureBase() = default;

  /// Bring the feature up.
  ///
  /// \param node The binder's node, which hosts whatever the feature creates.
  /// \param name The feature's name in the model, which is also the prefix its
  ///   parameters are declared under and what a generated ParamListener takes.
  virtual void initialize(
    const rclcpp::Node::SharedPtr & node,
    const std::string & name) = 0;

  /// Release whatever initialize() created.
  ///
  /// Called when the feature is unbound, before the instance is destroyed. A
  /// feature that holds nothing beyond its own members needs nothing here,
  /// which is why this is not pure: subscriptions and timers go away with the
  /// instance, so only what outlives it has to be undone.
  virtual void shutdown() {}
};

}  // namespace featx

#endif  // FEATXBINDER__FEATURE_BASE_HPP_
