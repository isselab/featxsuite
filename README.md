# FeatX
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)

This work presents a novel technique to load and unload robot features to and from a configuration. It extends the concept of feature models to support flexible feature binding. This is achieved by combining time and mode bindings to deliver a robust mechanism for managing variability in such systems. This technique is delivered via a domain-specific language that can be used to define features and bind them according to the user's prefereed time and mode bindings. The configuration and reconfiguration process is managed by a configurator tool, with the entire implementation integrated via the ros2cli. We evaluated our tool with case studies drawn from a simulated warehouse scenario.

## Overview
`featxcli`: provides infrastructure for the featx command and its verbs integrated into ros2cli

`featxbinder`: owns `featx::FeatureBase`, the class a feature written in C++ implements, and `featx::FeatureHost`, which any node links to host features as `pluginlib` plugins; home too of the generated `static_features.h` that decides which features are compiled in

`featxbinder_py`: the same for rclpy — the `FeatureBase` a feature written in Python implements, and the `FeatureHost` a node owns to load those features with `py_pluginlib`

`py_pluginlib`: supplies for Python what `pluginlib` supplies for C++ — finding a plugin class through the ament resource index and loading it at runtime

`featx-lsp`: a language server for the `.ftx` feature-modelling DSL, which also generates the JSON the toolchain reads and `generate_parameter_library` schemas

