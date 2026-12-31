#include "discovery.h"

#include <errno.h>
#include <ifaddrs.h>
#include <linux/inet_diag.h>
#include <linux/netlink.h>
#include <linux/rtnetlink.h>
#include <linux/sock_diag.h>
#include <net/if.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>

struct connection {
    uint8_t family;
    struct inet_diag_sockid id;
};

static uint16_t coordination[4] = {29501};
static size_t coordination_count = 1;
static char addresses[32][INET6_ADDRSTRLEN];
static size_t address_count;
static char peers[32][128];
static struct connection links[32];
static uint16_t peer_ports[32];
static uint8_t peer_workers[32];
static size_t peer_count;
static struct group_claim claims[16];
static size_t claim_count;
static uint64_t next_inventory, next_scan, next_addresses, scans;
static bool inventory_complete;
static bool group_listener;
static uint64_t group_interval = 60, next_listeners;
static char local_addresses[128][INET6_ADDRSTRLEN];
static size_t local_count;
static int address_changes = -1, diagnostics = -1;

void agent_coordination(uint64_t port) {
    if (port > 0 && port <= 65535) coordination[0] = (uint16_t)port;
}

void request_scan(void) {
    next_scan = 0;
}

uint64_t completed_scans(void) {
    return scans;
}

static bool coordination_port(unsigned port) {
    for (size_t i = 0; i < coordination_count; ++i) {
        if (coordination[i] == port) return true;
    }
    return false;
}

static bool heads_group(unsigned port) {
    if (port == coordination[0]) return true;
    for (size_t i = 0; i < claim_count; ++i) {
        if (claims[i].heads && claims[i].port == port) return true;
    }
    return false;
}

static bool refresh_ports(void) {
    uint16_t before[4];
    size_t previous = coordination_count;
    memcpy(before, coordination, sizeof before);
    claim_count = group_claims(claims, sizeof claims / sizeof *claims);
    coordination_count = 1;
    for (size_t i = 0; i < claim_count && coordination_count < sizeof coordination / sizeof *coordination; ++i) {
        if (!coordination_port(claims[i].port)) coordination[coordination_count++] = claims[i].port;
    }
    return previous != coordination_count || memcmp(before, coordination, coordination_count * sizeof *before);
}

static enum inventory_state inspect_workers(uint64_t deadline, uint64_t tick) {
    enum inventory_state result = INVENTORY_UNKNOWN;
    if (tick >= next_scan && discovery_now() < deadline) {
        inventory_complete = scan_processes(deadline);
        if (inventory_complete) result = INVENTORY_FRESH;
        ++scans;
        next_scan = tick + 4;
        uint8_t confirmed, possible;
        present_workers(&confirmed, &possible);
        const bool changed = refresh_ports();
        const uint64_t interval = claim_count || confirmed & 1U << ENGINE_VLLM ? 4 : confirmed | possible ? 15 : 60;
        if (changed || interval < group_interval) next_inventory = tick + 1;
        group_interval = interval;
    } else if (tick < next_scan && inventory_complete && discovery_now() < deadline) {
        result = INVENTORY_CACHED;
    }
    if (!peer_count) return result;
    uint8_t confirmed, possible;
    present_workers(&confirmed, &possible);
    for (size_t i = 0; i < peer_count; ++i) {
        peer_workers[i] = port_workers(peer_ports[i], claims, claim_count, confirmed, possible);
    }
    return result;
}

static bool registered_address(const char *text) {
    for (size_t i = 0; i < address_count; ++i) {
        if (!strcmp(text, addresses[i])) return true;
    }
    return false;
}

static bool addresses_changed(void) {
    char message[8192];
    bool changed = false;
    if (address_changes < 0) {
        struct sockaddr_nl groups = {
            .nl_family = AF_NETLINK, .nl_groups = RTMGRP_LINK | RTMGRP_IPV4_IFADDR | RTMGRP_IPV6_IFADDR
        };
        address_changes = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC | SOCK_NONBLOCK, NETLINK_ROUTE);
        if (address_changes < 0) return true;
        if (bind(address_changes, (struct sockaddr *)&groups, sizeof groups)) {
            close(address_changes);
            address_changes = -1;
        }
        return true;
    }
    for (;;) {
        ssize_t bytes = recv(address_changes, message, sizeof message, MSG_DONTWAIT);
        if (bytes < 0 && errno != ENOBUFS) return changed;
        changed = true;
    }
}

