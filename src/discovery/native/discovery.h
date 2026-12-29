#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <arpa/inet.h>

#define MAX_SERVICES 8

struct binding {
    char ip[INET6_ADDRSTRLEN];
    char endpoint[INET6_ADDRSTRLEN + 8];
    uint16_t port;
    int family;
};

enum wildcard_scope {
    WILDCARD_NONE = 0,
    WILDCARD_IPV4 = 1,
    WILDCARD_IPV6 = 2,
    WILDCARD_DUAL = 4
};

struct listener_scan {
    bool complete;
    bool specific[MAX_SERVICES];
    uint8_t wildcard[MAX_SERVICES];
};

struct listener_evidence {
    bool local[MAX_SERVICES];
    bool attempted;
    struct listener_scan v4, v6;
};

enum listener_kind {
    LISTENER_UNKNOWN,
    LISTENER_SPECIFIC,
    LISTENER_WILDCARD
};

struct service_cache {
    uint64_t due;
    char data[8192];
    size_t saved;
    bool was_local;
    bool observed;
    bool rotated;
    enum listener_kind kind;
};

struct listener_state {
    struct listener_scan v4, v6;
    struct service_cache services[MAX_SERVICES];
};

struct listener_plan {
    enum listener_kind kind[MAX_SERVICES];
    bool selected[MAX_SERVICES];
    bool scrape[MAX_SERVICES];
};

uint64_t discovery_now(void);
struct listener_evidence inspect_links(const struct binding *bindings, size_t count,
                                       uint64_t deadline, uint64_t tick);
struct listener_plan select_listeners(struct listener_state *state, const struct binding *bindings,
                                      size_t count, const struct listener_evidence *evidence, uint64_t tick);
