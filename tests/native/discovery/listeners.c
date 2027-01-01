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

static void a_retired_alias_never_wakes_or_supplies_history_to_the_representative(void) {
    for (int kind = LISTENER_UNKNOWN; kind <= LISTENER_WILDCARD; ++kind) {
        struct listener_state state = {0};
        state.services[0] = (struct service_cache){.was_local = true, .due = 60};
        state.services[1] = known_service(kind, "stopped");
        set_retirement(&state.services[1], true);
        struct listener_plan plan = select_listeners(&state, pair, 2, &shared, 45);
        assert(plan.selected[0] && !plan.scrape[0] && !state.services[0].saved);
        assert(state.services[1].retired && state.services[1].fresh_generation && state.services[1].rotated);
    }
    puts(__func__);
}

static void active_wildcard_handoff_preserves_retirement_then_rotates_a_returning_target(void) {
    struct service_registry registry = {0};
    register_binding(&registry, "127.0.0.1", AF_INET, 8104);
    register_binding(&registry, "10.0.0.5", AF_INET, 8104);
    struct listener_state *state = &registry.listeners;
    struct service_cache *target = &state->services[1];
    struct listener_evidence evidence = shared;
    evidence.sockets[0] = evidence.sockets[1] = 1234;
    evidence.listeners[0] = evidence.listeners[1] = SOCKET_LISTENING;
    state->services[0] = known_service(LISTENER_WILDCARD, "start-1000");
    set_retirement(target, true);
    struct listener_plan plan = select_listeners(state, registry.bindings, 2, &evidence, 45);
    confirm_services(&registry, &plan, &evidence, NULL, 0);
    assert(plan.presence[0] == SERVICE_PRESENT && plan.presence[1] == SERVICE_UNKNOWN);
    assert(!plan.selected[1] && !plan.scrape[1] && target->retired);
    target->due = 60;
    evidence.local[0] = false;
    plan = select_listeners(state, registry.bindings, 2, &evidence, 46);
    confirm_services(&registry, &plan, &evidence, NULL, 0);
    assert(plan.scrape[1] && plan.presence[1] == SERVICE_PRESENT && !target->saved);
    assert(target->retired && target->rotated && !state->services[0].saved);
    set_retirement(target, false);
    assert(!target->retired && target->fresh_generation && target->rotated);
    target->rotated = false;
    evidence.local[0] = true;
    plan = select_listeners(state, registry.bindings, 2, &evidence, 47);
    assert(!plan.selected[1] && !target->rotated);
    state->services[0] = known_service(LISTENER_WILDCARD, "start-1000");
    evidence.local[0] = false;
    plan = select_listeners(state, registry.bindings, 2, &evidence, 48);
    expect_history(target, "start-1000");
    assert(plan.scrape[1] && target->fresh_generation && target->rotated);
    puts(__func__);
}

static struct candidate engine(const char *kind, const char *ip, uint16_t port, uint32_t pid) {
    struct candidate found = {.port = port, .pid = pid, .started = pid};
    snprintf(found.kind, sizeof found.kind, "%s", kind);
    snprintf(found.ip, sizeof found.ip, "%s", ip);
    return found;
}

static size_t slot(const struct service_registry *registry, const char *endpoint) {
    for (size_t i = 0; i < registry->count; ++i) {
        if (!strcmp(registry->bindings[i].endpoint, endpoint)) return i;
    }
    return MAX_SERVICES;
}

static struct service_registry configured(size_t count) {
    static struct service_registry registry;
    memset(&registry, 0, sizeof registry);
    for (size_t i = 0; i < count; ++i) {
        registry.origins[register_binding(&registry, "127.0.0.1", AF_INET, (uint16_t)(8000 + i))].configured = true;
    }
    return registry;
}

static enum service_presence presence(struct service_registry *registry, struct listener_evidence evidence,
                                      const struct candidate *replacement) {
    struct listener_plan plan = select_listeners(&registry->listeners, registry->bindings,
                                                 registry->count, &evidence, 10);
    confirm_services(registry, &plan, &evidence, replacement, replacement != NULL);
    return plan.presence[0];
}