static void refresh_addresses(uint64_t tick) {
    struct ifaddrs *list;
    if (!addresses_changed() && tick < next_addresses) return;
    next_addresses = tick + 1;
    address_count = local_count = 0;
    if (getifaddrs(&list) != 0) return;
    next_addresses = tick + 60;
    for (struct ifaddrs *it = list; it; it = it->ifa_next) {
        if (!it->ifa_addr || !(it->ifa_flags & IFF_UP)) continue;
        int family = it->ifa_addr->sa_family;
        const void *address;
        if (family == AF_INET) address = &((struct sockaddr_in *)it->ifa_addr)->sin_addr;
        else if (family == AF_INET6) address = &((struct sockaddr_in6 *)it->ifa_addr)->sin6_addr;
        else continue;
        char ip[INET6_ADDRSTRLEN];
        if (!inet_ntop(family, address, ip, sizeof ip)) continue;
        const bool linked = family == AF_INET6 && IN6_IS_ADDR_LINKLOCAL((const struct in6_addr *)address);
        if (!linked && local_count < sizeof local_addresses / sizeof *local_addresses) {
            strcpy(local_addresses[local_count++], ip);
        }
        if (it->ifa_flags & IFF_LOOPBACK || address_count == 32 || registered_address(ip)) continue;
        strcpy(addresses[address_count++], ip);
    }
    freeifaddrs(list);
}

static void match_addresses(const struct binding *bindings, size_t count, bool *local) {
    for (size_t i = 0; i < count; ++i) {
        if (heads_group(bindings[i].port)) continue;
        local[i] = bindings[i].on_link;
        for (size_t j = 0; !local[i] && j < local_count; ++j) local[i] = !strcmp(bindings[i].ip, local_addresses[j]);
    }
}

struct inspection {
    const struct binding *bindings;
    size_t count;
    uint64_t deadline;
    struct listener_evidence evidence;
};

static uint32_t sequence;

static bool ipv6_dual_stack(const struct nlmsghdr *msg) {
    size_t offset = NLMSG_ALIGN(NLMSG_LENGTH(sizeof(struct inet_diag_msg)));
    if (msg->nlmsg_len < offset) return false;
    const unsigned char *cursor = (const unsigned char *)msg + offset;
    size_t remaining = msg->nlmsg_len - offset;
    while (remaining >= sizeof(struct rtattr)) {
        struct rtattr attr;
        memcpy(&attr, cursor, sizeof attr);
        if (attr.rta_len < sizeof(struct rtattr) || attr.rta_len > remaining) break;
        if (attr.rta_type == INET_DIAG_SKV6ONLY && attr.rta_len == RTA_LENGTH(1)) {
            return cursor[RTA_LENGTH(0)] == 0;
        }
        size_t step = RTA_ALIGN(attr.rta_len);
        if (step > remaining) break;
        cursor += step;
        remaining -= step;
    }
    return false;
}

static bool ip_address(const void *raw, int family, char *out) {
    struct in6_addr v6;
    if (family == AF_INET6) {
        memcpy(&v6, raw, sizeof v6);
        if (IN6_IS_ADDR_V4MAPPED(&v6)) {
            return inet_ntop(AF_INET, v6.s6_addr + 12, out, INET6_ADDRSTRLEN) != NULL;
        }
    }
    return inet_ntop(family, raw, out, INET6_ADDRSTRLEN) != NULL;
}

static uint64_t socket_identity(const struct inet_diag_msg *row) {
    uint64_t value = (uint64_t)row->id.idiag_cookie[1] << 32 | row->id.idiag_cookie[0];
    value = (value ^ value >> 30) * 0xbf58476d1ce4e5b9;
    value = (value ^ value >> 27) * 0x94d049bb133111eb;
    return value ^ value >> 31;
}

