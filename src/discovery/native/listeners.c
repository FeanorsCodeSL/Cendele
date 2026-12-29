#include "discovery.h"

#include <string.h>

static enum wildcard_scope wildcard_scope(const struct listener_state *state, size_t i, int family) {
    uint8_t flags = state->v4.wildcard[i] | state->v6.wildcard[i];
    if (state->v4.complete && state->v6.complete && flags == WILDCARD_DUAL) return WILDCARD_DUAL;
    if (family == AF_INET6) {
        return flags & (WILDCARD_IPV6 | WILDCARD_DUAL) ? WILDCARD_IPV6 : WILDCARD_NONE;
    }
    return state->v4.complete && (flags & (WILDCARD_IPV4 | WILDCARD_DUAL))
        ? WILDCARD_IPV4 : WILDCARD_NONE;
}

static void clear_service(struct service_cache *service) {
    if (service->observed) service->rotated = true;
    memset(service->data, 0, service->saved);
    service->saved = 0;
    service->due = 0;
    service->observed = false;
    service->kind = LISTENER_UNKNOWN;
}

static void handoff_wildcard(const struct service_cache *service, struct service_cache *target) {
    target->due = 0;
    if (target->observed || !service->saved) return;
    memcpy(target->data, service->data, service->saved);
    target->saved = service->saved;
    target->observed = true;
    target->kind = LISTENER_WILDCARD;
}

static struct listener_plan choose_bindings(struct listener_state *state, const struct binding *bindings,
                                            size_t count, const struct listener_evidence *evidence,
                                            size_t *representative) {
    struct listener_plan plan = {0};
    if (!evidence->attempted) {
        for (size_t i = 0; i < count; ++i) {
            plan.selected[i] = evidence->local[i];
            representative[i] = count;
        }
        return plan;
    }
    enum wildcard_scope scope[MAX_SERVICES];
    if (evidence->v4.complete) state->v4 = evidence->v4;
    if (evidence->v6.complete) state->v6 = evidence->v6;
    for (size_t i = 0; i < count; ++i) {
        scope[i] = wildcard_scope(state, i, bindings[i].family);
        if (state->v4.specific[i] || state->v6.specific[i]) plan.kind[i] = LISTENER_SPECIFIC;
        else if (scope[i]) plan.kind[i] = LISTENER_WILDCARD;
    }
    for (size_t i = 0; i < count; ++i) {
        representative[i] = count;
        if (scope[i]) {
            for (size_t j = 0; j < count; ++j) {
                if (evidence->local[j] && plan.kind[j] == LISTENER_WILDCARD &&
                    bindings[i].port == bindings[j].port && scope[i] == scope[j]) {
                    representative[i] = j;
                    break;
                }
            }
        }
        plan.selected[i] = evidence->local[i] &&
            (plan.kind[i] != LISTENER_WILDCARD || representative[i] == i);
    }
    return plan;
}

struct listener_plan select_listeners(struct listener_state *state, const struct binding *bindings,
                                      size_t count, const struct listener_evidence *evidence, uint64_t tick) {
    size_t representative[MAX_SERVICES];
    struct listener_plan plan = choose_bindings(state, bindings, count, evidence, representative);
    for (size_t i = 0; i < count; ++i) {
        struct service_cache *service = &state->services[i];
        if (evidence->local[i] && !service->was_local) service->due = 0;
        service->was_local = evidence->local[i];
        if (plan.selected[i] && plan.kind[i] == LISTENER_WILDCARD && service->kind == LISTENER_SPECIFIC) {
            clear_service(service);
        }
    }
    for (size_t i = 0; i < count; ++i) {
        struct service_cache *service = &state->services[i];
        if (!plan.selected[i] || plan.kind[i] != LISTENER_SPECIFIC || service->kind != LISTENER_WILDCARD) continue;
        if (service->observed && representative[i] < count) {
            handoff_wildcard(service, &state->services[representative[i]]);
        }
        clear_service(service);
    }
    for (size_t i = 0; i < count; ++i) {
        if (plan.kind[i] != LISTENER_WILDCARD || representative[i] == count || representative[i] == i) continue;
        struct service_cache *service = &state->services[i];
        if (!evidence->local[i] && service->kind == LISTENER_SPECIFIC) continue;
        struct service_cache *target = &state->services[representative[i]];
        if (service->observed) {
            if (service->kind != LISTENER_SPECIFIC) handoff_wildcard(service, target);
            else if (!target->observed) target->due = 0;
        }
        clear_service(service);
    }
    for (size_t i = 0; i < count; ++i) {
        plan.scrape[i] = plan.selected[i] && tick >= state->services[i].due;
    }
    return plan;
}