static void an_empty_local_port_requires_a_definitive_lookup_and_no_live_owner(void) {
    struct service_registry registry = configured(1);
    struct listener_evidence evidence = {.local = {true}};
    assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
    evidence.listeners[0] = SOCKET_LISTENING;
    assert(presence(&registry, evidence, NULL) == SERVICE_PRESENT);
    evidence.listeners[0] = SOCKET_EMPTY;
    assert(presence(&registry, evidence, NULL) == SERVICE_ABSENT);
    struct candidate found = engine("vllm", "127.0.0.1", 8000, 7);
    attach_engines(&registry, &found, 1, 1);
    attach_engines(&registry, NULL, 0, 5);
    assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
    evidence.owners[0] = PROCESS_RUNNING;
    assert(presence(&registry, evidence, NULL) == SERVICE_PRESENT);
    evidence.owners[0] = PROCESS_EXITED;
    assert(presence(&registry, evidence, NULL) == SERVICE_ABSENT);
    evidence.local[0] = false;
    assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
    evidence.listeners[0] = SOCKET_LISTENING;
    assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
    puts(__func__);
}

static void a_container_requires_exit_and_a_current_inventory_without_a_replacement(void) {
    for (int direct = 0; direct < 2; ++direct) {
        struct service_registry registry = configured(0);
        struct candidate found = engine("vllm", direct ? "10.0.0.5" : "127.0.0.1", 8000, 7);
        found.container = true;
        found.on_link = direct;
        attach_engines(&registry, &found, 1, 1);
        assert(observe_engine(&registry.origins[0], direct ? 0 : 17, 0, direct));
        attach_engines(&registry, NULL, 0, 5);
        struct listener_evidence evidence = {.local = {!direct}, .sockets = {direct ? 0 : 17},
            .listeners = {direct ? SOCKET_UNKNOWN : SOCKET_LISTENING}, .inventory = INVENTORY_FRESH};
        assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
        evidence.owners[0] = PROCESS_RUNNING;
        assert(presence(&registry, evidence, NULL) == (direct ? SERVICE_UNKNOWN : SERVICE_PRESENT));
        evidence.owners[0] = PROCESS_EXITED;
        evidence.inventory = INVENTORY_CACHED;
        assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
        evidence.inventory = INVENTORY_FRESH;
        assert(presence(&registry, evidence, NULL) == SERVICE_ABSENT);
        evidence.inventory = INVENTORY_CACHED;
        assert(presence(&registry, evidence, NULL) == SERVICE_ABSENCE_CACHED);
        evidence.inventory = INVENTORY_UNKNOWN;
        assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
        evidence.inventory = INVENTORY_CACHED;
        assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
        evidence.inventory = INVENTORY_FRESH;
        struct candidate neighbor = engine("ollama", direct ? "127.0.0.1" : "10.0.0.5", 8000, 9);
        neighbor.wildcard = direct;
        assert(presence(&registry, evidence, &neighbor) == SERVICE_ABSENT);
        found.pid = 8;
        assert(presence(&registry, evidence, &found) == SERVICE_UNKNOWN);
        evidence.group[0] = true;
        evidence.local[0] = false;
        assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
        attach_engines(&registry, &found, 1, 9);
        evidence.group[0] = false;
        evidence.local[0] = true;
        evidence.owners[0] = PROCESS_RUNNING;
        assert(presence(&registry, evidence, NULL) == SERVICE_PRESENT);
    }
    puts(__func__);
}

