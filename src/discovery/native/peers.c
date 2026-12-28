#include "discovery.h"

#include <ctype.h>
#include <dirent.h>
#include <fcntl.h>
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

static uint16_t coordination = 29501;
static char addresses[32][INET6_ADDRSTRLEN];
static size_t address_count;
static char peers[32][128];
static struct connection links[32];
static size_t peer_count;
static bool worker;
static uint64_t next_inventory;
static bool cached_v4_valid;
static bool cached_v4_specific[MAX_SERVICES];
static uint8_t cached_v4_wildcard[MAX_SERVICES];
static bool cached_v6_valid;
static bool cached_v6_specific[MAX_SERVICES];
static uint8_t cached_v6_wildcard[MAX_SERVICES];

void agent_coordination(uint64_t port) {
    if (port > 0 && port <= 65535) coordination = port;
}

static bool worker_name(const char *path) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    char name[16];
    ssize_t n = read(fd, name, sizeof name);
    close(fd);
    return (n >= 12 && !strncasecmp(name, "vllm::worker", 12)) ||
           (n >= 11 && !strncasecmp(name, "vllm-worker", 11));
}

static bool worker_present(uint64_t deadline, uint64_t tick) {
    static char path[40];
    static uint64_t retry;
    if (discovery_now() >= deadline || tick < retry) return false;
    if (*path && worker_name(path)) return true;
    DIR *proc = opendir("/proc");
    if (!proc) return false;
    bool found = false;
    struct dirent *entry;
    size_t visited = 0;
    while ((entry = readdir(proc)) && visited < 4096 && discovery_now() < deadline) {
        const char *pid = entry->d_name;
        if (!isdigit((unsigned char)pid[0]) || strlen(pid) > 10) continue;
        ++visited;
        snprintf(path, sizeof path, "/proc/%.10s/comm", pid);
        found = worker_name(path);
        if (found) break;
    }
    closedir(proc);
    if (!found) {
        *path = 0;
        retry = tick + 4;
    }
    return found;
}

static bool registered_address(const char *text) {
    for (size_t i = 0; i < address_count; ++i) {
        if (!strcmp(text, addresses[i])) return true;
    }
    return false;
}

static void interface_addresses(struct binding *bindings, size_t count) {
    struct ifaddrs *list;
    address_count = 0;
    for (size_t i = 0; i < count; ++i) {
        bindings[i].local = false;
        bindings[i].duplicate = false;
        bindings[i].specific = false;
        bindings[i].wildcard = false;
        bindings[i].wildcard_known = false;
        bindings[i].duplicate_of = MAX_SERVICES;
        bindings[i].handoff_to = MAX_SERVICES;
    }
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
            if (bindings[i].port != coordination && !strcmp(bindings[i].ip, ip)) bindings[i].local = true;
        }
        if (it->ifa_flags & IFF_LOOPBACK || address_count == 32 || registered_address(ip)) continue;
        strcpy(addresses[address_count++], ip);
    }
    freeifaddrs(list);
}