static void observe_socket(struct inspection *scan, const struct nlmsghdr *msg,
                           const struct inet_diag_msg *row) {
    int family = row->idiag_family;
    if (family != AF_INET && family != AF_INET6) return;
    unsigned a = ntohs(row->id.idiag_sport), b = ntohs(row->id.idiag_dport);
    if (row->idiag_state == TCP_LISTEN) {
        group_listener |= coordination_port(a);
        struct listener_scan *listeners = family == AF_INET ? &scan->evidence.v4 : &scan->evidence.v6;
        const uint32_t zero[4] = {0};
        size_t bytes = family == AF_INET ? 4 : 16;
        if (!memcmp(row->id.idiag_src, zero, bytes)) {
            uint8_t bit = family == AF_INET ? WILDCARD_IPV4 :
                (ipv6_dual_stack(msg) ? WILDCARD_DUAL : WILDCARD_IPV6);
            for (size_t i = 0; i < scan->count; ++i) {
                if (scan->bindings[i].port != a || scan->bindings[i].on_link) continue;
                listeners->wildcard[i] |= bit;
            }
        } else {
            char ip[INET6_ADDRSTRLEN];
            int match_family = family;
            if (family == AF_INET6) {
                struct in6_addr v6;
                memcpy(&v6, row->id.idiag_src, sizeof v6);
                if (IN6_IS_ADDR_V4MAPPED(&v6)) match_family = AF_INET;
            }
            if (ip_address(row->id.idiag_src, family, ip)) {
                for (size_t i = 0; i < scan->count; ++i) {
                    const struct binding *entry = &scan->bindings[i];
                    if (entry->family == match_family && entry->port == a && !strcmp(entry->ip, ip)) {
                        listeners->specific[i] = true;
                    }
                }
            }
        }
        return;
    }
    char local[INET6_ADDRSTRLEN], remote[INET6_ADDRSTRLEN];
    if (row->idiag_state != TCP_ESTABLISHED || (!coordination_port(a) && !coordination_port(b)) ||
        peer_count == 32 || !ip_address(row->id.idiag_src, family, local) ||
        !registered_address(local) || !ip_address(row->id.idiag_dst, family, remote) ||
        registered_address(remote) || !strncmp(remote, "127.", 4) || !strcmp(remote, "::1")) return;
    links[peer_count] = (struct connection){family, row->id};
    peer_ports[peer_count] = (uint16_t)(coordination_port(a) ? a : b);
    snprintf(peers[peer_count++], sizeof peers[0], "%s %u %s %u", local, a, remote, b);
}

static size_t port_bytecode(unsigned char *out, const uint16_t *ports, size_t nports, bool either_end) {
    size_t conditions = either_end ? nports * 2 : nports;
    if (!conditions) return 0;
    size_t total = (conditions - 1) * 12 + 8;
    for (size_t i = 0; i < conditions; ++i) {
        size_t offset = i * 12;
        struct inet_diag_bc_op ops[3] = {
            {.code = i < nports ? INET_DIAG_BC_S_EQ : INET_DIAG_BC_D_EQ, .yes = 8, .no = 12},
            {.code = 0, .yes = 0, .no = ports[i % nports]},
            {.code = INET_DIAG_BC_JMP, .yes = 4, .no = (unsigned short)(total - offset - 8)}
        };
        memcpy(out + offset, ops, i + 1 < conditions ? sizeof ops : 2 * sizeof *ops);
    }
    return total;
}

static void reopen_diagnostics(void) {
    if (diagnostics >= 0) close(diagnostics);
    diagnostics = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_SOCK_DIAG);
}