static void a_known_proxy_alone_does_not_keep_a_service_alive(void) {
    struct service_registry registry = configured(1);
    struct candidate found = engine("vllm", "127.0.0.1", 8100, 7);
    found.container = true;
    found.others[found.other_count++] = (struct publication){.ip = "127.0.0.1", .port = 8000};
    attach_engines(&registry, &found, 1, 1);
    assert(observe_engine(&registry.origins[0], 17, 0, false));
    attach_engines(&registry, NULL, 0, 5);
    struct listener_evidence evidence = {.local = {true}, .listeners = {SOCKET_LISTENING}, .sockets = {17},
        .owners = {PROCESS_EXITED}, .inventory = INVENTORY_FRESH};
    assert(presence(&registry, evidence, NULL) == SERVICE_ABSENT);
    found.pid = 8;
    assert(presence(&registry, evidence, &found) == SERVICE_UNKNOWN);
    evidence.sockets[0] = 18;
    assert(presence(&registry, evidence, NULL) == SERVICE_PRESENT);
    evidence.sockets[0] = 0;
    assert(presence(&registry, evidence, NULL) != SERVICE_ABSENT);
    evidence.listeners[0] = SOCKET_UNKNOWN;
    assert(presence(&registry, evidence, NULL) == SERVICE_UNKNOWN);
    evidence.listeners[0] = SOCKET_EMPTY;
    assert(presence(&registry, evidence, NULL) == SERVICE_ABSENT);
    puts(__func__);
}

static void a_returning_process_wakes_a_retired_address_before_the_retry_tick(void) {
    static struct service_registry registry;
    registry = configured(1);
    struct candidate service = engine("tensorfold", "127.0.0.1", 8000, 3);
    struct service_cache *cache = &registry.listeners.services[0];
    set_retirement(cache, true);
    cache->due = 47;
    cache->was_local = true;
    struct listener_evidence evidence = {.local = {true}, .owners = {PROCESS_RUNNING}};
    attach_engines(&registry, &service, 1, 44);
    struct listener_plan plan = select_listeners(&registry.listeners, registry.bindings, 1, &evidence, 44);
    confirm_services(&registry, &plan, &evidence, &service, 1);
    assert(plan.presence[0] == SERVICE_PRESENT && plan.scrape[0]);
    assert(cache->retired && cache->rotated);
    set_retirement(cache, false);
    cache->due = 47;
    attach_engines(&registry, &service, 1, 45);
    plan = select_listeners(&registry.listeners, registry.bindings, 1, &evidence, 45);
    assert(!plan.scrape[0]);
    puts(__func__);
}

static void engines_come_and_go_without_moving_another_history(void) {
    static struct service_registry registry;
    registry = configured(1);
    const struct candidate first[] = {engine("vllm", "127.0.0.1", 9001, 1), engine("sglang", "127.0.0.1", 9002, 2)};
    const struct candidate second[] = {engine("ollama", "127.0.0.1", 9003, 3), engine("sglang", "127.0.0.1", 9002, 2)};
    attach_engines(&registry, first, 2, 1);
    for (size_t i = 1; i < 3; ++i) registry.listeners.services[i] = known_service(LISTENER_SPECIFIC, i == 1 ? "first" : "second");
    attach_engines(&registry, second, 2, 5);
    assert(registry.count == 4);
    assert(!registry.origins[slot(&registry, "127.0.0.1:9001")].engine.pid);
    expect_history(&registry.listeners.services[slot(&registry, "127.0.0.1:9001")], "first");
    expect_history(&registry.listeners.services[slot(&registry, "127.0.0.1:9002")], "second");
    assert(registry.origins[slot(&registry, "127.0.0.1:9002")].engine.pid == 2);
    attach_engines(&registry, first, 2, 9);
    assert(registry.count == 4 && registry.origins[slot(&registry, "127.0.0.1:9001")].engine.pid == 1);
    expect_history(&registry.listeners.services[slot(&registry, "127.0.0.1:9001")], "first");
    puts(__func__);
}

