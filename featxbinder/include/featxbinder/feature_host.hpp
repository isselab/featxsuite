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

#ifndef FEATXBINDER__FEATURE_HOST_HPP_
#define FEATXBINDER__FEATURE_HOST_HPP_

#include <cstddef>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include "featxbinder/feature_base.hpp"
#include "pluginlib/class_loader.hpp"
#include "rcl_interfaces/msg/set_parameters_result.hpp"
#include "rclcpp/rclcpp.hpp"

namespace featx
{

/// The class a feature's plugin must be named, derived from the feature's own
/// name: `to_loading` is implemented by `ToLoading`.
///
/// featxcli and featx-lsp derive it the same way, lowercasing the rest of each
/// word included, so the three cannot disagree about which class to look for.
std::string class_name(const std::string & feature);

/// Hosts on one node the features that are bound dynamically.
///
/// A feature is a class, so it runs on a node rather than being one. A node
/// that gives features a home owns a FeatureHost, and that is the whole of
/// what it takes: the host declares the parameters, loads the plugins and
/// brings each one up on the node it was given.
///
/// Which features are bound is said by one parameter, `features`:
///
///     ros2 param set /elevator features "['lift', 'drop']"
///
/// Everything else follows from it. A name that appears is bound, a name that
/// disappears is unbound, and the list is therefore the whole protocol —
/// `featx load` and `featx unload` read it, change one entry and set it back.
/// Which plugin implements a name is not stated either: the class is found by
/// the name, in `PascalCase`, among the registered plugins, so the model's
/// name is the contract here as it is everywhere else in featx.
///
/// A second parameter, `bound`, is the host's own answer: the features that
/// are actually up. The two are kept apart because asking for a feature and
/// having it is not the same thing — a plugin whose constructor throws is
/// asked for and not bound — and `featx load` reports what happened by
/// waiting for the name to appear there.
///
/// Which node a feature belongs to is not this class's business. It binds
/// whatever it is named, and `featxcli`'s feature-node mapping decides which
/// host gets asked.
class FeatureHost
{
public:
  /// Declare the parameters on a node and start reconciling.
  ///
  /// The node is held for as long as the host lives, and every feature is
  /// given it: publishers, subscriptions and parameters a feature creates all
  /// belong to this node.
  explicit FeatureHost(rclcpp::Node::SharedPtr node);

  /// Shut down everything still bound, in the order it is held.
  ~FeatureHost();

  FeatureHost(const FeatureHost &) = delete;
  FeatureHost & operator=(const FeatureHost &) = delete;

  /// How many feature plugins this host can load, for a line in a log.
  ///
  /// Not const: pluginlib's loader builds the list on demand.
  std::size_t registered();

private:
  /// Check a `features` list before it is accepted.
  ///
  /// Refusing an unknown name here is what lets `featx load` report the
  /// mistake: the parameter set fails with the reason, instead of succeeding
  /// and leaving the failure in this process's log.
  rcl_interfaces::msg::SetParametersResult validate(
    const std::vector<rclcpp::Parameter> & params);

  /// Bring what is bound into line with what is wanted.
  void reconcile();

  /// Say which features are up, for whoever asked for them.
  void publish_bound();

  void bind(const std::string & name);

  /// Take a feature that could not be bound back out of the list.
  ///
  /// The parameter is the record of what is bound, so leaving a name in it
  /// that nothing is running for would make it a record of what was asked
  /// for. `featx load` reads the list back and so reports the failure.
  void drop(const std::string & name, const std::string & why);

  /// The registered plugin implementing a feature, or "" if none does.
  std::string lookup_for(const std::string & feature);

  rclcpp::Node::SharedPtr node_;

  // The loader is declared before the instances it created, so that they are
  // destroyed first: closing a library while a class from it is still alive
  // is what class_loader warns about.
  pluginlib::ClassLoader<FeatureBase> loader_;
  std::map<std::string, std::shared_ptr<FeatureBase>> bound_;

  // Guards the wanted list alone, which the parameter callback writes and the
  // timer reads. What is bound is touched only from the timer.
  std::mutex mutex_;
  std::vector<std::string> desired_;

  // What `bound` was last set to, so the parameter is written only when it
  // changes rather than at every tick of the timer.
  std::vector<std::string> published_;

  rclcpp::TimerBase::SharedPtr timer_;
  rclcpp::node_interfaces::OnSetParametersCallbackHandle::SharedPtr on_set_;
};

}  // namespace featx

#endif  // FEATXBINDER__FEATURE_HOST_HPP_