static bool sockets(struct inspection *scan, int family, uint32_t states,
                    const struct connection *known, const unsigned char *bc, size_t bc_len) {
    if (diagnostics < 0 || discovery_now() >= scan->deadline) return false;
    uint32_t seq = ++sequence;
    _Alignas(struct nlmsghdr) unsigned char packet[256] = {0};
    struct inet_diag_req_v2 filter = {
        .sdiag_family = (uint8_t)family,
        .sdiag_protocol = IPPROTO_TCP,
        .idiag_states = states
    };
    if (known) filter.id = known->id;
    size_t msg_len = NLMSG_LENGTH(sizeof filter);
    memcpy(packet + NLMSG_LENGTH(0), &filter, sizeof filter);
    if (!known && bc && bc_len) {
        size_t attr_offset = NLMSG_ALIGN(msg_len);
        size_t attr_space = RTA_SPACE(bc_len);
        if (attr_offset + attr_space > sizeof packet) return false;
        struct rtattr rta = {
            .rta_len = (unsigned short)RTA_LENGTH(bc_len),
            .rta_type = INET_DIAG_REQ_BYTECODE
        };
        memcpy(packet + attr_offset, &rta, sizeof rta);
        memcpy(packet + attr_offset + RTA_LENGTH(0), bc, bc_len);
        msg_len = attr_offset + attr_space;
    }
    struct nlmsghdr header = {
        .nlmsg_len = (uint32_t)msg_len,
        .nlmsg_type = SOCK_DIAG_BY_FAMILY,
        .nlmsg_flags = known ? NLM_F_REQUEST : NLM_F_REQUEST | NLM_F_DUMP,
        .nlmsg_seq = seq
    };
    memcpy(packet, &header, sizeof header);
    if (send(diagnostics, packet, msg_len, MSG_DONTWAIT) != (ssize_t)msg_len) return false;
    struct pollfd read_fd = {.fd = diagnostics, .events = POLLIN};
    _Alignas(struct nlmsghdr) unsigned char page[32768];
    size_t seen = 0;
    for (;;) {
        uint64_t now = discovery_now();
        if (now >= scan->deadline || poll(&read_fd, 1, (int)((scan->deadline - now) / 1000000)) <= 0) return false;
        int bytes = recv(diagnostics, page, sizeof page, MSG_DONTWAIT | MSG_TRUNC);
        if (bytes <= 0 || bytes > (int)sizeof page) return false;
        unsigned remaining = (unsigned)bytes;
        for (struct nlmsghdr *msg = (struct nlmsghdr *)page; NLMSG_OK(msg, remaining);
             msg = NLMSG_NEXT(msg, remaining)) {
            if (msg->nlmsg_seq != seq || (msg->nlmsg_flags & NLM_F_DUMP_INTR)) return false;
            if (msg->nlmsg_type == NLMSG_DONE) {
                int status = 0;
                if (msg->nlmsg_len >= NLMSG_LENGTH(sizeof status)) memcpy(&status, NLMSG_DATA(msg), sizeof status);
                return !known && status == 0;
            }
            if (msg->nlmsg_type != SOCK_DIAG_BY_FAMILY ||
                msg->nlmsg_len < NLMSG_LENGTH(sizeof(struct inet_diag_msg)) || ++seen > 8192) return false;
            const struct inet_diag_msg *row = NLMSG_DATA(msg);
            if (known && (row->idiag_family != family || row->idiag_state != TCP_ESTABLISHED ||
                          memcmp(&row->id, &filter.id, sizeof row->id))) return false;
            size_t before = peer_count;
            observe_socket(scan, msg, row);
            if (known) return peer_count == before + 1;
        }
        if (remaining) return false;
    }
}

enum socket_state listener_reply(const struct nlmsghdr *request, const struct nlmsghdr *reply,
                                 size_t bytes, uint64_t *identity) {
    if (!NLMSG_OK(reply, bytes) || reply->nlmsg_len != bytes || reply->nlmsg_seq != request->nlmsg_seq ||
        reply->nlmsg_flags & (NLM_F_DUMP_INTR | NLM_F_MULTI)) return SOCKET_UNKNOWN;
    if (reply->nlmsg_type == NLMSG_ERROR) {
        const struct nlmsgerr *error = NLMSG_DATA(reply);
        if (bytes != NLMSG_LENGTH(sizeof error->error + request->nlmsg_len) || error->error != -ENOENT ||
            memcmp(&error->msg, request, request->nlmsg_len)) return SOCKET_UNKNOWN;
        return SOCKET_EMPTY;
    }
    const struct inet_diag_req_v2 *filter = NLMSG_DATA(request);
    const struct inet_diag_msg *row = NLMSG_DATA(reply);
    if (reply->nlmsg_type != SOCK_DIAG_BY_FAMILY || bytes < NLMSG_LENGTH(sizeof *row) ||
        row->idiag_state != TCP_LISTEN || row->id.idiag_sport != filter->id.idiag_sport ||
        (row->idiag_family != filter->sdiag_family &&
         !(row->idiag_family == AF_INET6 && filter->sdiag_family == AF_INET))) return SOCKET_UNKNOWN;
    if (row->id.idiag_cookie[0] != INET_DIAG_NOCOOKIE || row->id.idiag_cookie[1] != INET_DIAG_NOCOOKIE) {
        *identity = socket_identity(row);
    }
    return SOCKET_LISTENING;
}

