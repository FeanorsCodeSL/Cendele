#include "discovery.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

static const struct binding pair[] = {
    {.family = AF_INET, .port = 8000},
    {.family = AF_INET, .port = 8000}
};

static const struct listener_evidence shared = {
    .local = {true, true},
    .attempted = true,
    .v4 = {.complete = true, .wildcard = {WILDCARD_IPV4, WILDCARD_IPV4}},
    .v6 = {.complete = true}
};

static struct service_cache known_service(enum listener_kind kind, const char *history) {
    struct service_cache service = {.was_local = true, .kind = kind, .observed = true};
    service.saved = strlen(history);
    memcpy(service.data, history, service.saved);
    return service;
}

static void expect_history(const struct service_cache *service, const char *history) {
    assert(service->observed && service->saved == strlen(history));
    assert(memcmp(service->data, history, service->saved) == 0);
}

static void distinct_ports_specific_and_v6_only_stay_independent(void) {
    const struct binding bindings[] = {
        {.family = AF_INET6, .port = 8000}, {.family = AF_INET, .port = 8000},
        {.family = AF_INET, .port = 8000}, {.family = AF_INET6, .port = 8001},
        {.family = AF_INET, .port = 8001}, {.family = AF_INET, .port = 8001},
        {.family = AF_INET, .port = 8002}, {.family = AF_INET6, .port = 8002}
    };
    struct listener_evidence evidence = {
        .local = {true, true, true, true, true, true, true, true},
        .attempted = true,
        .v4 = {.complete = true, .wildcard = {
            [3] = WILDCARD_IPV4, [4] = WILDCARD_IPV4, [5] = WILDCARD_IPV4,
            [6] = WILDCARD_IPV4, [7] = WILDCARD_IPV4
        }},
        .v6 = {.complete = true, .specific = {[2] = true}, .wildcard = {
            WILDCARD_DUAL, WILDCARD_DUAL, WILDCARD_DUAL, WILDCARD_IPV6,
            WILDCARD_IPV6, WILDCARD_IPV6, WILDCARD_DUAL, WILDCARD_DUAL
        }}
    };
    struct listener_state state = {0};
    struct listener_plan plan = select_listeners(&state, bindings, MAX_SERVICES, &evidence, 1);
    const bool expected[] = {true, false, true, true, true, false, true, true};
    for (size_t i = 0; i < MAX_SERVICES; ++i) {
        assert(plan.selected[i] == expected[i]);
        assert(plan.scrape[i] == expected[i]);
    }
    assert(plan.kind[2] == LISTENER_SPECIFIC);
    puts(__func__);
}

static void incomplete_scans_reuse_only_the_last_complete_family(void) {
    const struct binding bindings[] = {
        {.family = AF_INET, .port = 8000}, {.family = AF_INET6, .port = 8000}
    };
    struct listener_state state = {0};
    struct listener_evidence evidence = {
        .local = {true, true},
        .attempted = true,
        .v6 = {.complete = true, .wildcard = {WILDCARD_DUAL, WILDCARD_DUAL}}
    };
    struct listener_plan plan = select_listeners(&state, bindings, 2, &evidence, 1);
    assert(plan.scrape[0] && plan.scrape[1]);
    assert(plan.kind[0] == LISTENER_UNKNOWN);
    evidence.v4.complete = true;
    evidence.v6.complete = false;
    evidence.v6.specific[1] = true;
    plan = select_listeners(&state, bindings, 2, &evidence, 2);
    assert(plan.scrape[0] && !plan.scrape[1]);
    evidence.v4.complete = false;
    evidence.v4.specific[0] = true;
    plan = select_listeners(&state, bindings, 2, &evidence, 3);
    assert(plan.scrape[0] && !plan.scrape[1]);
    evidence.v6.complete = true;
    plan = select_listeners(&state, bindings, 2, &evidence, 4);
    assert(plan.scrape[0] && plan.scrape[1]);
    assert(plan.kind[0] == LISTENER_WILDCARD && plan.kind[1] == LISTENER_SPECIFIC);
    puts(__func__);
}

static void missed_inspection_keeps_history_for_the_next_partial_scan(void) {
    struct listener_state state = {0};
    struct listener_plan plan = select_listeners(&state, pair, 2, &shared, 1);
    assert(plan.scrape[0] && !plan.scrape[1]);
    struct listener_evidence missing = {.local = {true, true}};
    plan = select_listeners(&state, pair, 2, &missing, 2);
    assert(plan.scrape[0] && plan.scrape[1]);
    assert(plan.kind[0] == LISTENER_UNKNOWN && plan.kind[1] == LISTENER_UNKNOWN);
    missing.attempted = true;
    plan = select_listeners(&state, pair, 2, &missing, 3);
    assert(plan.scrape[0] && !plan.scrape[1]);
    puts(__func__);
}

