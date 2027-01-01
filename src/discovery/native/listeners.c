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

void set_retirement(struct service_cache *service, bool retired) {
    service->retired = retired;
    if (retired) {
        service->fresh_generation = true;
        service->rotated = true;
    }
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
    if (service->retired) return;
    target->due = 0;
    if (target->retired || target->observed || !service->saved) return;
    memcpy(target->data, service->data, service->saved);
    target->saved = service->saved;
    target->observed = true;
    if (target->fresh_generation) target->rotated = true;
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
        if (service->observed && !service->retired) {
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
    service->retired = service->fresh_generation = false;
    service->rotated = reused;
    service->kind = LISTENER_UNKNOWN;
    listeners->v4.specific[i] = listeners->v6.specific[i] = false;
    listeners->v4.wildcard[i] = listeners->v6.wildcard[i] = 0;
    registry->bindings[i] = next;
    registry->origins[i] = (struct service_origin){0};
    return i;
}

static bool shares_listener(const struct service_registry *registry, size_t index, const struct publication *address) {
    const struct binding *binding = &registry->bindings[index];
    const struct listener_state *listeners = &registry->listeners;
    const int family = strchr(address->ip, ':') ? AF_INET6 : AF_INET;
    if (!registry->origins[index].configured || binding->port != address->port) return false;
    if (!strcmp(binding->ip, address->ip)) return true;
    if (!address->wildcard || listeners->v4.specific[index] || listeners->v6.specific[index]) return false;
    enum wildcard_scope scope = wildcard_scope(listeners, index, binding->family);
    if (binding->family == AF_INET) return scope == (family == AF_INET ? WILDCARD_IPV4 : WILDCARD_DUAL);
    return family == AF_INET6 && scope != WILDCARD_NONE;
}

static void attach_engine(struct service_registry *registry, size_t index, const struct candidate *engine) {
    struct service_origin *origin = &registry->origins[index];
    struct binding *binding = &registry->bindings[index];
    const bool same = origin->engine.pid == engine->pid && origin->engine.started == engine->started;
    if (!same || !engine->checks) origin->settled = false;
    if (!same) {
        origin->metrics_sockets = 0;
        registry->listeners.services[index].due = 0;
    }
    if (origin->owner.pid != engine->pid || origin->owner.started != engine->started) origin->sockets = 0;
    origin->owner = *engine;
    origin->container_absent = false;
    origin->engine = *engine;
    binding->metrics_port = engine->on_link ? 0 : engine->metrics_port;
    strcpy(binding->metrics_ip, engine->ip);
}

static void drop_duplicate(struct service_registry *registry, size_t index) {
    struct service_origin *origin = &registry->origins[index];
    if (origin->duplicate) return;
    origin->duplicate = true;
    clear_service(&registry->listeners.services[index]);
}

static bool attach_configured(struct service_registry *registry, const struct candidate *engine, bool *attached) {
    struct publication known[MAX_PUBLICATIONS + 1] = {{.port = engine->port, .wildcard = engine->wildcard}};
    uint16_t chosen = 0;
    strcpy(known[0].ip, engine->ip);
    memcpy(known + 1, engine->others, engine->other_count * sizeof *known);
    for (size_t i = 0; i < registry->count; ++i) {
        bool shared = false;
        for (size_t j = 0; j <= engine->other_count; ++j) shared |= shares_listener(registry, i, &known[j]);
        if (!shared) continue;
        const uint16_t port = registry->bindings[i].port;
        if (!chosen) chosen = port;
        if (port != chosen) {
            drop_duplicate(registry, i);
            attached[i] = true;
            continue;
        }
        registry->origins[i].duplicate = false;
        attach_engine(registry, i, engine);
        attached[i] = true;
    }
    return chosen;
}

bool observe_engine(struct service_origin *origin, uint64_t current, uint64_t metrics, bool on_link) {
    if (!origin->settled || !origin->sockets) {
        if (current || !origin->owner.container) origin->sockets = current;
        origin->settled = true;
    }
    if (!origin->metrics_sockets) origin->metrics_sockets = metrics;
    origin->metrics_ready = origin->engine.metrics_port &&
        (on_link || (metrics && metrics == origin->metrics_sockets));
    return !current || !origin->sockets || current == origin->sockets;
}

static bool matches_binding(const struct binding *binding, bool bridge, const struct candidate *candidate) {
    if (bridge) return binding->port == candidate->port && !strcmp(binding->ip, candidate->ip);
    if (binding->port == candidate->port && (candidate->wildcard || !strcmp(binding->ip, candidate->ip))) return true;
    for (size_t i = 0; i < candidate->other_count; ++i) {
        const struct publication *other = &candidate->others[i];
        if (binding->port == other->port && (other->wildcard || !strcmp(binding->ip, other->ip))) return true;
    }
    return false;
}

static enum service_presence service_presence(const struct service_origin *origin, const struct binding *binding,
                                              size_t i, bool selected, const struct listener_evidence *evidence,
                                              const struct candidate *candidates, size_t count) {
    bool bridge = origin->owner.on_link && !evidence->local[i];
    if (origin->duplicate || evidence->group[i] || (!selected && !bridge)) return SERVICE_UNKNOWN;
    if (evidence->owners[i] == PROCESS_RUNNING) return selected ? SERVICE_PRESENT : SERVICE_UNKNOWN;
    if (!bridge) {
        if (evidence->listeners[i] == SOCKET_UNKNOWN) return SERVICE_UNKNOWN;
        if (evidence->listeners[i] == SOCKET_LISTENING) {
            if (!origin->owner.container || origin->owner.on_link) return SERVICE_PRESENT;
            if (!origin->sockets || !evidence->sockets[i]) return SERVICE_UNKNOWN;
            if (evidence->sockets[i] != origin->sockets) return SERVICE_PRESENT;
        }
    }
    if (origin->owner.pid && evidence->owners[i] != PROCESS_EXITED) return SERVICE_UNKNOWN;
    if (!origin->owner.container) return SERVICE_ABSENT;
    if (evidence->inventory == INVENTORY_CACHED && origin->container_absent) return SERVICE_ABSENCE_CACHED;
    if (evidence->inventory != INVENTORY_FRESH) return SERVICE_UNKNOWN;
    for (size_t j = 0; j < count; ++j) {
        if (matches_binding(binding, origin->owner.on_link, &candidates[j])) return SERVICE_UNKNOWN;
    }
    return SERVICE_ABSENT;
}

void confirm_services(struct service_registry *registry, struct listener_plan *plan,
                      const struct listener_evidence *evidence, const struct candidate *candidates, size_t count) {
    for (size_t i = 0; i < registry->count; ++i) {
        struct service_origin *origin = &registry->origins[i];
        if (origin->duplicate || evidence->group[i]) plan->selected[i] = plan->scrape[i] = false;
        plan->presence[i] = service_presence(origin, &registry->bindings[i], i, plan->selected[i],
                                             evidence, candidates, count);
        origin->container_absent = origin->owner.container &&
            (plan->presence[i] == SERVICE_ABSENT || plan->presence[i] == SERVICE_ABSENCE_CACHED);
    }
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
    bool attached[MAX_SERVICES] = {false};
    for (size_t i = 0; i < registry->count; ++i) {
        struct service_origin *origin = &registry->origins[i];
        if (origin->engine.pid) origin->left = tick;
        origin->runner_count = 0;
        origin->crowded = false;
        registry->bindings[i].on_link = false;
    }
    for (int pass = 0; pass < 2; ++pass) {
        const bool known = pass == 0;
        for (size_t i = 0; i < count; ++i) {
            const struct candidate *engine = &candidates[i];
            const int family = strchr(engine->ip, ':') ? AF_INET6 : AF_INET;
            char endpoint[sizeof registry->bindings->endpoint];
            if (serving_parent(candidates, count, engine)) continue;
            if (known && attach_configured(registry, engine, attached)) continue;
            if (!known) {
                bool taken = false;
                for (size_t j = 0; j < registry->count; ++j) {
                    taken |= attached[j] && registry->origins[j].engine.pid == engine->pid;
                }
                if (taken) continue;
            }
            snprintf(endpoint, sizeof endpoint, family == AF_INET6 ? "[%s]:%u" : "%s:%u", engine->ip, engine->port);
            size_t own = find_binding(registry, endpoint);
            if ((own < registry->count) != known) continue;
            if (!known) own = register_binding(registry, engine->ip, family, engine->port);
            if (own == MAX_SERVICES) continue;
            attach_engine(registry, own, engine);
            registry->bindings[own].on_link = engine->on_link;
            attached[own] = true;
        }
        for (size_t i = 0; known && i < registry->count; ++i) {
            if (attached[i]) continue;
            registry->origins[i].engine = (struct candidate){0};
            registry->origins[i].duplicate = false;
            registry->bindings[i].metrics_port = 0;
        }
    }
    for (size_t i = 0; i < registry->count; ++i) {
        if (registry->origins[i].duplicate) registry->origins[i].engine = (struct candidate){0};
        if (registry->origins[i].engine.pid) attach_runners(&registry->origins[i], candidates, count);
    }
}
