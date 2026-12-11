cmake_minimum_required(VERSION 3.8)
project(featxbinder)

if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# find dependencies
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(pluginlib REQUIRED)

find_package(rcl_interfaces REQUIRED)

# The host any node owns to bring features up on itself. It is a library
# rather than part of the executable below, because every node that hosts
# features links it — that is what lets a feature belong to its own package's
# node instead of to a central binder.
add_library(feature_host SHARED src/feature_host.cpp)
target_include_directories(feature_host PUBLIC
  "$<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>"
  "$<INSTALL_INTERFACE:include>")
ament_target_dependencies(feature_host rclcpp pluginlib rcl_interfaces)

install(TARGETS feature_host
  EXPORT export_${PROJECT_NAME}
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
  RUNTIME DESTINATION bin
)

# featx::FeatureBase is the base class every feature plugin derives from, and
# featx::FeatureHost is what runs them; this package owns both, so a feature's
# package finds the headers, the library and the pluginlib base through these
# exports.
ament_export_include_directories(include)
ament_export_targets(export_${PROJECT_NAME} HAS_LIBRARY_TARGET)
ament_export_dependencies(rclcpp pluginlib rcl_interfaces)

# if(BUILD_TESTING)
#   find_package(ament_lint_auto REQUIRED)
#   # the following line skips the linter which checks for copyrights
#   # comment the line when a copyright and license is added to all source files
#   set(ament_cmake_copyright_FOUND TRUE)
#   # the following line skips cpplint (only works in a git repo)
#   # comment the line when this package is in a git repo and when
#   # a copyright and license is added to all source files
#   set(ament_cmake_cpplint_FOUND TRUE)
#   ament_lint_auto_find_test_dependencies()
# endif()

# A node that is only a host, for features with no node of their own.
add_executable(featx_binder src/featx_binder.cpp)
target_link_libraries(featx_binder feature_host)
ament_target_dependencies(featx_binder rclcpp)

install(TARGETS
  featx_binder
  RUNTIME DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY
  launch
  DESTINATION share/${PROJECT_NAME}
)

install(
  DIRECTORY include/
  DESTINATION include
)

ament_package()
