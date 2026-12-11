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

#include "featxbinder/feature_host.hpp"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <utility>
#include <vector>

namespace featx
{

std::string class_name(const std::string & feature)
{
  std::string out;
  bool starting = true;

  for (const char c : feature) {
    const auto u = static_cast<unsigned char>(c);

    if (c == '_' || c == '-' || std::isspace(u)) {
      starting = true;
      continue;
    }

    out += static_cast<char>(starting ? std::toupper(u) : std::tolower(u));
    starting = false;
  }

  return out;
}

FeatureHost::FeatureHost(rclcpp::Node::SharedPtr node)
: node_(std::move(node)),
  loader_("featxbinder", "featx::FeatureBase")
{
  node_->declare_parameter<std::string>("bindingTime", "Early");
  node_->declare_parameter<std::vector<std::string>>("features", std::vector<std::string>{});
  node_->declare_parameter<std::vector<std::string>>("bound", std::vector<std::string>{});

  on_set_ = node_->add_on_set_parameters_callback(
    [this](const std::vector<rclcpp::Parameter> & params) {return validate(params);});

  // A feature declared on the command line is honoured, and was set before
  // the callback above existed, so the wanted list starts from whatever the
  // parameter already holds rather than from empty.
  desired_ = node_->get_parameter("features").as_string_array();

  // The configuration is up, which is what makes a late binding legal;
  // `featx load` and `featx unload` read this before doing anything.
  node_->set_parameter(rclcpp::Parameter("bindingTime", "Late"));

  // Binding happens here rather than in the parameter callback, which only
  // validates: one code path then brings up a feature named on the command
  // line and one named later over ROS.
  timer_ = node_->create_wall_timer(std::chrono::milliseconds(100), [this] {reconcile();});
}

FeatureHost::~FeatureHost()
{
  // Nothing may reconcile while the instances are going away.
  if (timer_) {
    timer_->cancel();
  }

  for (auto & bound : bound_) {
    bound.second->shutdown();
  }
}

std::size_t FeatureHost::registered()
{
  return loader_.getDeclaredClasses().size();
}

rcl_interfaces::msg::SetParametersResult FeatureHost::validate(
  const std::vector<rclcpp::Parameter> & params)
{
  rcl_interfaces::msg::SetParametersResult result;
  result.successful = true;

  for (const auto & param : params) {
    if (param.get_name() != "features") {
      continue;
    }

    const std::vector<std::string> wanted = param.as_string_array();

    for (const auto & name : wanted) {
      if (lookup_for(name).empty()) {
        result.successful = false;
        result.reason =
          "no feature plugin is registered as '" + class_name(name) +
          "' for feature '" + name + "'";
        return result;
      }
    }

    const std::lock_guard<std::mutex> lock(mutex_);
    desired_ = wanted;
  }

  return result;
}

void FeatureHost::reconcile()
{
  std::vector<std::string> wanted;
  {
    const std::lock_guard<std::mutex> lock(mutex_);
    wanted = desired_;
  }

  // Unbind first, so replacing a feature within one set never has the old
  // and the new instance up at the same time.
  for (auto it = bound_.begin(); it != bound_.end(); ) {
    if (std::find(wanted.begin(), wanted.end(), it->first) == wanted.end()) {
      RCLCPP_INFO(node_->get_logger(), "Unbinding feature %s", it->first.c_str());
      it->second->shutdown();
      it = bound_.erase(it);
    } else {
      ++it;
    }
  }

  for (const auto & name : wanted) {
    if (bound_.find(name) == bound_.end()) {
      bind(name);
    }
  }

  publish_bound();
}

void FeatureHost::publish_bound()
{
  std::vector<std::string> names;
  names.reserve(bound_.size());

  for (const auto & bound : bound_) {
    names.push_back(bound.first);
  }

  if (names != published_) {
    published_ = names;
    node_->set_parameter(rclcpp::Parameter("bound", names));
  }
}

void FeatureHost::bind(const std::string & name)
{
  const std::string lookup = lookup_for(name);

  if (lookup.empty()) {
    drop(name, "no plugin is registered as '" + class_name(name) + "'");
    return;
  }

  try {
    auto feature = loader_.createSharedInstance(lookup);
    feature->initialize(node_, name);
    bound_[name] = feature;

    RCLCPP_INFO(
      node_->get_logger(), "Bound feature %s from plugin %s", name.c_str(), lookup.c_str());
  } catch (const std::exception & e) {
    drop(name, e.what());
  }
}

void FeatureHost::drop(const std::string & name, const std::string & why)
{
  RCLCPP_ERROR(
    node_->get_logger(), "Could not bind feature %s: %s", name.c_str(), why.c_str());

  std::vector<std::string> left;
  {
    const std::lock_guard<std::mutex> lock(mutex_);

    for (const auto & wanted : desired_) {
      if (wanted != name) {
        left.push_back(wanted);
      }
    }

    desired_ = left;
  }

  node_->set_parameter(rclcpp::Parameter("features", left));
}

std::string FeatureHost::lookup_for(const std::string & feature)
{
  const std::string wanted = class_name(feature);

  for (const auto & declared : loader_.getDeclaredClasses()) {
    std::string tail = declared;

    // pluginlib looks a class up as `package/Class`. What identifies a
    // feature is the class alone: the package providing it is discovered
    // rather than declared, and the namespace it was registered under is
    // a convention.
    const auto slash = tail.rfind('/');
    if (slash != std::string::npos) {
      tail = tail.substr(slash + 1);
    }

    const auto colons = tail.rfind("::");
    if (colons != std::string::npos) {
      tail = tail.substr(colons + 2);
    }

    if (tail == wanted) {
      return declared;
    }
  }

  return "";
}

}  // namespace featx