To **bind** a feature is to commit its selection into the running system:
resolve which package implements it, make it present and running, and record
that it is now bound. When and how irrevocably that happens is what a feature's
binding clause decides. [How binding works](#how-binding-works) covers this in
full; the guide below gets you to the point of doing it.

## Prerequisites

| | |
|---|---|
| Ubuntu | 22.04 |
| ROS 2 | Iron Irwini |
| Python | 3.10 |
| Go | 1.23 or newer, and only for `featx-lsp` |

Everything else is a ROS package, listed under Dependencies below.

ROS 2 has to be on the shell before anything here will work, and it has to be
on *every* shell you use:

```bash
source /opt/ros/iron/setup.bash
```

Add that line to your `~/.bashrc` if you would rather not repeat it.

## Dependencies

`colcon` needs two extensions to see ROS packages at all. Without them a build
appears to succeed while quietly skipping most of the workspace:

```bash
sudo apt install python3-colcon-ros python3-colcon-cmake
```

The ROS packages the suite depends on:

```bash
sudo apt install \
  ros-iron-ros2cli \
  ros-iron-ros2param \
  ros-iron-ros2node \
  ros-iron-pluginlib \
  ros-iron-generate-parameter-library
```

- **ros2cli** — the `ros2` command, which `ros2 featx` is a verb of. The
  verbs themselves talk to a host through rclpy rather than through
  `ros2 param`, since a parameter value has to carry its type, but they do
  shell back out to `ros2 featx load` to bring a feature's parents and
  requirements up with it.
- **pluginlib** — loads a C++ feature's class at runtime, and is what
  `featxbinder` exports its base class through. `py_pluginlib` does the same
  for Python and is cloned by `featx.repos`.
- **generate_parameter_library** — turns a feature's typed parameters into C++
  that enforces the model's defaults and bounds.

`rclcpp`, `rclpy` and `ament_*` come with a desktop ROS 2 install. If you
installed `ros-iron-ros-base` instead, add them.

Or let rosdep read the `package.xml` files and work it out:

```bash
cd ~/ros2_ws
rosdep install --from-paths src --ignore-src -y
```

## Workspace layout

Three repositories, side by side under `src/`:

```
~/ros2_ws/
└── src/
    ├── featx_suite/        this repository: the tool
    ├── py_pluginlib/       the loader the Python features are bound with
    └── packages/           the feature implementations
```

`featx_suite` is the tool. `packages` holds the features themselves, in as
many ROS packages as suits them — one per feature, or one for a group of them
(**Where implementations live** goes into the choice). The two are separate
because the tool is not tied to any particular robot: point it at a different
`packages` and it configures that instead.

`py_pluginlib` is separate for a different reason: nothing in it depends on
FeatX. It supplies for Python what `pluginlib` supplies for C++ — a class
loader reading the ament resource index — so it is kept where it can be used
without this project.

The commands below assume `~/ros2_ws`. Any path works, as long as the
repositories sit under the same `src/`.

## Getting the sources

```bash
sudo apt install python3-vcstool
mkdir -p ~/ros2_ws/src && cd ~/ros2_ws
git clone git@github.com:isselab/featxsuite.git src/featx_suite
vcs import src < src/featx_suite/featx.repos
```

That last command reads `featx.repos` and clones `py_pluginlib` beside this
repository. Do not skip it, and note that nothing will tell you if you do:
colcon only uses a declared dependency to order the build, so the workspace
compiles perfectly well without that package and says nothing. What fails is
later and further away — `ros2 featx start_config` cannot start the Python
host, with

```
ModuleNotFoundError: No module named 'py_pluginlib'
```

and no feature implemented in Python can be bound at all.

`featx.repos` deliberately does not list `featx_suite` itself. Importing the
repository the file lives in would check out whatever branch is named there over
whatever you are working on, and discard anything staged.

It does not list `packages` either, since the tool is not tied to any
particular set of features. Clone whichever one you are configuring into
`src/` — the examples throughout this guide use the warehouse features.

## Build

```bash
cd ~/ros2_ws
colcon build
source install/setup.bash
```

That last line is not optional, and it is the single most common thing to
forget. Features are discovered through the ament index, which lives in
`install/`, so an unsourced shell finds no features at all and `featx load`
reports every one of them as unregistered. Source it again in every new
terminal.

Check that the command registered:

```bash
ros2 featx --help
```

## A first run

### 1. Start the configuration

```bash
cd ~/ros2_ws
ros2 featx start_config
```

This does four things, in order:

1. Checks the configuration for contradictions, and stops if it finds any.
2. Writes `featxbinder`'s `static_features.h` with one macro per selected
   **static early** feature.
3. Builds those features, so the binary contains what the configuration asked
   for and nothing else.
4. Launches them, along with the nodes that everything bound later is loaded
   into — the nodes `featxcli/config/feature_node_mapping.yaml` names.

It stays in the foreground. Leave it running and open a second terminal for
what follows — remembering to `source install/setup.bash` there too.

### 2. See what is running

```bash
ros2 node list
ros2 param get /navigation bound
```

`node list` shows the nodes the features belong to — `/navigation`,
`/elevator`, `/startup` and the rest of what the mapping names.
Each node's `bound` parameter is the list of features its host has loaded,
so it starts out empty. A `static early` feature is up without appearing
there: it was compiled in and brought up by the executable rather than bound
through the host, which is also why it cannot be unbound.

### 3. Bind a feature

```bash
ros2 featx load -f boot
ros2 featx load -f lift
```

Each call validates the model, finds which package implements the feature,
looks up the node the feature belongs to, names it to that node, and records
the selection. Both commands look the same to you; `boot` is Python and
`lift` is C++.

`ros2 param get /startup bound` will now show `startup` and `boot`, and
`ros2 param get /elevator bound` will show `lift` — each feature on the node
the mapping gives it.

`startup` is there because **a feature comes up inside the feature it is
declared beneath**: `boot` sits under `startup`, so loading `boot` brings
`startup` up first and says so as it goes. The model forbids a selected
feature beneath a deselected one, so there is only one order that leaves the
configuration valid, and the command takes it for you. A parent that cannot
be brought up at runtime — one bound `static early`, which is compiled in
rather than loaded — stops the load instead, and nothing is bound.

### 4. Unbind one

```bash
ros2 featx unload -f lift
```

`lift` is bound **dynamically**, so this works. Try a static feature and it
will refuse:

```bash
ros2 featx unload -f boot
# Warning: Cannot unload a static feature at runtime!
```

That is the point of declaring it static: it is a promise that the feature will
not be rebound once it is up. See the binding table below for which features
can be unbound.

## Changing the configuration

Selection lives in `featxcli/featxcli/model/configs.ftx`, where every entry
says whether its feature is `true` or `false`:

```
navigation true {static early}
vel_max true
to_loading true {dynamic late}
to_delivery false {dynamic late}
```

That is the whole of it: a feature is switched on or off, and the binding
clause beside it says when and how irrevocably being on commits it. An entry
that says neither word is incomplete — the linter reports it and reads it as
`false`.

The toolchain reads JSON, which is generated from the DSL. After editing, emit
it, from the root of this repository:

```bash
featx-lsp -lint featxcli/featxcli/model
featx-lsp -emit -w featxcli/featxcli/model/configs.ftx
```

Lint first: `-emit` refuses a model it would reject anyway, and the error
messages say what is wrong and where. If the shell has never heard of
`featx-lsp`, **Editing the model** below installs it — it is a Go program and
`colcon build` does not touch it.

Whether you then need to rebuild depends on what you changed:

- **A static early feature** — rebuild. It is compiled in, so the selection
  only takes effect through `ros2 featx start_config`, which rebuilds for you.
- **Anything else** — no rebuild. Use `featx load` and `featx unload` on the
  running system.

Selection is one of the two things written down about a feature. The other is
which node it runs on, in `featxcli/featxcli/config/feature_node_mapping.yaml`
— a file that changes only when a feature is added or moves, and that
**Which node a feature belongs to** below covers.

## Editing the model

`features.ftx` and `configs.ftx` are the source of truth, and `featx-lsp`
understands them. It is a Go program, built outside colcon — `colcon build`
knows nothing about it — so install it once:

```bash
go install github.com/isselab/featxsuite/featx-lsp/cmd/featx-lsp@latest
```

That puts `featx-lsp` in `$(go env GOPATH)/bin`, which has to be on your
`PATH` for the rest of this file to work: every `featx-lsp` command here is
written as though it is, and run from the root of this repository
(`~/ros2_ws/src/featx_suite`). Add it in the same place you source the
workspace:

```bash
export PATH="$PATH:$(go env GOPATH)/bin"
```

To build from the checkout instead — which is what you want if you are
changing the tool — run it from `featx-lsp/`:

```bash
cd ~/ros2_ws/src/featx_suite/featx-lsp
go build -o featx-lsp ./cmd/featx-lsp
```

and read `./featx-lsp` for `featx-lsp` in what follows. Either way, check your
edits from the terminal:

```bash
featx-lsp -lint featxcli/featxcli/model
```

For live diagnostics, hover and completion while you type, install the VS Code
extension: `npm install` in `featx-lsp/editors/vscode`, then `npx @vscode/vsce
package` and `code --install-extension featx-<version>.vsix`.
[featx-lsp/editors/vscode/README.md](featx-lsp/editors/vscode/README.md) has
the steps in full, including how to point the extension at a server that is
not on your `PATH`. The same checks run either way, so a model that lints
clean in the terminal is one the editor accepts.

If you add a typed parameter, deliver its schema to the package that uses it:

```bash
featx-lsp -sync -w -into ../packages featxcli/featxcli/model/features.ftx
```

Run it without `-w` first to see what it would do.

## Implementing a feature

Declaring a feature in the model says it exists. Implementing it is a separate
step, and **how** you implement it is decided by the bindings you gave it: the
binding clause chooses the mechanism, and the wrong mechanism means the feature
cannot be bound at all.

### A feature is a class, and only a `flag` has one

A feature's type says what kind of thing it is, and only one kind has an
implementation:

```
xor navigation : flag {static early} ?       a flag: you write a class for this
    vel_max : double (1.6) bounds<0.0, 3.0>  a parameter: you do not
    to_loading : flag {dynamic late}         a flag: you write a class for this
```

A feature typed `flag` is `true` or `false` in a configuration, and what runs
when it is true is the class you wrote. It has bindings, and it is what `featx load`
binds. It carries no validator: a validator constrains a value, and a flag is
bound rather than valued.

The class is not a node — it does not derive from `rclcpp::Node` or `rclpy`'s
`Node`, and it is given one. It derives from `featx::FeatureBase` in C++ or
`FeatureBase` in Python, and both ask for the same two methods:

| | |
|---|---|
| `initialize(node, name)` | bring the feature up on the host's node, under its own name |
| `shutdown()` | release whatever `initialize` created |

A feature therefore reads the same in either language, and the mechanism that
binds it is chosen by its binding clause rather than by how you wrote it.

Every other type — `bool`, `int`, `double`, `string` and the four array types —
declares a **ROS parameter** beneath the flag that encloses it. There is no
class to write and nothing to register. A parameter has no bindings of its own
either, because it is bound with its flag: it comes up when the feature comes
up, and the flag's binding mode decides whether it can be changed afterwards.
What you do with a parameter is read it, which **Giving a feature parameters**
below covers.

So when reading the rest of this section, "feature" means a feature typed
`flag`. Nothing here applies to a parameter.

### Where implementations live

Under `src/packages/`. How they are grouped is yours: a feature may have a
package of its own, or one package may implement several features. Nothing in
the model records the arrangement and nothing in the tooling depends on it.

One package holding a group of related features, which is how the warehouse is
arranged:

```
src/packages/
└── elevator/                       the static early feature `elevator`
    ├── include/elevator/
    │   └── elevator.hpp            the Elevator class
    ├── src/
    │   ├── elevator.cpp            the executable it is compiled into
    │   ├── lift.cpp                the `lift` feature (a plugin)
    │   └── drop.cpp                the `drop` feature (a plugin)
    ├── plugins.xml                 what `lift` and `drop` register as
    ├── CMakeLists.txt
    └── package.xml
```

Or the same three features in a package each:

```
src/packages/
├── elevator/                       the executable and the Elevator class
├── lift/                           `lift` alone: src/lift.cpp, plugins.xml
└── drop/                           `drop` alone: src/drop.cpp, plugins.xml
```

Either way a plugin announces itself to the ament resource index and is found
by its class name, so where it was built makes no difference to binding it.
Two things do follow from the choice:

- **A feature bound `static early` needs a package of its own**, named after
  the feature and installing an executable of that same name, because that is
  what the launch file starts and what the implementation check looks for. So
  the choice is really about everything else: a plugin needs no package of its
  own and can sit in any package, including the one built for the feature
  above it.
- **`featx-lsp -sync` writes a parameter's specification into the package of
  the flag that receives it**, looking first for a package named after that
  flag and then for one named after the features it sits under. A feature with
  its own package is therefore found by its own name, and a plugin built inside
  a parent's package by that parent's.

### The name is the contract

Nothing records which package implements which feature. It is discovered, by
matching the feature's name against the registered plugin classes: a feature's
name in `PascalCase` must be the class name.

| feature in the model | class to write |
|---|---|
| `lift` | `Lift` |
| `to_loading` | `ToLoading` |
| `init_checks` | `InitChecks` |

Underscores and hyphens become word breaks. Neither the namespace nor the
package a plugin was registered under is looked at, so `featx_plugin::` and a
lookup name of `elevator/Lift` are conventions rather than requirements: what
is matched is the class the name ends in. Get that wrong and `featx load`
reports the feature as having no implementation, which is the most common
mistake when adding one.

### Which node a feature belongs to

A feature is a class, so it runs on a node. Which node is in
`featxcli/featxcli/config/feature_node_mapping.yaml`:

```yaml
nodes:
  elevator:
    - elevator
    - lift
    - drop

  startup:
    language: rclpy
    features:
      - startup
      - init_checks
      - boot
```

A node lists its features, or — when they are not written in `rclcpp`, the
default — names its `language` and lists them under `features`. Only `rclcpp`
and `rclpy` are accepted.

Where a feature's class comes from is discovered — it is in the resource
index, as **The name is the contract** above describes. Which node it runs on
is not discoverable, because it is a decision rather than a fact: two features
from one package may belong on different nodes, and one node may host features
from several packages. So it is written down.

`featx load` reads the file to know which node to ask. **Every flag needs an
entry**, since a class with no node has nowhere to run, and a feature missing
from the file is refused rather than guessed at — by the verbs, and by

```bash
featx-lsp -lint -mapping featxcli/featxcli/config/feature_node_mapping.yaml \
    featxcli/featxcli/model
```

which also reports the other direction: a mapped name the model does not
declare, a parameter listed as though it were a flag, a feature given two
nodes, a `static early` feature put on a node other than its own, and one put
on an `rclpy` node, where there is nothing to compile it into.

Parameters are not listed. A parameter is declared beneath its flag, so it
belongs to whatever node that flag does.

Two things follow from features belonging to a node:

- **A node hosts features by owning a host object** — `featx::FeatureHost` in
  C++, `featxbinder_py.host.FeatureHost` in Python. That is all it takes: the
  host declares the parameters, loads the plugins and brings each one up on
  the node. The next section shows both sides of it.
- **A node hosts one language.** A C++ host loads C++ plugins and a Python
  host Python ones, so a feature must be mapped to a node written in the same
  language. Map it to the other and the node refuses it, saying no plugin is
  registered for the feature. The `language` key is what says which, and it is
  written down for the same reason the node is: before a feature is
  implemented there is nothing to discover it from, and `ros2 featx scaffold`
  has to know which kind of package to write.

The feature a node is named after is the first one it brings up: compiled into
it behind its `#ifdef` when it is bound `static early`, loaded like any other
plugin otherwise.

For features given no node of their own there are `featx_binder` and
`featx_py_binder`, two nodes that are nothing but a host; map features to them
by name as to any other node. Being ordinary nodes, either will also stand in
for a node that has not been written yet:

```bash
ros2 run featxbinder featx_binder --ros-args -r __node:=elevator
```

### A feature bound `static early` — compiled in

This feature is compiled into an executable that the system launches, so that
executable instantiates the class itself instead of looking it up. It is the
same kind of class as any other feature — `featx::FeatureBase`, `initialize`
and `shutdown` — and the only difference is that nothing can bind or unbind it
while the robot runs.

The class, in `include/elevator/elevator.hpp`:

```cpp
#include <string>

#include "featxbinder/feature_base.hpp"
#include "rclcpp/rclcpp.hpp"

class Elevator: public featx::FeatureBase{
    public:
        void initialize(const rclcpp::Node::SharedPtr & node,
                        const std::string & name) override{
            RCLCPP_INFO(node->get_logger(), "Hello from the %s feature",
                        name.c_str());
        }
};
```

The executable, in `src/elevator.cpp`. The `#ifdef` is the mechanism that keeps
a deselected feature out of the binary, and the macro is the feature's name
upper-cased:

```cpp
#include "featxbinder/feature_host.hpp"
#include "featxbinder/static_features.h"
#include "rclcpp/rclcpp.hpp"

#ifdef ELEVATOR
    #include "elevator/elevator.hpp"
#else
    #pragma message("Static feature Elevator not selected")
#endif

int main(int argc, char **argv){
    rclcpp::init(argc, argv);
    auto node = rclcpp::Node::make_shared("elevator");

    #ifdef ELEVATOR
        Elevator elevator;
        elevator.initialize(node, "elevator");
    #endif

    featx::FeatureHost host(node);   // lift and drop, when they are asked for

    rclcpp::executors::MultiThreadedExecutor executor;
    executor.add_node(node);
    executor.spin();

    #ifdef ELEVATOR
        elevator.shutdown();
    #endif

    rclcpp::shutdown();
    return 0;
}
```

`static_features.h` is generated by `ros2 featx start_config` from the
configuration — never edit it. If the feature is selected its macro is defined
and the class is compiled in; if not, the executable still builds and runs but
brings nothing up, and the compiler says so. Either way the feature cannot be
switched on without a rebuild, which is what `static early` means.

The node is this executable's own, named after the feature, and the compiled-in
feature is handed it directly rather than through a loader. The same node then
hosts the rest of the features the mapping gives it — hence the
`featx::FeatureHost` above, which is what makes `lift` and `drop` bindable —
so an early feature is not a thing apart: it shares its node with the features
bound later, and `initialize` takes that node the same way for all of them.
**The node that hosts them** below says what the host does.

In `CMakeLists.txt`, the executable is named after the feature:

```cmake
find_package(featxbinder REQUIRED)       # static_features.h, and the host

add_executable(elevator src/elevator.cpp)
ament_target_dependencies(elevator rclcpp featxbinder)

install(TARGETS elevator RUNTIME DESTINATION lib/${PROJECT_NAME})
```

and in `package.xml`, `<depend>featxbinder</depend>`.

### Every other binding — a plugin

`static late`, `dynamic early` and `dynamic late` features are all bound at
runtime by `featx load`. They are **plugins**, in either language, loaded into
the node they belong to, and they register themselves so that no list has to
be maintained.

**In C++**, a class deriving from `featx::FeatureBase`, in `src/lift.cpp`:

```cpp
#include "featxbinder/feature_base.hpp"
#include "rclcpp/rclcpp.hpp"

namespace featx_plugin{
    class Lift: public featx::FeatureBase{
        public:
            void initialize(const rclcpp::Node::SharedPtr &node,
                            const std::string &name) override{
                node_ = node;
                RCLCPP_INFO(node->get_logger(), "Hello from the %s feature",
                            name.c_str());
            }

            void shutdown() override{
                node_.reset();
            }

        private:
            rclcpp::Node::SharedPtr node_;
    };
}

#include "pluginlib/class_list_macros.hpp"
PLUGINLIB_EXPORT_CLASS(featx_plugin::Lift, featx::FeatureBase)
```

There is no node of its own here, and no `NodeOptions`: the host's node is
handed to `initialize`, and whatever the feature publishes, subscribes to or
declares belongs to that node. `PLUGINLIB_EXPORT_CLASS` is what makes the class
loadable.

The registration goes in `plugins.xml`, one `<class>` per feature the package
provides:

```xml
<library path="lift">
  <class name="elevator/Lift" type="featx_plugin::Lift"
         base_class_type="featx::FeatureBase">
    <description>Raises the shelf.</description>
  </class>
</library>
```

and in `CMakeLists.txt`:

```cmake
find_package(featxbinder REQUIRED)       # for featx::FeatureBase
find_package(pluginlib REQUIRED)

add_library(lift SHARED src/lift.cpp)
ament_target_dependencies(lift rclcpp pluginlib featxbinder)
pluginlib_export_plugin_description_file(featxbinder plugins.xml)

install(TARGETS lift LIBRARY DESTINATION lib)
```

`pluginlib_export_plugin_description_file` is the line that matters. Its first
argument is the package that owns the base class, which is what names the ament
index entry `featx load` reads, and it installs `plugins.xml` for you. Without
it the library is built and installed and the feature is still undiscoverable.

**In Python**, the same class, in `startup/boot.py`:

```python
from featxbinder_py import FeatureBase


class Boot(FeatureBase):
    def initialize(self, node, name):
        self.node = node
        node.get_logger().info(f"{name} feature activated")

    def shutdown(self):
        self.node = None
```

`py_pluginlib` reads either of two registrations. The pluginlib-style one is a
`plugins.xml` of the same shape, with dotted names:

```xml
<library path="startup.boot">
  <class name="startup/Boot" type="startup.boot.Boot"
         base_class_type="featxbinder_py.feature_base.FeatureBase"/>
</library>
```

installed from `setup.py`, where the helper also keeps the index marker in step:

```python
from py_pluginlib.export import plugin_description_data_files

data_files=[
    # ... the package's own entries
] + plugin_description_data_files(package_name, 'featxbinder_py', 'plugins.xml'),
```

The other needs no extra file at all — an entry point in the group named after
the base class:

```python
entry_points={
    'featxbinder_py.feature_base.FeatureBase': [
        'startup/Boot = startup.boot:Boot',
    ],
},
```

Either way it is the base class that says where the registration is found:
`featxbinder__pluginlib__plugin` for a C++ feature and
`featxbinder_py__py_pluginlib__plugin` for a Python one. `featx load` reads
both, which is how one command binds a feature in either language.

**Any package may provide Python features.** `startup` is not special to the
tooling — nothing in it names that package, and the registrations are read
across every package that makes one, so a feature belongs in the package that
suits the model rather than being collected in one place. It is the package of
the node the mapping gives the warehouse's Python features to, named after the
`startup` feature as every other node is named after its own.

Note that a Python feature cannot be bound `static early`. That binding is
compiled in, and there is nothing to compile; see **Feature binding in both
languages** below. Any other combination is open to either language, and
`featx-lsp -lint -implementations` reports the model if a `static early`
feature turns out to be implemented in rclpy.

#### The node that hosts them

A plugin needs a node to be loaded into, and a node hosts features by owning a
host. In C++ that is `featx::FeatureHost`, and the node is otherwise ordinary:

```cpp
#include <memory>

#include "featxbinder/feature_host.hpp"
#include "rclcpp/rclcpp.hpp"

int main(int argc, char ** argv)
{
    rclcpp::init(argc, argv);

    auto node = rclcpp::Node::make_shared("elevator");
    featx::FeatureHost host(node);   // whatever the mapping gives /elevator

    rclcpp::executors::MultiThreadedExecutor executor;
    executor.add_node(node);
    executor.spin();

    rclcpp::shutdown();
    return 0;
}
```

`ament_target_dependencies(elevator rclcpp featxbinder)` links it: the host is
a library `featxbinder` exports, so depending on the package is enough.

In Python it is `featxbinder_py`'s `FeatureHost`, built the same way:

```python
import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node

from featxbinder_py import FeatureHost


def main(args=None):
    rclpy.init(args=args)

    node = Node('startup')
    host = FeatureHost(node)

    executor = MultiThreadedExecutor()
    executor.add_node(node)

    try:
        executor.spin()
    finally:
        host.unbind_all()
        node.destroy_node()
```

A node that also has a `static early` feature compiled into it does both, as
**A feature bound `static early`** showed: the `#ifdef` brings that one up by
hand, and the host brings up everything else the mapping gives the node.
Which features those are is not the host's business — it binds whatever it is
named, and the mapping decides who gets asked.

### Giving a feature parameters

A typed feature in the model is a ROS parameter, declared beneath the name of
the flag that receives it. Declare it in `features.ftx` with a default and, if
you want one, a validator:

```
lift : flag {dynamic late}
    max_height : double (2.0) bounds<0.0, 4.0>
```

Deliver the schema to the package, then wire it up:

```bash
featx-lsp -sync -w -into ../packages featxcli/featxcli/model/features.ftx
```

`-sync` prints the two or three lines to add to that package's `CMakeLists.txt`
and `package.xml`, and keeps printing them until they are there. Then read the
parameters in `initialize`, passing the feature's own name as the prefix:

```cpp
#include "lift_parameters.hpp"
// in initialize(node, name):
param_listener_ = std::make_shared<lift::ParamListener>(
    node->get_node_parameters_interface(), name);
params_ = param_listener_->get_params();   // params_.max_height
```

The prefix is what keeps two features apart on one host: `lift`'s parameter is
`lift.max_height` on the host's node, so a second feature declaring
`max_height` does not collide with it. The generated code declares the
parameter, applies the default and enforces the validator, so setting
`lift.max_height` to `9.9` on the running host is rejected because the model
said `bounds<0.0, 4.0>`.

### Writing the packages from the model — `ros2 featx scaffold`

Everything the last few sections describe is derivable. The model says what
features there are and how each may be bound, the mapping says which node
hosts each one and in which language, and the shape of a package of that kind
is fixed. So one command writes them:

```bash
ros2 featx scaffold
```

It writes one package per node in the mapping, named after it, into
`src/packages` beside this repository, and prints what it wrote:

```
[INFO] [scaffold]: Writing feature packages into /home/you/ros2_ws/src/packages
[INFO] [scaffold]: elevator (rclcpp): wrote 7 file(s)
[INFO] [scaffold]:     elevator/CMakeLists.txt
[INFO] [scaffold]:     elevator/include/elevator/elevator.hpp
[INFO] [scaffold]:     elevator/package.xml
[INFO] [scaffold]:     elevator/plugins.xml
[INFO] [scaffold]:     elevator/src/drop.cpp
[INFO] [scaffold]:     elevator/src/elevator.cpp
[INFO] [scaffold]:     elevator/src/lift.cpp
```

What it derives, and from where:

| What | From |
| --- | --- |
| Which packages exist, and their names | the nodes in the mapping |
| C++ or Python | the node's `language` |
| Which feature is compiled in behind an `#ifdef` | a `static early` feature on the node of its own name |
| Whether the node is a composition or a pure host | whether anything is compiled into it |
| Which features are plugins, and their class names | every other mapped feature, in `PascalCase` |
| Which plugins get a `generate_parameter_library` call | the flags the model gives parameters to |

Where a feature declares parameters it also runs `featx-lsp -sync` afterwards,
since the build it just wrote reads `config/<feature>_params.yaml` and would
not compile until those arrive.

**It never overwrites.** A file that is already there is kept and counted as
kept, so running it again after adding a feature to the model writes that
feature's class beside the work already done — which is the normal way to use
it. `--force` rewrites a file that has drifted from the generated shape, and
`--dry-run` reports without writing.

What it does not write is behaviour. Every feature comes out as a class that
takes the node, logs its name and shuts down cleanly; that is the starting
point, and what the feature actually does is the part left to write. Two more
limits worth knowing: a feature the mapping names but the model does not
declare is skipped and reported, and a feature with parameters on an `rclpy`
node comes out without them, since the parameter library is wired up for C++
only.

Options: `--into` for another directory, `--maintainer` and `--email` for what
each `package.xml` says (taken from the destination's git configuration
otherwise), and `--license` for what each declares, Apache-2.0 by default.

### Checklist for a new feature

1. Declare it in `features.ftx` with a type and, for a flag, its bindings. A
   parameter stops here and at step 3: steps 4 to 6 are for flags only.
2. Add an entry to `configs.ftx`, `true` if it should start out selected and
   `false` if not.
3. `featx-lsp -lint`, then `-emit -w` both model files.
4. Write the class: compiled into the executable behind its `#ifdef` for
   `static early`, registered as a plugin otherwise. Either way it derives
   from `FeatureBase`.
5. Name the class after the feature in `PascalCase`.
6. Register it — `pluginlib_export_plugin_description_file` in CMake, or a
   `py_pluginlib` registration for Python.
7. List it in `featxcli/featxcli/config/feature_node_mapping.yaml`, under the
   node it should run on. A flag with no node there is refused.

   Steps 4 to 6 are what `ros2 featx scaffold` does, so the shorter route is
   to do step 7 first and then run it: it writes the class, names it, registers
   it and wires up its parameters, leaving you the behaviour to fill in.
8. `colcon build && source install/setup.bash`.
9. Confirm nothing is missing:

   ```bash
   featx-lsp -lint -implementations \
       -mapping featxcli/featxcli/config/feature_node_mapping.yaml \
       featxcli/featxcli/model
   ```

   The first check names any flag the built workspace has no implementation
   for, and the class name it looked for; the second names any flag with no
   node to run on. Between them they catch a misnamed class and a forgotten
   mapping entry before `featx load` fails on either.
10. `ros2 featx start_config` for a `static early` feature, otherwise
    `ros2 featx load -f <feature>` on the running system.

## When something goes wrong

**`featx load` says no plugin is registered, for every feature.** The shell has
no workspace on it. `source install/setup.bash`.

**`featx load` refuses every command, saying a parent is deselected but a
child is selected.** The configuration says a feature is on while the feature
it is declared beneath is off, which the model forbids. `featx load` brings a
parent up before binding its child, so it does not leave things this way; a
configuration edited by hand can, and the rules are checked before every
command, so everything stops until it is resolved. Select the parent or
deselect the child in `configs.ftx`, re-emit, and run `ros2 featx start_config`
again.

**`bound` is empty after a restart, though the configuration says features
are selected.** `start_config` brings up what the build carries -- the
`static early` features -- and the nodes to host the rest; it does not re-bind
the plugins a previous run had loaded, while the selections they recorded stay
in `configs.json`. Load them again: `featx load` asks the running system
rather than the record, so a feature whose parents or requirements are only
recorded still brings them up.

**`featx load` says a feature belongs to no node.** It is missing from
`featxcli/featxcli/config/feature_node_mapping.yaml`. Add it under the node
that should run it; the message lists the nodes the file knows. If you did add
it, the verbs read the *installed* copy, so build again.

**A node refuses a feature, saying no plugin is registered for it, while the
plugin plainly is.** The feature is mapped to a node of the other language: a
C++ host cannot load a Python class or the other way round. Map it to a node
written in its own language.

**`Configuration is not running. Run ros2 featx start_config`.** Nothing is up
yet. Start it, and keep that terminal open.

**`colcon build` finishes suspiciously fast and builds only a few packages.**
The colcon extensions are missing. Install `python3-colcon-ros` and
`python3-colcon-cmake`, then build again.

**`start_config` cannot find the workspace.** It searches upward from where you
are for a `src/` containing `featxbinder`. Run it from inside the workspace, or
pass `--workspace ~/ros2_ws`.

**A feature you deselected is still there.** `colcon` installs but never
uninstalls, so its old binary survives in `install/`. `start_config` names any
such feature; remove `install/<feature>` and `build/<feature>` to be rid of it.

**`featx load` says one particular feature has no implementation.** Usually
the class is not named after the feature: a feature's name in `PascalCase` is
the class that must exist, so `to_loading` needs `ToLoading`. Run `featx-lsp
-lint -implementations` on the model to be told which features are missing and
what each one was looked up as. The other possibility is that the plugin was
never registered, so the code built and installed but announced nothing.

**`Fix issue(s), build and rerun the command again`.** The configuration
contradicts itself — a selected child under a deselected parent, or a binding
that disagrees with the model. The lines above the message name the features
involved.

## How binding works

### What it means to bind a feature

Binding is the act of **committing a feature's selection into the running
system** — turning "this feature is `true`" into "this feature is present and
doing something". The feature model says what could be; binding is what makes
it so.

Binding one feature does three things:

1. **Resolution** — find the implementation. The feature's name is looked up in
   the ament index, which says which package provides it and in which language.
   Nothing declares that mapping; it is derived from the name.
2. **Activation** — make it present and running. Either compiled into an
   executable that is launched, or loaded as a plugin into a host whose node it
   is brought up on, so its callbacks actually run.
3. **Recording** — update the configuration, so the model stays the truth about
   what is bound.

That third step is why `ros2 featx load` is worth preferring over setting a
host's `features` parameter yourself: the latter activates a feature without
recording anything, leaving the model disagreeing with the system it describes.

It is also what fixes the order. A feature is selected inside its parent, and
its requirements are separate features that may live on other nodes, in the
other language. So before resolving anything `featx load` brings up the
feature a feature is declared beneath, and after recording it it loads what
that feature requires — each by the same command, so a chain of parents comes
up outermost first and a requirement brings up its own parents in turn. What
it cannot bring up it reports: a parent bound `static early` is compiled in or
absent, so the load stops rather than leaving a selected feature beneath a
deselected one.

Whether something is already up is asked of the running system and of the
configuration both, and both have to say yes. The configuration alone would
not do: a restart brings back only what is compiled in, and leaves the record
still selecting the plugins nothing has bound.

The binding clause then answers two questions, and they are independent:

| axis | question | values |
|---|---|---|
| **time** | *when* does the commitment happen? | `early` — at build and launch · `late` — while the system runs |
| **mode** | *can it be revoked* afterwards? | `static` — fixed once bound · `dynamic` — can be rebound |

So `static` does not mean "starts early", and `early` does not mean
"permanent". Keeping them apart is the point: it is what lets one system carry
features committed at four different strengths, from compiled in and
unchangeable to loaded and unloaded at will. The next section says what each
combination does.

Two things follow that are easy to miss.

**The system knows which phase it is in.** Every host carries a `bindingTime`
parameter, which becomes `Late` once the configuration is up, and `load` and
`unload` check it before doing anything. Early and late are
therefore not only labels on a model — there is a runtime notion of which
binding phase the system is in, and a late binding is refused outside it.

**A parameter is never bound on its own.** A typed feature has no binding
clause because it is bound with the flag that encloses it: it appears when that
feature appears, and the flag's *mode* decides whether it can be changed
afterwards. That is why `read_only` in a generated parameter schema is derived
from the binding mode of the flag that receives the parameter, rather than
written by hand.

Put plainly: ROS 2 gives you compile-time composition or runtime loading, and
which one you get is decided by how the code was written. FeatX makes binding
time and mode properties of the *feature model* instead — the preprocessor
binds what is static and early, pluginlib binds the rest — and the toolchain
enforces what each combination admits, including refusing to unload a feature
declared static and refusing to load one that was compiled in.

### What each combination does
A feature's binding clause is not a label; it selects the mechanism that binds
it, and what can be done to it afterwards.

| time | mode | how it is bound | unload |
|---|---|---|---|
| early | static | compiled in behind its `#ifdef` and launched with the system | no — it is not a plugin |
| early | dynamic | loaded into a host as a plugin | yes |
| late | static | loaded into a host as a plugin | no — it is static |
| late | dynamic | loaded into a host as a plugin | yes |

**Static and early is a compile-time decision.** `ros2 featx start_config`
generates `featxbinder`'s `static_features.h` from the configuration, giving a
macro to each selected feature, and then builds those features and launches
them. A feature that is not selected gets no macro, so it is not merely
inactive — it is absent from the binary. Activating it takes a change to the
configuration, a rebuild and a redeploy, which is what keeps a deployment down
to the features it was configured for:

```
ros2 featx start_config                 # generate, build the selected features, launch
ros2 featx start_config --no-build      # launch without rebuilding
```

The header is generated, so editing it by hand has no lasting effect; change
the configuration instead. `start_config` finds the workspace by searching
upward from the current directory, and `--workspace` overrides that.

**Everything else is bound at runtime** with `ros2 featx load`, as a plugin in
whichever language implements it. `ros2 featx unload` reverses that, except for
a static feature: being static is precisely the claim that it will not be
rebound, so unloading one is refused.

```
ros2 featx load -f boot                 # static late, rclpy
ros2 featx load -f to_loading           # dynamic late, rclcpp
ros2 featx unload -f to_loading         # dynamic, so this is allowed
ros2 featx unload -f boot               # refused: boot is static
```

### Parameters come from the model
A typed feature is a ROS parameter, and it is declared once in the model rather
than restated in each package's own schema:

```
xor navigation : flag {static early} ?
    vel_max : double (1.6) bounds<0.0, 3.0>
    to_loading : flag {dynamic late}
```

`featx-lsp -sync` renders that as a
[generate_parameter_library](https://github.com/PickNikRobotics/generate_parameter_library)
specification and delivers it to the package that builds the feature, which
generates C++ enforcing both the default and the bounds. Setting
`to_loading.vel_max` to `9.9` on the running host is then rejected, because the
model said `bounds<0.0, 3.0>`.

The specification is keyed on the feature's name, which is also the prefix its
`ParamListener` is given: a feature is a class on a shared host, so its
parameters sit beneath its own name rather than being the host's.

Each validator is written by the name `generate_parameter_library` gives it, so
the model and the schema use the same word: `bounds<0.0, 3.0>` admits both
ends, `gt<0.0> lt<3.0>` neither, and `gt<0.0> lt_eq<3.0>` only the upper one. A
parameter may carry several, which the library applies in turn, and a `string`
or an array may constrain its length with `fixed_size<8>`, `size_gt<2>`,
`size_lt<20>` or `not_empty<>`. An array's *elements* cannot be constrained
yet — the library's `element_bounds` and `unique` have no spelling here.

`bounds<0.0, 3.0>` and `one_of<...>` each stand alone: the first gives both
ends, the second gives the permitted values and so their lengths, and anything
written beside either would state a limit the parameter already has. Write the
comparison pair when one end is open, or the enumeration you actually mean.

Whether a parameter can be changed once set follows its flag's binding mode,
and the schema says so either way: `read_only: true` under a `static` flag,
which cannot be rebound, and `read_only: false` under a `dynamic` one.

A parameter written at a grouping belongs to each of its alternatives, since
those are the features that run and a parameter is declared beneath one
feature's name.

### Feature binding in both languages

ROS 2 provides no rclpy counterpart to `pluginlib`: loading a class by name at
runtime goes through `class_loader`, which has no Python equivalent. FeatX
closes that gap with `py_pluginlib`, a class loader that reads the same ament
resource index and the same description files, with the same API:

```python
from py_pluginlib import ClassLoader
from featxbinder_py import FeatureBase

loader = ClassLoader('featxbinder_py', FeatureBase)
feature = loader.create_instance('startup/Boot')
feature.initialize(node, 'boot')
```

A plugin advertises itself through the resource index, under the package owning
the base class it derives from — `featxbinder__pluginlib__plugin` for C++,
`featxbinder_py__py_pluginlib__plugin` for Python — so a feature's implementing
package and language are discovered rather than declared. `ros2 featx
load`/`unload` consult both, look the feature's node up in the mapping and
name the feature to that node, which means both languages take one code path.

A host takes that one instruction, and answers with what it has actually
loaded:

```
ros2 param get /navigation bound                        # what is bound
ros2 param set /navigation features "['to_loading']"    # ask for a feature
```

The two lists are kept apart because asking for a feature and having it are not
the same thing: a plugin whose constructor throws is taken back out of both,
with the reason in the host's log, which is how `featx load` reports a failure
rather than claiming success.

Prefer the verbs over setting the parameter yourself: only they validate the
feature model before binding, bring a feature's requirements with it, and
record the resulting selection state. They also set the value over the host's
parameter service rather than through `ros2 param set`, which is what lets the
last feature go: a command line says `[]` without saying what kind of empty
list it is, and a host that holds a list of names refuses anything else.

The two languages are equal for everything bound at runtime: the same base
class, the same two methods, the same verbs. They are not equal everywhere, and
two differences are irreducible rather than unfinished.

**A Python feature cannot be bound `static early`.** That binding is
implemented by the preprocessor: `static_features.h` defines a macro per
selected feature, and the feature's class is compiled behind `#ifdef`, which
is what makes a deselected feature absent from the binary. Python has no
compile step, so there is nothing to leave out. `boot` and `init_checks` are
`static late` for this reason, not by preference.

You can get *early* in Python — `early.launch.py` launches
`Node(package=feature, executable=feature)`, which works for an `ament_python`
package with a console script of that name — but not the *static* part. A
deselected feature would simply not be launched while remaining installed and
startable by hand, which is the opposite of the guarantee `static early`
exists to give. So compile-time binding is C++ only, and runtime binding is
available to both.

`featx-lsp -lint -implementations` enforces this, so the mistake is caught at
the model rather than becoming a deployment that quietly carries a feature it
was configured without.

**A C++ plugin genuinely unloads, and a Python one does not quite.** Its
library can be closed; Python has no `dlclose`, so unbinding an rclpy feature
calls its `shutdown`, drops the instance and makes the loader forget the class,
but the imported module stays resident. The feature is unbound in every way
that is observable over ROS, and the memory is not reclaimed.

## Project Website
https://jgyimah.github.io/featx/

```
 ███████████                     █████    █████ █████
░░███░░░░░░█                    ░░███    ░░███ ░░███ 
 ░███   █ ░   ██████   ██████   ███████   ░░███ ███  
 ░███████    ███░░███ ░░░░░███ ░░░███░     ░░█████   
 ░███░░░█   ░███████   ███████   ░███       ███░███  
 ░███  ░    ░███░░░   ███░░███   ░███ ███  ███ ░░███ 
 █████      ░░██████ ░░████████  ░░█████  █████ █████
░░░░░        ░░░░░░   ░░░░░░░░    ░░░░░  ░░░░░ ░░░░░ 
```