static void a_full_registry_replaces_only_the_engine_missing_longest(void) {
    static struct service_registry registry;
    registry = configured(5);
    struct candidate found[] = {engine("vllm", "127.0.0.1", 9001, 1), engine("vllm", "127.0.0.1", 9002, 2),
                                engine("vllm", "127.0.0.1", 9003, 3), engine("vllm", "127.0.0.1", 9004, 4)};
    attach_engines(&registry, found, 3, 1);
    for (size_t i = 0; i < MAX_SERVICES; ++i) registry.listeners.services[i] = known_service(LISTENER_SPECIFIC, "kept");
    registry.listeners.v4.wildcard[6] = WILDCARD_IPV4;
    attach_engines(&registry, found, 4, 5);
    assert(slot(&registry, "127.0.0.1:9004") == MAX_SERVICES);
    const struct candidate one[] = {found[0], found[2]};
    attach_engines(&registry, one, 2, 9);
    attach_engines(&registry, one, 1, 13);
    set_retirement(&registry.listeners.services[6], true);
    const struct candidate next[] = {found[0], found[3]};
    attach_engines(&registry, next, 2, 17);
    assert(slot(&registry, "127.0.0.1:9002") == MAX_SERVICES && slot(&registry, "127.0.0.1:9004") == 6);
    assert(!registry.listeners.services[6].saved && registry.listeners.services[6].rotated);
    assert(!registry.listeners.services[6].retired && !registry.listeners.services[6].fresh_generation);
    assert(!registry.listeners.v4.wildcard[6]);
    for (size_t i = 0; i < MAX_SERVICES; ++i) {
        if (i != 6) expect_history(&registry.listeners.services[i], "kept");
    }
    assert(slot(&registry, "127.0.0.1:9003") == 7);
    puts(__func__);
}

static void configured_addresses_always_keep_their_slots(void) {
    static struct service_registry registry;
    registry = configured(MAX_SERVICES);
    const struct candidate found[] = {engine("vllm", "127.0.0.1", 9001, 1), engine("trtllm", "127.0.0.1", 8003, 2)};
    attach_engines(&registry, found, 2, 1);
    assert(slot(&registry, "127.0.0.1:9001") == MAX_SERVICES);
    assert(registry.origins[3].engine.pid == 2 && registry.origins[3].configured);
    puts(__func__);
}

static void an_engine_behind_a_shared_listener_joins_its_configured_address(void) {
    static struct service_registry registry;
    memset(&registry, 0, sizeof registry);
    registry.origins[register_binding(&registry, "10.0.0.5", AF_INET, 9000)].configured = true;
    registry.listeners.v4 = registry.listeners.v6 = (struct listener_scan){.complete = true};
    registry.listeners.v4.wildcard[0] = WILDCARD_IPV4;
    struct candidate found = engine("vllm", "127.0.0.1", 9000, 1);
    attach_engines(&registry, &found, 1, 1);
    assert(registry.count == 2 && !registry.origins[0].engine.pid);
    registry.count = 1;
    found.wildcard = true;
    attach_engines(&registry, &found, 1, 1);
    assert(registry.count == 1 && registry.origins[0].engine.pid == 1);
    registry.listeners.v4.wildcard[0] = 0;
    registry.listeners.v6.wildcard[0] = WILDCARD_DUAL;
    found = engine("sglang", "::1", 9000, 2);
    found.wildcard = true;
    attach_engines(&registry, &found, 1, 1);
    assert(registry.count == 1 && registry.origins[0].engine.pid == 2);
    puts(__func__);
}

static void one_engine_published_twice_is_one_service(void) {
    static struct service_registry registry;
    registry = configured(2);
    struct candidate found = engine("vllm", "127.0.0.1", 8100, 1);
    found.wildcard = true;
    found.others[found.other_count++] = (struct publication){.ip = "127.0.0.1", .port = 8000};
    attach_engines(&registry, &found, 1, 1);
    assert(registry.count == 2 && registry.origins[0].engine.pid == 1 && !registry.origins[1].engine.pid);
    found.others[found.other_count++] = (struct publication){.ip = "127.0.0.1", .port = 8001};
    registry.listeners.services[1] = known_service(LISTENER_SPECIFIC, "same counters");
    set_retirement(&registry.listeners.services[1], true);
    for (uint64_t tick = 2; tick < 4; ++tick) {
        attach_engines(&registry, &found, 1, tick);
        assert(registry.count == 2 && registry.origins[0].engine.pid == 1);
        assert(registry.origins[1].duplicate && !registry.origins[1].engine.pid);
        assert(!registry.listeners.services[1].saved && !registry.listeners.services[1].observed);
        assert(registry.listeners.services[1].retired && registry.listeners.services[1].fresh_generation);
        struct listener_evidence evidence = {.local = {true, true}, .listeners = {SOCKET_LISTENING, SOCKET_LISTENING}};
        struct listener_plan plan = select_listeners(&registry.listeners, registry.bindings, 2, &evidence, tick);
        confirm_services(&registry, &plan, &evidence, &found, 1);
        assert(!plan.scrape[1] && !plan.selected[1] && plan.presence[1] == SERVICE_UNKNOWN);
    }
    attach_engines(&registry, NULL, 0, 4);
    assert(!registry.origins[1].duplicate);
    puts(__func__);
}