static void address_loss_transfers_history_and_return_rotates_the_displaced_endpoint(void) {
    struct listener_state state = {0};
    state.services[0] = known_service(LISTENER_WILDCARD, "outage");
    state.services[1] = (struct service_cache){.was_local = true, .due = 11};
    struct listener_evidence evidence = shared;
    evidence.local[0] = false;
    struct listener_plan plan = select_listeners(&state, pair, 2, &evidence, 8);
    assert(!plan.scrape[0] && plan.scrape[1]);
    expect_history(&state.services[1], "outage");
    assert(!state.services[1].rotated && state.services[1].kind == LISTENER_WILDCARD);
    assert(!state.services[0].observed && !state.services[0].saved && state.services[0].rotated);
    plan = select_listeners(&state, pair, 2, &shared, 9);
    assert(plan.scrape[0] && !plan.scrape[1]);
    expect_history(&state.services[0], "outage");
    assert(state.services[0].rotated && !state.services[1].saved);
    puts(__func__);
}

static void moving_specific_listener_preserves_wildcard_outage_in_both_orders(void) {
    for (size_t i = 0; i < 2; ++i) {
        size_t other = 1 - i;
        struct listener_state state = {0};
        state.services[i] = known_service(LISTENER_WILDCARD, "outage");
        state.services[other] = known_service(LISTENER_SPECIFIC, "independent");
        struct listener_evidence evidence = shared;
        evidence.v4.specific[i] = true;
        struct listener_plan plan = select_listeners(&state, pair, 2, &evidence, 12);
        assert(plan.scrape[i] && plan.scrape[other]);
        assert(!state.services[i].saved && !state.services[i].observed);
        expect_history(&state.services[other], "outage");
        assert(state.services[i].rotated && state.services[other].rotated);
        assert(state.services[other].kind == LISTENER_WILDCARD);
    }
    puts(__func__);
}

static void displaced_specific_wakes_the_unseen_representative_only_once(void) {
    struct listener_state state = {0};
    state.services[0] = (struct service_cache){.was_local = true, .due = 12};
    state.services[1] = known_service(LISTENER_SPECIFIC, "independent");
    struct listener_plan plan = select_listeners(&state, pair, 2, &shared, 9);
    assert(plan.scrape[0] && !plan.scrape[1]);
    assert(!state.services[0].observed && !state.services[0].saved);
    assert(!state.services[1].saved && state.services[1].rotated);
    state.services[0].due = 13;
    plan = select_listeners(&state, pair, 2, &shared, 10);
    assert(plan.selected[0] && !plan.scrape[0] && !plan.scrape[1]);
    plan = select_listeners(&state, pair, 2, &shared, 13);
    assert(plan.scrape[0] && !plan.scrape[1]);
    puts(__func__);
}

static void address_return_wakes_a_binding_without_listener_evidence(void) {
    struct listener_state state = {0};
    state.services[0] = (struct service_cache){.was_local = true, .due = 13};
    struct listener_evidence evidence = {0};
    struct listener_plan plan = select_listeners(&state, pair, 1, &evidence, 10);
    assert(!plan.selected[0] && !plan.scrape[0]);
    evidence.local[0] = true;
    plan = select_listeners(&state, pair, 1, &evidence, 11);
    assert(plan.scrape[0]);
    puts(__func__);
}

static void alias_cannot_overwrite_an_observed_representative(void) {
    struct listener_state state = {0};
    state.services[0] = known_service(LISTENER_WILDCARD, "current");
    state.services[1] = known_service(LISTENER_UNKNOWN, "alias");
    struct listener_plan plan = select_listeners(&state, pair, 2, &shared, 15);
    assert(plan.scrape[0] && !plan.scrape[1]);
    expect_history(&state.services[0], "current");
    assert(!state.services[0].rotated && !state.services[1].saved);
    puts(__func__);
}

static void lost_specific_address_retains_its_independent_outage(void) {
    struct listener_state state = {0};
    state.services[1] = known_service(LISTENER_SPECIFIC, "independent");
    struct listener_evidence evidence = shared;
    evidence.local[1] = false;
    struct listener_plan plan = select_listeners(&state, pair, 2, &evidence, 23);
    assert(plan.scrape[0] && !plan.scrape[1]);
    expect_history(&state.services[1], "independent");
    assert(!state.services[1].rotated && !state.services[0].saved);
    puts(__func__);
}

int main(void) {
    distinct_ports_specific_and_v6_only_stay_independent();
    incomplete_scans_reuse_only_the_last_complete_family();
    missed_inspection_keeps_history_for_the_next_partial_scan();
    address_loss_transfers_history_and_return_rotates_the_displaced_endpoint();
    moving_specific_listener_preserves_wildcard_outage_in_both_orders();
    displaced_specific_wakes_the_unseen_representative_only_once();
    address_return_wakes_a_binding_without_listener_evidence();
    alias_cannot_overwrite_an_observed_representative();
    lost_specific_address_retains_its_independent_outage();
    return 0;
}