static enum socket_state answering_socket(const char *ip, int family, uint16_t port, uint64_t until,
                                          uint64_t *identity) {
    struct { struct nlmsghdr header; struct inet_diag_req_v2 filter; } request = {
        .header = {.nlmsg_len = sizeof request, .nlmsg_type = SOCK_DIAG_BY_FAMILY,
                   .nlmsg_flags = NLM_F_REQUEST, .nlmsg_seq = ++sequence},
        .filter = {.sdiag_family = (uint8_t)family, .sdiag_protocol = IPPROTO_TCP, .idiag_states = 1U << TCP_LISTEN,
                   .id = {.idiag_sport = htons(port),
                          .idiag_cookie = {INET_DIAG_NOCOOKIE, INET_DIAG_NOCOOKIE}}}
    };
    _Alignas(struct nlmsghdr) unsigned char page[1024];
    const struct nlmsghdr *reply = (const struct nlmsghdr *)page;
    if (discovery_now() >= until || inet_pton(family, ip, request.filter.id.idiag_src) != 1 ||
        send(diagnostics, &request, sizeof request, MSG_DONTWAIT) != sizeof request) return SOCKET_UNKNOWN;
    struct pollfd read_fd = {.fd = diagnostics, .events = POLLIN};
    uint64_t now = discovery_now();
    if (now >= until || poll(&read_fd, 1, (int)((until - now) / 1000000)) <= 0) return SOCKET_UNKNOWN;
    struct sockaddr_nl sender;
    socklen_t address_size = sizeof sender;
    ssize_t bytes = recvfrom(diagnostics, page, sizeof page, MSG_DONTWAIT | MSG_TRUNC,
                             (struct sockaddr *)&sender, &address_size);
    if (bytes < 0 || (size_t)bytes > sizeof page || address_size != sizeof sender || sender.nl_pid ||
        sender.nl_family != AF_NETLINK || discovery_now() >= until) return SOCKET_UNKNOWN;
    return listener_reply(&request.header, reply, (size_t)bytes, identity);
}

static void identify_listeners(struct inspection *scan) {
    for (size_t i = 0; i < scan->count; ++i) {
        const struct binding *binding = &scan->bindings[i];
        if (!scan->evidence.local[i] || binding->on_link) continue;
        const int family = strchr(binding->metrics_ip, ':') ? AF_INET6 : AF_INET;
        scan->evidence.listeners[i] = answering_socket(binding->ip, binding->family, binding->port,
                                                       scan->deadline, &scan->evidence.sockets[i]);
        if (scan->evidence.listeners[i] != SOCKET_UNKNOWN &&
            (!binding->metrics_port || answering_socket(binding->metrics_ip, family, binding->metrics_port,
                scan->deadline, &scan->evidence.metrics_sockets[i]) != SOCKET_UNKNOWN)) continue;
        reopen_diagnostics();
        return;
    }
}

static bool shared_port(const struct inspection *scan) {
    for (size_t i = 0; i < scan->count; ++i) {
        for (size_t j = 0; j < i; ++j) {
            if (scan->bindings[i].port == scan->bindings[j].port) return true;
        }
    }
    return false;
}

