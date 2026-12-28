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
    bool local;
    bool duplicate;
    bool specific;
    bool wildcard;
    bool wildcard_known;
    uint8_t duplicate_of;
    uint8_t handoff_to;
};

uint64_t discovery_now(void);
void inspect_links(struct binding *bindings, size_t count, uint64_t deadline, uint64_t tick);
