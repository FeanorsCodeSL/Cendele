#include "discovery.h"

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
static uint64_t next_inventory, next_scan;

void agent_coordination(uint64_t port) {
    if (port > 0 && port <= 65535) coordination[0] = (uint16_t)port;
}

static bool coordination_port(unsigned port) {
    for (size_t i = 0; i < coordination_count; ++i) {
        if (coordination[i] == port) return true;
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

static void inspect_workers(uint64_t deadline, uint64_t tick) {
    if (tick >= next_scan && discovery_now() < deadline) {
        scan_processes(deadline);
        next_scan = tick + 4;
        if (refresh_ports()) next_inventory = tick + 1;
    }
    if (!peer_count) return;
    uint8_t confirmed, possible;
    present_workers(&confirmed, &possible);
    for (size_t i = 0; i < peer_count; ++i) {
        peer_workers[i] = port_workers(peer_ports[i], claims, claim_count, confirmed, possible);
    }
}

static bool registered_address(const char *text) {
    for (size_t i = 0; i < address_count; ++i) {
        if (!strcmp(text, addresses[i])) return true;
    }
    return false;
}

static void interface_addresses(const struct binding *bindings, size_t count, bool *local) {
    struct ifaddrs *list;
    address_count = 0;
    if (getifaddrs(&list) != 0) return;
    for (struct ifaddrs *it = list; it; it = it->ifa_next) {
        if (!it->ifa_addr || !(it->ifa_flags & IFF_UP)) continue;
        int family = it->ifa_addr->sa_family;
        const void *address;
        if (family == AF_INET) address = &((struct sockaddr_in *)it->ifa_addr)->sin_addr;
        else if (family == AF_INET6) address = &((struct sockaddr_in6 *)it->ifa_addr)->sin6_addr;
        else continue;
        char ip[INET6_ADDRSTRLEN];
        if (!inet_ntop(family, address, ip, sizeof ip)) continue;
        for (size_t i = 0; i < count; ++i) {
            if (!coordination_port(bindings[i].port) && !strcmp(bindings[i].ip, ip)) local[i] = true;
        }
        if (it->ifa_flags & IFF_LOOPBACK || address_count == 32 || registered_address(ip)) continue;
        strcpy(addresses[address_count++], ip);
    }
    freeifaddrs(list);
}

struct inspection {
    int fd;
    uint32_t seq;
    const struct binding *bindings;
    size_t count;
    uint64_t deadline;
    struct listener_evidence evidence;
};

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

static void observe_socket(struct inspection *scan, const struct nlmsghdr *msg,
                           const struct inet_diag_msg *row) {
    int family = row->idiag_family;
    if (family != AF_INET && family != AF_INET6) return;
    unsigned a = ntohs(row->id.idiag_sport), b = ntohs(row->id.idiag_dport);
    if (row->idiag_state == TCP_LISTEN) {
        struct listener_scan *listeners = family == AF_INET ? &scan->evidence.v4 : &scan->evidence.v6;
        const uint32_t zero[4] = {0};
        size_t bytes = family == AF_INET ? 4 : 16;
        if (!memcmp(row->id.idiag_src, zero, bytes)) {
            uint8_t bit = family == AF_INET ? WILDCARD_IPV4 :
                (ipv6_dual_stack(msg) ? WILDCARD_DUAL : WILDCARD_IPV6);
            for (size_t i = 0; i < scan->count; ++i) {
                if (scan->bindings[i].port == a) listeners->wildcard[i] |= bit;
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

static void reopen_netlink(struct inspection *scan) {
    if (scan->fd >= 0) close(scan->fd);
    scan->fd = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_SOCK_DIAG);
}

static bool sockets(struct inspection *scan, int family, uint32_t states,
                    const struct connection *known, const unsigned char *bc, size_t bc_len) {
    if (scan->fd < 0 || discovery_now() >= scan->deadline) return false;
    uint32_t seq = ++scan->seq;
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
    if (send(scan->fd, packet, msg_len, MSG_DONTWAIT) != (ssize_t)msg_len) return false;
    struct pollfd read_fd = {.fd = scan->fd, .events = POLLIN};
    _Alignas(struct nlmsghdr) unsigned char page[32768];
    size_t seen = 0;
    for (;;) {
        uint64_t now = discovery_now();
        if (now >= scan->deadline || poll(&read_fd, 1, (int)((scan->deadline - now) / 1000000)) <= 0) return false;
        int bytes = recv(scan->fd, page, sizeof page, MSG_DONTWAIT | MSG_TRUNC);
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

static bool check_links(struct inspection *scan, size_t previous, bool refresh) {
    bool complete = true;
    if (scan->count > 1) {
        uint16_t ports[MAX_SERVICES];
        size_t nports = 0;
        for (size_t i = 0; i < scan->count; ++i) {
            bool exists = false;
            for (size_t j = 0; j < nports; ++j) {
                if (ports[j] == scan->bindings[i].port) { exists = true; break; }
            }
            if (!exists) ports[nports++] = scan->bindings[i].port;
        }
        unsigned char bc[MAX_SERVICES * 12];
        size_t bc_len = port_bytecode(bc, ports, nports, false);
        scan->evidence.attempted = true;
        scan->evidence.v4.complete = sockets(scan, AF_INET, 1U << TCP_LISTEN, NULL, bc, bc_len);
        if (!scan->evidence.v4.complete) reopen_netlink(scan);
        scan->evidence.v6.complete = sockets(scan, AF_INET6, 1U << TCP_LISTEN, NULL, bc, bc_len);
        if (!scan->evidence.v6.complete) reopen_netlink(scan);
        complete = scan->evidence.v4.complete && scan->evidence.v6.complete;
    }
    if (refresh) {
        unsigned char bc[sizeof coordination / sizeof *coordination * 24];
        size_t bc_len = port_bytecode(bc, coordination, coordination_count, true);
        bool v4_ok = sockets(scan, AF_INET, 1U << TCP_ESTABLISHED, NULL, bc, bc_len);
        if (!v4_ok) reopen_netlink(scan);
        bool v6_ok = sockets(scan, AF_INET6, 1U << TCP_ESTABLISHED, NULL, bc, bc_len);
        if (!v4_ok || !v6_ok) return false;
    } else {
        for (size_t i = 0; i < previous; ++i) {
            if (!sockets(scan, links[i].family, 1U << TCP_ESTABLISHED, &links[i], NULL, 0)) return false;
        }
    }
    return complete;
}

static void inspect_sockets(struct inspection *scan, uint64_t tick) {
    bool refresh = tick >= next_inventory;
    if (!refresh && !peer_count && scan->count <= 1) return;
    size_t previous = peer_count;
    peer_count = 0;
    scan->fd = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_SOCK_DIAG);
    bool complete = scan->fd >= 0 && check_links(scan, previous, refresh);
    if (scan->fd >= 0) close(scan->fd);
    if (!complete) {
        peer_count = 0;
        next_inventory = tick + 1;
    } else if (refresh) {
        next_inventory = tick + (peer_count ? 15 : 4);
    }
}

struct listener_evidence inspect_links(const struct binding *bindings, size_t count,
                                       uint64_t deadline, uint64_t tick) {
    uint64_t until = discovery_now() + 40000000;
    if (until > deadline) until = deadline;
    struct inspection scan = {.bindings = bindings, .count = count, .deadline = until};
    interface_addresses(bindings, count, scan.evidence.local);
    inspect_sockets(&scan, tick);
    inspect_workers(until, tick);
    return scan.evidence;
}

uint64_t agent_peer_data(char *out, size_t capacity) {
    size_t size = 0;
    for (size_t i = 0; i < address_count + peer_count; ++i) {
        int n;
        if (i < address_count) n = snprintf(out + size, capacity - size, "%s\n", addresses[i]);
        else {
            uint8_t workers = peer_workers[i - address_count];
            bool single = workers && !(workers & (workers - 1));
            n = snprintf(out + size, capacity - size, "%s %d%s%s\n", peers[i - address_count], workers != 0,
                         single ? " " : "", single ? engine_kind_name((enum engine_kind)__builtin_ctz(workers)) : "");
        }
        if (n < 0 || (size_t)n >= capacity - size) return 0;
        size += (size_t)n;
    }
    return size;
}
