# See every model at once
[Overview](../README.md) · [User stories](../../stories.md)

Product contract for comparing all the models a cluster runs, whatever their engines and Sparks, on one screen.

## User Stories

### Compare the models of a cluster

#### VIEW-02 — See every model at once

**Story.** As the administrator, I want one row and one line per model, so that no model hides behind another.

- **AC1:** Given several models are running, when I open the overview, then the top shows live speed, requests in progress and queue added across the included models, and tells me in words when a model that only gives an average is left out, when a total is partial, and when nothing can be read.
- **AC2:** Given models on any engine and any Spark, when I look at the list, then each model has a row with its engine, all of its Sparks, speed, first token, queue, requests in progress and KV cache, an averaged speed is labelled as an average, a number the engine does not give differs from a missing one and from zero, and a model left out of the totals stays visible and says why.
- **AC3:** Given up to thirty models, when I look at the chart, then each model has a line I can match to its row without relying on color alone. Pointing at or focusing a row highlights its line. A missing reading leaves a gap. Once a Spark confirms a stop, that service's row and line disappear from the live overview, even after a reload. Selecting an earlier second shows what ran then. A different model on the same port gets its own line.
- **AC4:** Given I select a past second on a 320, 390, 768 or 1,376 pixel wide screen, when the rows update, then they show that second's readings, their Spark links keep it, and the page never scrolls sideways.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| VIEW-02 | AC1 | `tests/cases/VIEW-02.py` (`SeveralModels.test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model`, `SeveralModels.test_an_excluded_model_stays_visible_and_says_why`, `SeveralModels.test_an_older_agent_and_a_lost_hub_still_read_correctly`), `tests/live/VIEW-02.py` (`main`) |
| VIEW-02 | AC2 | `tests/cases/VIEW-02.py` (`SeveralModels.test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model`, `SeveralModels.test_several_engine_scopes_add_speed_and_show_the_worst_cache_and_first_token`, `SeveralModels.test_an_excluded_model_stays_visible_and_says_why`, `SeveralModels.test_an_address_without_a_known_engine_is_never_called_vllm`), `tests/live/VIEW-02.py` (`main`) |
| VIEW-02 | AC3 | `tests/cases/VIEW-02.py` (`SeveralModels.test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model`, `SeveralModels.test_a_model_that_stops_or_changes_keeps_its_own_line`, `SeveralModels.test_a_stop_on_one_spark_rescales_the_chart_until_an_earlier_selection`, `SeveralModels.test_latest_stop_hides_only_its_endpoint_while_history_loads`, `SeveralModels.test_a_returning_engine_loses_its_startup_warning_when_the_model_appears`, `SeveralModels.test_a_return_rejoins_only_the_same_model_after_a_stop`, `SeveralModels.test_thirty_services_stay_readable_and_a_row_emphasises_its_line`), `tests/live/VIEW-02.py` (`main`) |
| VIEW-02 | AC4 | `tests/cases/VIEW-02.py` (`SeveralModels.test_a_mix_of_engines_has_added_figures_and_a_row_and_line_per_model`, `SeveralModels.test_thirty_services_stay_readable_and_a_row_emphasises_its_line`), `tests/live/VIEW-02.py` (`main`) |