struct inspection {
    int fd;
    uint32_t seq;
    struct binding *bindings;
    size_t count;
    uint64_t deadline;
    bool specific_v4[MAX_SERVICES];
    bool specific_v6[MAX_SERVICES];
    uint8_t wildcard_v4[MAX_SERVICES];
    uint8_t wildcard_v6[MAX_SERVICES];
    bool specific[MAX_SERVICES];
    uint8_t wildcard[MAX_SERVICES];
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

static bool same_wildcard(const struct binding *a, const struct binding *b,
                          uint8_t flags, bool v4_ok, bool v6_ok) {
    if (a->port != b->port) return false;
    bool dual = v4_ok && v6_ok && flags == 4;
    bool same_v4 = ((v4_ok && (flags & 1) != 0) || (v4_ok && v6_ok && (flags & 4) != 0)) &&
        a->family == AF_INET && b->family == AF_INET;
    bool same_v6 = v6_ok && (flags & 6) != 0 &&
        a->family == AF_INET6 && b->family == AF_INET6;
    return dual || same_v4 || same_v6;
}

static void apply_wildcards(const struct inspection *scan, bool v4_ok, bool v6_ok) {
    for (size_t i = 0; i < scan->count; ++i) {
        struct binding *a = &scan->bindings[i];
        uint8_t flags = scan->wildcard[i];
        if (scan->specific[i]) {
            a->specific = true;
            a->wildcard = false;
            a->wildcard_known = true;
            continue;
        }
        if (a->family == AF_INET6) {
            a->wildcard_known = v6_ok;
            a->wildcard = v6_ok && (flags & 6) != 0;
        } else if (v4_ok && (flags & 1) != 0) {
            a->wildcard_known = true;
            a->wildcard = true;
        } else if (v4_ok && v6_ok) {
            a->wildcard_known = true;
            a->wildcard = (flags & 4) != 0;
        } else {
            a->wildcard_known = false;
            a->wildcard = false;
        }
        if (!flags || !a->local) continue;
        for (size_t j = 0; j < i; ++j) {
            struct binding *prev = &scan->bindings[j];
            if (!prev->local || scan->specific[j]) continue;
            if (same_wildcard(a, prev, flags, v4_ok, v6_ok)) {
                a->duplicate = true;
                a->duplicate_of = (uint8_t)j;
                break;
            }
        }
    }
    for (size_t i = 0; i < scan->count; ++i) {
        struct binding *a = &scan->bindings[i];
        uint8_t flags = scan->wildcard[i];
        if (!flags) continue;
        if (!a->local && !scan->specific[i]) {
            for (size_t j = 0; j < scan->count; ++j) {
                struct binding *rep = &scan->bindings[j];
                if (!rep->local || rep->duplicate || scan->specific[j]) continue;
                if (same_wildcard(a, rep, flags, v4_ok, v6_ok)) {
                    a->duplicate = true;
                    a->duplicate_of = (uint8_t)j;
                    break;
                }
            }
        } else if (scan->specific[i]) {
            for (size_t j = 0; j < scan->count; ++j) {
                struct binding *rep = &scan->bindings[j];
                if (!rep->local || rep->duplicate || scan->specific[j]) continue;
                if (same_wildcard(a, rep, flags, v4_ok, v6_ok)) {
                    a->handoff_to = (uint8_t)j;
                    break;
                }
            }
        }
    }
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
        const uint32_t zero[4] = {0};
        size_t bytes = family == AF_INET ? 4 : 16;
        if (!memcmp(row->id.idiag_src, zero, bytes)) {
            uint8_t bit = family == AF_INET ? 1 : (ipv6_dual_stack(msg) ? 4 : 2);
            for (size_t i = 0; i < scan->count; ++i) {
                if (scan->bindings[i].port == a) {
                    if (family == AF_INET) scan->wildcard_v4[i] |= bit;
                    else scan->wildcard_v6[i] |= bit;
                }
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
                    struct binding *entry = &scan->bindings[i];
                    if (entry->family == match_family && entry->port == a && !strcmp(entry->ip, ip)) {
                        if (family == AF_INET) scan->specific_v4[i] = true;
                        else scan->specific_v6[i] = true;
                    }
                }
            }
        }
        return;
    }
    char local[INET6_ADDRSTRLEN], remote[INET6_ADDRSTRLEN];
    if (row->idiag_state != TCP_ESTABLISHED || (a != coordination && b != coordination) ||
        peer_count == 32 || !ip_address(row->id.idiag_src, family, local) ||
        !registered_address(local) || !ip_address(row->id.idiag_dst, family, remote) ||
        registered_address(remote) || !strncmp(remote, "127.", 4) || !strcmp(remote, "::1")) return;
    links[peer_count] = (struct connection){family, row->id};
    snprintf(peers[peer_count++], sizeof peers[0], "%s %u %s %u", local, a, remote, b);
}

static size_t port_bytecode(unsigned char *out, const uint16_t *ports, size_t nports) {
    if (!nports) return 0;
    size_t total = (nports - 1) * 12 + 8;
    for (size_t i = 0; i < nports; ++i) {
        if (i + 1 < nports) {
            struct inet_diag_bc_op ops[3] = {
                {.code = INET_DIAG_BC_S_EQ, .yes = 8, .no = 12},
                {.code = 0, .yes = 0, .no = ports[i]},
                {.code = INET_DIAG_BC_JMP, .yes = 4, .no = (unsigned short)(total - (i * 12 + 8))}
            };
            memcpy(out + i * 12, ops, sizeof ops);
        } else {
            struct inet_diag_bc_op ops[2] = {
                {.code = INET_DIAG_BC_S_EQ, .yes = 8, .no = 12},
                {.code = 0, .yes = 0, .no = ports[i]}
            };
            memcpy(out + i * 12, ops, sizeof ops);
        }
    }
    return total;
}