static void a_changed_socket_outlives_a_scan_until_the_engine_is_located_again(void) {
    static struct service_registry registry;
    registry = configured(1);
    struct candidate found = engine("sglang", "127.0.0.1", 8000, 1);
    struct service_origin *origin = &registry.origins[0];
    found.metrics_port = 9100;
    attach_engines(&registry, &found, 1, 1);
    assert(observe_engine(origin, 7, 0, false) && !origin->metrics_ready);
    assert(observe_engine(origin, 7, 40, false) && origin->metrics_ready);
    assert(observe_engine(origin, 7, 41, false) && !origin->metrics_ready);
    found.checks = 1;
    attach_engines(&registry, &found, 1, 2);
    assert(!observe_engine(origin, 8, 41, false) && !origin->metrics_ready);
    found.checks = 0;
    attach_engines(&registry, &found, 1, 3);
    assert(observe_engine(origin, 8, 41, false) && !origin->metrics_ready);
    found.started = 2;
    attach_engines(&registry, &found, 1, 4);
    assert(observe_engine(origin, 9, 41, false) && origin->metrics_ready);
    puts(__func__);
}

static void runners_belong_to_the_process_that_started_them(void) {
    static struct service_registry registry;
    registry = configured(1);
    struct candidate found[MAX_RUNNERS + 5];
    size_t count = 0;
    found[count++] = engine("ollama", "127.0.0.1", 11434, 10);
    found[count++] = engine("ollama", "127.0.0.1", 11435, 20);
    found[count++] = engine("llamacpp", "127.0.0.1", 9931, 30);
    for (uint32_t i = 0; i < MAX_RUNNERS + 1; ++i) {
        found[count] = engine("llamacpp", "127.0.0.1", (uint16_t)(20000 + i), 40 + i);
        found[count++].parent = i ? 10 : 20;
    }
    found[count] = engine("llamacpp", "127.0.0.1", 21000, 60);
    found[count++].parent = 99;
    attach_engines(&registry, found, count, 1);
    const struct service_origin *full = &registry.origins[slot(&registry, "127.0.0.1:11434")];
    const struct service_origin *other = &registry.origins[slot(&registry, "127.0.0.1:11435")];
    assert(full->runner_count == MAX_RUNNERS && !full->crowded && full->runners[0].pid == 41);
    assert(other->runner_count == 1 && other->runners[0].pid == 40);
    assert(slot(&registry, "127.0.0.1:21000") < MAX_SERVICES);
    assert(slot(&registry, "127.0.0.1:20000") == MAX_SERVICES);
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
    a_returning_process_wakes_a_retired_address_before_the_retry_tick();
    engines_come_and_go_without_moving_another_history();
    a_full_registry_replaces_only_the_engine_missing_longest();
    configured_addresses_always_keep_their_slots();
    an_engine_behind_a_shared_listener_joins_its_configured_address();
    one_engine_published_twice_is_one_service();
    a_changed_socket_outlives_a_scan_until_the_engine_is_located_again();
    runners_belong_to_the_process_that_started_them();
    a_retired_alias_never_wakes_or_supplies_history_to_the_representative();
    active_wildcard_handoff_preserves_retirement_then_rotates_a_returning_target();
    an_empty_local_port_requires_a_definitive_lookup_and_no_live_owner();
    a_container_requires_exit_and_a_current_inventory_without_a_replacement();
    a_known_proxy_alone_does_not_keep_a_service_alive();
    return 0;
}
