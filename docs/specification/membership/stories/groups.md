# Keep several groups apart
[Membership](../README.md) · [User stories](../../stories.md)

Product contract for models split across Sparks that also run other engines or other groups.

## User Stories

### Follow several engines and groups on the same Sparks

#### GROUP-02 — Keep several groups apart

**Story.** As the administrator, I want a model split across Sparks grouped correctly while other engines run on the same Sparks, so that nothing is counted twice or hidden.

- **AC1:** Given vLLM, SGLang and TensorFold models split across Sparks, when three consecutive readings agree, then each group is recognised on whichever coordination port it uses, also when several groups share the same Sparks, and a worker of one engine never joins a model of another.
- **AC2:** Given a group, when a second engine starts, runs or stops on any of its Sparks, then that engine stays independent and in the totals, and the group keeps its state, its totals and any decision I saved, live and at a selected second. When two models could own the same worker, both stay unresolved and out of the totals until I decide.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| GROUP-02 | AC1 | `tests/cases/GROUP-02.py` (`SeveralGroups.test_groups_on_shared_sparks_are_recognised_on_their_own_ports`, `SeveralGroups.test_a_worker_of_another_engine_or_port_does_not_join`), `tests/live/GROUP-02.py` (`main`), `tests/blood/membership/hub/matcher_tests.blood` (`test "GROUP-02 each engine takes only workers of its own kind on its own port"`, `test "GROUP-02 groups crossing the same two Sparks stay apart on their own ports"`) |
| GROUP-02 | AC2 | `tests/cases/GROUP-02.py` (`SeveralGroups.test_a_second_engine_starts_and_stops_while_the_group_holds`, `SeveralGroups.test_two_possible_owners_stay_out_of_the_totals_until_decided`, `SavedChoices.test_a_choice_survives_other_engines_and_a_restart`, `SavedChoices.test_a_choice_saved_for_whole_sparks_is_checked_before_it_applies`), `tests/live/GROUP-02.py` (`main`), `tests/blood/membership/hub/matcher_tests.blood` (`test "GROUP-02 two services that could own one connection are both unresolved"`, `test "GROUP-02 an undeclared service never inherits a port another service declared"`, `test "GROUP-02 a second engine on a worker Spark does not claim the serving Spark as its worker"`, `test "GROUP-02 unrelated changes keep the streak while a changed connection restarts it"`, `test "GROUP-02 losing or restarting a participant requires three fresh readings"`, `test "GROUP-02 a declared group is undisturbed by an undeclared claim on the same worker"`, `test "GROUP-02 a saved choice ignores other engines and yields to a rival of its own while its Spark is silent"`) |