static bool check_listeners(struct inspection *scan, bool shared) {
    uint16_t ports[MAX_SERVICES + sizeof coordination / sizeof *coordination];
    unsigned char bc[sizeof ports / sizeof *ports * 12];
    size_t nports = coordination_count;
    memcpy(ports, coordination, sizeof coordination);
    for (size_t i = 0; shared && i < scan->count; ++i) {
        bool exists = false;
        for (size_t j = 0; j < nports; ++j) exists |= ports[j] == scan->bindings[i].port;
        if (!exists) ports[nports++] = scan->bindings[i].port;
    }
    size_t bc_len = port_bytecode(bc, ports, nports, false);
    group_listener = false;
    scan->evidence.attempted = shared && diagnostics >= 0;
    scan->evidence.v4.complete = sockets(scan, AF_INET, 1U << TCP_LISTEN, NULL, bc, bc_len);
    if (!scan->evidence.v4.complete) reopen_diagnostics();
    scan->evidence.v6.complete = sockets(scan, AF_INET6, 1U << TCP_LISTEN, NULL, bc, bc_len);
    if (!scan->evidence.v6.complete) reopen_diagnostics();
    return scan->evidence.v4.complete && scan->evidence.v6.complete;
}

static bool check_peers(struct inspection *scan, size_t previous, bool refresh) {
    if (refresh) {
        unsigned char bc[sizeof coordination / sizeof *coordination * 24];
        size_t bc_len = port_bytecode(bc, coordination, coordination_count, true);
        bool v4_ok = sockets(scan, AF_INET, 1U << TCP_ESTABLISHED, NULL, bc, bc_len);
        if (!v4_ok) reopen_diagnostics();
        bool v6_ok = sockets(scan, AF_INET6, 1U << TCP_ESTABLISHED, NULL, bc, bc_len);
        return v4_ok && v6_ok;
    }
    for (size_t i = 0; i < previous; ++i) {
        if (!sockets(scan, links[i].family, 1U << TCP_ESTABLISHED, &links[i], NULL, 0)) return false;
    }
    return true;
}

static void inspect_sockets(struct inspection *scan, uint64_t tick) {
    const bool shared = shared_port(scan);
    const size_t previous = peer_count;
    bool complete = true;
    if (diagnostics < 0) reopen_diagnostics();
    identify_listeners(scan);
    if (shared || (!peer_count && tick >= next_listeners)) {
        const bool before = group_listener;
        complete = check_listeners(scan, shared) || !shared;
        next_listeners = tick + 4;
        if (group_listener && !before) next_inventory = tick;
    }
    const bool refresh = tick >= next_inventory;
    peer_count = 0;
    complete = check_peers(scan, previous, refresh) && complete;
    if (!complete) {
        reopen_diagnostics();
        peer_count = 0;
        next_inventory = tick + 1;
    } else if (refresh) {
        next_inventory = tick + (peer_count ? 15 : group_listener ? 4 : group_interval);
    }
}

struct listener_evidence inspect_links(const struct binding *bindings, size_t count,
                                       uint64_t deadline, uint64_t tick) {
    uint64_t until = discovery_now() + 40000000;
    if (until > deadline) until = deadline;
    struct inspection scan = {.bindings = bindings, .count = count, .deadline = until};
    refresh_addresses(tick);
    match_addresses(bindings, count, scan.evidence.local);
    inspect_sockets(&scan, tick);
    scan.evidence.inventory = inspect_workers(until, tick);
    for (size_t i = 0; i < count; ++i) scan.evidence.group[i] = heads_group(bindings[i].port);
    return scan.evidence;
}

static bool append_row(char *out, size_t capacity, size_t *size, const char *text, const char *worker, const char *kind) {
    int n = snprintf(out + *size, capacity - *size, "%s%s%s\n", text, worker, kind);
    if (n < 0 || (size_t)n >= capacity - *size) return false;
    *size += (size_t)n;
    return true;
}

uint64_t agent_peer_data(char *out, size_t capacity) {
    size_t size = 0, spare = sizeof peers / sizeof *peers - peer_count;
    for (size_t i = 0; i < address_count; ++i) {
        if (!append_row(out, capacity, &size, addresses[i], "", "")) return 0;
    }
    for (size_t i = 0; i < peer_count; ++i) {
        unsigned workers = peer_workers[i];
        if (!workers && !append_row(out, capacity, &size, peers[i], " 0", "")) return 0;
        for (bool first = true; workers && (first || spare); workers &= workers - 1, first = false) {
            const char *kind = engine_kind_name((enum engine_kind)__builtin_ctz(workers));
            if (!append_row(out, capacity, &size, peers[i], " 1 ", kind)) return 0;
            if (!first) --spare;
        }
    }
    return size;
}