static size_t coordination_bytecode(unsigned char *out, uint16_t port) {
    struct inet_diag_bc_op ops[5] = {
        {.code = INET_DIAG_BC_S_EQ, .yes = 8, .no = 12},
        {.code = 0, .yes = 0, .no = port},
        {.code = INET_DIAG_BC_JMP, .yes = 4, .no = 12},
        {.code = INET_DIAG_BC_D_EQ, .yes = 8, .no = 12},
        {.code = 0, .yes = 0, .no = port}
    };
    memcpy(out, ops, sizeof ops);
    return sizeof ops;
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
        size_t bc_len = port_bytecode(bc, ports, nports);
        bool v4_ok = sockets(scan, AF_INET, 1U << TCP_LISTEN, NULL, bc, bc_len);
        if (!v4_ok) reopen_netlink(scan);
        bool v6_ok = sockets(scan, AF_INET6, 1U << TCP_LISTEN, NULL, bc, bc_len);
        if (!v6_ok) reopen_netlink(scan);
        if (v4_ok) {
            memcpy(cached_v4_specific, scan->specific_v4, sizeof cached_v4_specific);
            memcpy(cached_v4_wildcard, scan->wildcard_v4, sizeof cached_v4_wildcard);
            cached_v4_valid = true;
        } else if (cached_v4_valid) {
            memcpy(scan->specific_v4, cached_v4_specific, sizeof scan->specific_v4);
            memcpy(scan->wildcard_v4, cached_v4_wildcard, sizeof scan->wildcard_v4);
        } else {
            memset(scan->specific_v4, 0, sizeof scan->specific_v4);
            memset(scan->wildcard_v4, 0, sizeof scan->wildcard_v4);
        }
        if (v6_ok) {
            memcpy(cached_v6_specific, scan->specific_v6, sizeof cached_v6_specific);
            memcpy(cached_v6_wildcard, scan->wildcard_v6, sizeof cached_v6_wildcard);
            cached_v6_valid = true;
        } else if (cached_v6_valid) {
            memcpy(scan->specific_v6, cached_v6_specific, sizeof scan->specific_v6);
            memcpy(scan->wildcard_v6, cached_v6_wildcard, sizeof scan->wildcard_v6);
        } else {
            memset(scan->specific_v6, 0, sizeof scan->specific_v6);
            memset(scan->wildcard_v6, 0, sizeof scan->wildcard_v6);
        }
        for (size_t i = 0; i < scan->count; ++i) {
            scan->specific[i] = scan->specific_v4[i] || scan->specific_v6[i];
            scan->wildcard[i] = scan->wildcard_v4[i] | scan->wildcard_v6[i];
        }
        apply_wildcards(scan, v4_ok || cached_v4_valid, v6_ok || cached_v6_valid);
        if (!v4_ok || !v6_ok) complete = false;
    }
    if (refresh) {
        unsigned char bc[20];
        size_t bc_len = coordination_bytecode(bc, coordination);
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

void inspect_links(struct binding *bindings, size_t count, uint64_t deadline, uint64_t tick) {
    uint64_t until = discovery_now() + 40000000;
    if (until > deadline) until = deadline;
    interface_addresses(bindings, count);
    bool refresh = tick >= next_inventory;
    if (!refresh && !peer_count && count <= 1) return;
    size_t previous = peer_count;
    peer_count = 0;
    int fd = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_SOCK_DIAG);
    struct inspection scan = {.fd = fd, .bindings = bindings, .count = count, .deadline = until};
    bool complete = scan.fd >= 0 && check_links(&scan, previous, refresh);
    if (scan.fd >= 0) close(scan.fd);
    if (!complete) {
        peer_count = 0;
        next_inventory = tick + 1;
    } else if (refresh) {
        next_inventory = tick + (peer_count ? 15 : 4);
    }
    worker = peer_count && worker_present(until, tick);
}

uint64_t agent_peer_data(char *out, size_t capacity) {
    size_t size = 0;
    for (size_t i = 0; i < address_count + peer_count; ++i) {
        int n = i < address_count
            ? snprintf(out + size, capacity - size, "%s\n", addresses[i])
            : snprintf(out + size, capacity - size, "%s %d\n", peers[i - address_count], worker);
        if (n < 0 || (size_t)n >= capacity - size) return 0;
        size += n;
    }
    return size;
}
