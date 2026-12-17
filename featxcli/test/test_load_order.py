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

"""The order a feature and the feature it is declared beneath come up in.

A selected child beneath a deselected parent is a rule violation, and the
rules are checked before every command, so binding a child first leaves the
configuration in a state that refuses the command which would repair it. What
is checked here is that the parent goes up first instead, and that a parent
which cannot go up at all stops the load rather than being bound around.
"""

from unittest.mock import patch

import pytest

from featxcli.verb import load


class FakeConfigurator:
    """Enough of a configurator to answer the questions the order asks.

    ``selected_after`` stands for what another process writes while this one
    waits on it: a parent that loads successfully is deselected when asked
    before the subprocess runs and selected when asked after.
    """

    def __init__(self, parents, selected=(), bindings=None, selected_after=()):
        self.parents = parents
        self.selected = set(selected)
        self.bindings = bindings or {}
        self.selected_after = set(selected_after)
        self.rereads = 0

    def get_parent(self, name):
        return self.parents.get(name, 'root')

    def get_is_selected(self, name):
        return name in self.selected

    def get_binding_mode(self, name):
        return self.bindings.get(name, ('Dynamic', 'Late'))[0]

    def get_binding_time(self, name):
        return self.bindings.get(name, ('Dynamic', 'Late'))[1]

    def reread(self):
        self.rereads += 1
        self.selected |= self.selected_after


@pytest.fixture
def verb():
    return load.LoadVerb()


def bring_up(verb, configurator, up=(), up_after=()):
    """Run the step under test and record the commands it ran.

    ``up`` is what the running system has bound, and ``up_after`` what it has
    once the load of a parent has run, so the two questions the step asks --
    what the configuration records and what is actually running -- can be
    answered differently, which is the case a restart leaves behind.
    """
    running = set(up)

    def ran(command):
        running.update(up_after)

    with patch.object(load, 'configurator', configurator), \
            patch.object(load.hosts, 'up',
                         side_effect=lambda name, static_early=False: name in running), \
            patch.object(load.subprocess, 'run', side_effect=ran) as run:
        answer = verb.bring_up_parent('child')

    return answer, [call.args[0] for call in run.call_args_list]


class TestBringingUpTheParent:

    def test_a_feature_at_the_top_of_the_model_has_nothing_to_bring_up(self, verb):
        answer, calls = bring_up(verb, FakeConfigurator({'child': 'root'}))

        assert answer is True
        assert calls == []

    def test_a_parent_already_up_is_left_alone(self, verb):
        answer, calls = bring_up(verb, FakeConfigurator(
            {'child': 'parent'}, selected=['parent']), up=['parent'])

        assert answer is True
        assert calls == []

    def test_a_deselected_parent_is_loaded_before_the_child_is_bound(self, verb):
        answer, calls = bring_up(
            verb, FakeConfigurator({'child': 'parent'}, selected_after=['parent']),
            up_after=['parent'])

        assert answer is True
        assert calls == [['ros2', 'featx', 'load', '-f', 'parent']]

    def test_a_parent_the_configuration_claims_but_nothing_bound_is_loaded(self, verb):
        # What a restart leaves behind: only what is compiled in comes back
        # up, while the configuration goes on selecting the rest.
        answer, calls = bring_up(
            verb, FakeConfigurator({'child': 'parent'}, selected=['parent']),
            up_after=['parent'])

        assert answer is True
        assert calls == [['ros2', 'featx', 'load', '-f', 'parent']]

    def test_a_parent_that_does_not_come_up_stops_the_load(self, verb):
        # Nothing came of the load, so nothing is bound: reporting the state
        # the model forbids is better than creating it.
        answer, calls = bring_up(verb, FakeConfigurator({'child': 'parent'}))

        assert answer is False
        assert calls == [['ros2', 'featx', 'load', '-f', 'parent']]

    def test_a_static_early_parent_is_not_even_attempted(self, verb):
        # It is in the build or it is absent; a runtime load cannot settle it.
        answer, calls = bring_up(verb, FakeConfigurator(
            {'child': 'parent'}, bindings={'parent': ('Static', 'Early')}))

        assert answer is False
        assert calls == []

    def test_the_answer_is_read_back_rather_than_assumed(self, verb):
        configurator = FakeConfigurator({'child': 'parent'}, selected_after=['parent'])
        bring_up(verb, configurator, up_after=['parent'])

        # The verb reports what it cannot do and still exits cleanly, so the
        # exit status says nothing and the configuration has to be read again.
        assert configurator.rereads == 1
