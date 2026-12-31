#include "discovery.h"

#include <stdio.h>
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

static size_t find_binding(const struct service_registry *registry, const char *endpoint) {
    size_t i = 0;
    while (i < registry->count && strcmp(registry->bindings[i].endpoint, endpoint)) ++i;
    return i;
}

static size_t longest_missing(const struct service_registry *registry) {
    size_t found = MAX_SERVICES;
    for (size_t i = 0; i < registry->count; ++i) {
        const struct service_origin *origin = &registry->origins[i];
        if (origin->configured || origin->engine.pid) continue;
        if (found == MAX_SERVICES || origin->left < registry->origins[found].left) found = i;
    }
    return found;
}

size_t register_binding(struct service_registry *registry, const char *ip, int family, uint16_t port) {
    struct binding next = {.family = family, .port = port};
    snprintf(next.ip, sizeof next.ip, "%s", ip);
    snprintf(next.endpoint, sizeof next.endpoint, family == AF_INET6 ? "[%s]:%u" : "%s:%u", next.ip, port);
    size_t i = find_binding(registry, next.endpoint);
    if (i < registry->count) return i;
    const bool reused = registry->count == MAX_SERVICES;
    if (!reused) i = registry->count++;
    else if ((i = longest_missing(registry)) == MAX_SERVICES) return i;
    struct listener_state *listeners = &registry->listeners;
    struct service_cache *service = &listeners->services[i];
    memset(service->data, 0, service->saved);
    service->saved = 0;
    service->due = 0;
    service->was_local = service->observed = false;
    service->rotated = reused;
    service->kind = LISTENER_UNKNOWN;
    listeners->v4.specific[i] = listeners->v6.specific[i] = false;
    listeners->v4.wildcard[i] = listeners->v6.wildcard[i] = 0;
    registry->bindings[i] = next;
    registry->origins[i] = (struct service_origin){0};
    return i;
}

static bool shares_listener(const struct service_registry *registry, size_t index, const struct candidate *engine,
                            int family) {
    const struct binding *binding = &registry->bindings[index];
    const struct listener_state *listeners = &registry->listeners;
    if (!registry->origins[index].configured || !engine->wildcard || binding->port != engine->port ||
        listeners->v4.specific[index] || listeners->v6.specific[index]) return false;
    enum wildcard_scope scope = wildcard_scope(listeners, index, binding->family);
    if (binding->family == AF_INET) return scope == (family == AF_INET ? WILDCARD_IPV4 : WILDCARD_DUAL);
    return family == AF_INET6 && scope != WILDCARD_NONE;
}

static const struct candidate *serving_parent(const struct candidate *candidates, size_t count,
                                              const struct candidate *runner) {
    for (size_t i = 0; runner->parent && i < count; ++i) {
        if (candidates[i].pid == runner->parent) return &candidates[i];
    }
    return NULL;
}

static void attach_runners(struct service_origin *origin, const struct candidate *candidates, size_t count) {
    for (size_t i = 0; i < count; ++i) {
        if (candidates[i].parent != origin->engine.pid) continue;
        if (origin->runner_count < MAX_RUNNERS) origin->runners[origin->runner_count++] = candidates[i];
        else origin->crowded = true;
    }
}

void attach_engines(struct service_registry *registry, const struct candidate *candidates, size_t count,
                    uint64_t tick) {
    for (size_t i = 0; i < registry->count; ++i) {
        struct service_origin *origin = &registry->origins[i];
        if (origin->engine.pid) origin->left = tick;
        origin->engine = (struct candidate){0};
        origin->runner_count = 0;
        origin->settled = origin->crowded = false;
        registry->bindings[i].on_link = false;
    }
    for (int pass = 0; pass < 2; ++pass) {
        const bool known = pass == 0;
        for (size_t i = 0; i < count; ++i) {
            const struct candidate *engine = &candidates[i];
            const int family = strchr(engine->ip, ':') ? AF_INET6 : AF_INET;
            char endpoint[sizeof registry->bindings->endpoint];
            if (serving_parent(candidates, count, engine)) continue;
            snprintf(endpoint, sizeof endpoint, family == AF_INET6 ? "[%s]:%u" : "%s:%u", engine->ip, engine->port);
            size_t own = find_binding(registry, endpoint);
            const bool found = own < registry->count;
            bool shared = false;
            for (size_t j = 0; !found && j < registry->count; ++j) {
                if (!shares_listener(registry, j, engine, family)) continue;
                registry->origins[j].engine = *engine;
                shared = true;
            }
            if (shared || found != known) continue;
            if (!found) own = register_binding(registry, engine->ip, family, engine->port);
            if (own == MAX_SERVICES) continue;
            registry->origins[own].engine = *engine;
            registry->bindings[own].on_link = engine->on_link;
        }
    }
    for (size_t i = 0; i < registry->count; ++i) {
        if (registry->origins[i].engine.pid) attach_runners(&registry->origins[i], candidates, count);
    }
}
