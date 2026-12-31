#define _GNU_SOURCE
#include "discovery.h"

#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define MAX_PROCESSES 4096
#define MAX_COMMAND 16384
#define NAME_CHECKS 4
#define LOCATED_SCANS 15
#define EAGER_SCANS 75

struct seen_process {
    uint32_t pid;
    uint32_t inode;
    uint32_t name;
    uint8_t checks;
    bool watched;
    bool recognised;
};

struct engine_process {
    uint32_t pid;
    uint32_t inode;
    uint32_t parent;
    uint32_t uid;
    uint32_t misses;
    struct start_command command;
};

struct worker_process {
    uint32_t pid;
    enum engine_kind kind;
    bool confirmed;
};

struct proxy_process {
    uint32_t pid;
    struct published_port port;
};

struct inventory {
    bool complete;
    struct seen_process seen[MAX_PROCESSES];
    struct engine_process engines[64];
    struct worker_process workers[32];
    struct proxy_process proxies[64];
    size_t seen_count, engine_count, worker_count, proxy_count;
};

static struct inventory inventories[2];
static size_t current;
static struct candidate candidates[64];
static size_t candidate_count;

static ssize_t read_file(int directory, const char *name, char *out, size_t capacity) {
    int fd = openat(directory, name, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    size_t size = 0;
    ssize_t bytes = 0;
    while (size < capacity && (bytes = read(fd, out + size, capacity - size)) > 0) size += (size_t)bytes;
    close(fd);
    return bytes < 0 ? -1 : (ssize_t)size;
}

static int open_process(uint32_t pid) {
    char path[24];
    snprintf(path, sizeof path, "/proc/%u", pid);
    return open(path, O_PATH | O_DIRECTORY | O_CLOEXEC);
}

static uint32_t name_hash(const char *name, size_t length) {
    uint32_t hash = 2166136261U;
    for (size_t i = 0; i < length; ++i) hash = (hash ^ (unsigned char)name[i]) * 16777619U;
    return hash;
}

static bool read_owner(int directory, struct engine_process *engine) {
    char text[4096];
    ssize_t size = read_file(directory, "status", text, sizeof text - 1);
    if (size <= 0) return false;
    text[size] = 0;
    const char *parent = strstr(text, "\nPPid:");
    const char *owner = strstr(text, "\nUid:");
    return parent && owner && sscanf(parent, "\nPPid: %u", &engine->parent) == 1 &&
           sscanf(owner, "\nUid: %*u %u", &engine->uid) == 1;
}

static void add_worker(struct inventory *next, uint32_t pid, enum engine_kind kind, bool confirmed) {
    if (next->worker_count == sizeof next->workers / sizeof *next->workers) {
        next->complete = false;
        return;
    }
    next->workers[next->worker_count++] = (struct worker_process){pid, kind, confirmed};
}

static bool read_command(struct inventory *next, int directory, struct seen_process *process, bool proxy) {
    char text[MAX_COMMAND + 1];
    uint32_t pid = process->pid, inode = process->inode;
    struct engine_process engine = {.pid = pid, .inode = inode};
    struct proxy_process published = {.pid = pid};
    ssize_t size = read_file(directory, "cmdline", text, sizeof text);
    if (size < 0 || size > MAX_COMMAND) {
        next->complete = false;
        process->checks = 0;
    }
    bool found = false;
    if (size > 0 && size <= MAX_COMMAND) {
        if (text[size - 1]) text[size++] = 0;
        found = proxy ? parse_published_port(text, (size_t)size, &published.port)
                      : parse_start_command(text, (size_t)size, &engine.command);
    }
    explicit_bzero(text, sizeof text);
    if (!found) return false;
    if (proxy) {
        if (next->proxy_count < sizeof next->proxies / sizeof *next->proxies) {
            next->proxies[next->proxy_count++] = published;
        } else next->complete = false;
        return true;
    }
    if (!read_owner(directory, &engine)) {
        next->complete = false;
        process->checks = 0;
        return false;
    }
    const struct inventory *previous = &inventories[current];
    for (size_t i = 0; i < previous->engine_count; ++i) {
        if (previous->engines[i].pid == pid && previous->engines[i].inode == inode) engine.misses = previous->engines[i].misses;
    }
    if (next->engine_count < sizeof next->engines / sizeof *next->engines) {
        next->engines[next->engine_count++] = engine;
    } else next->complete = false;
    if (engine.command.kind == ENGINE_TENSORFOLD) {
        add_worker(next, pid, ENGINE_TENSORFOLD, engine.command.coordination != 0);
    }
    return true;
}

static bool inspect_process(struct inventory *next, struct seen_process *process) {
    int directory = open_process(process->pid);
    if (directory < 0) return false;
    char name[16];
    ssize_t length = read_file(directory, "comm", name, sizeof name);
    if (length > 0) {
        struct process_name known = classify_name(name, (size_t)length);
        uint32_t hash = name_hash(name, (size_t)length);
        bool settled = process->checks == NAME_CHECKS && process->name == hash && !process->recognised;
        process->name = hash;
        if (process->checks < NAME_CHECKS) ++process->checks;
        process->watched = known.role != PROCESS_OTHER;
        process->recognised = false;
        if (known.role == PROCESS_WORKER) add_worker(next, process->pid, known.kind, true);
        else if (known.role == PROCESS_ENGINE || known.role == PROCESS_PROXY ||
                 (known.role == PROCESS_INTERPRETER && !settled)) {
            process->recognised = read_command(next, directory, process, known.role == PROCESS_PROXY);
        }
    }
    close(directory);
    return length > 0;
}

static void keep_unvisited(struct inventory *next, const struct inventory *previous, uint32_t last) {
    for (size_t i = 0; i < previous->seen_count && next->seen_count < MAX_PROCESSES; ++i) {
        if (previous->seen[i].pid > last) next->seen[next->seen_count++] = previous->seen[i];
    }
    for (size_t i = 0; i < previous->engine_count; ++i) {
        if (previous->engines[i].pid > last && next->engine_count < sizeof next->engines / sizeof *next->engines) {
            next->engines[next->engine_count++] = previous->engines[i];
        }
    }
    for (size_t i = 0; i < previous->worker_count; ++i) {
        const struct worker_process *worker = &previous->workers[i];
        if (worker->pid > last) add_worker(next, worker->pid, worker->kind, worker->confirmed);
    }
    for (size_t i = 0; i < previous->proxy_count; ++i) {
        if (previous->proxies[i].pid > last && next->proxy_count < sizeof next->proxies / sizeof *next->proxies) {
            next->proxies[next->proxy_count++] = previous->proxies[i];
        }
    }
}

static bool walk_processes(struct inventory *next, const struct inventory *previous, uint64_t until) {
    DIR *proc = opendir("/proc");
    if (!proc) return false;
    next->complete = true;
    next->seen_count = next->engine_count = next->worker_count = next->proxy_count = 0;
    size_t visited = 0, cursor = 0;
    uint32_t last = 0;
    bool finished = false;
    while (visited < MAX_PROCESSES && discovery_now() < until) {
        errno = 0;
        struct dirent *entry = readdir(proc);
        if (!entry) {
            finished = !errno;
            break;
        }
        if (!isdigit((unsigned char)entry->d_name[0])) continue;
        ++visited;
        struct seen_process process = {.pid = (uint32_t)strtoul(entry->d_name, NULL, 10),
                                       .inode = (uint32_t)entry->d_ino};
        last = process.pid;
        while (cursor < previous->seen_count && previous->seen[cursor].pid < process.pid) ++cursor;
        if (cursor < previous->seen_count && previous->seen[cursor].pid == process.pid &&
            previous->seen[cursor].inode == process.inode) process = previous->seen[cursor];
        if ((process.checks < NAME_CHECKS || process.watched) && !inspect_process(next, &process)) {
            next->complete = false;
            continue;
        }
        next->seen[next->seen_count++] = process;
    }
    if (!finished) {
        next->complete = false;
        keep_unvisited(next, previous, last);
    }
    closedir(proc);
    return true;
}

static void read_listeners(int directory, const struct engine_process *engine, bool container,
                           uint64_t until, struct listener_list *out) {
    static const char *const tables[] = {"net/tcp", "net/tcp6"};
    char text[4096];
    out->count = 0;
    out->complete = true;
    for (size_t i = 0; i < 2; ++i) {
        int fd = openat(directory, tables[i], O_RDONLY | O_CLOEXEC);
        if (fd < 0) {
            out->complete = false;
            continue;
        }
        size_t used = 0;
        bool heading = true, listening = true;
        while (listening) {
            ssize_t bytes = discovery_now() < until ? read(fd, text + used, sizeof text - 1 - used) : -1;
            if (bytes <= 0) {
                if (bytes < 0 || heading || used) out->complete = false;
                break;
            }
            used += (size_t)bytes;
            text[used] = 0;
            char *line = text, *stop;
            while (listening && (stop = strchr(line, '\n'))) {
                struct listener entry;
                *stop = 0;
                if (heading) heading = false;
                else if (!parse_listener(line, &entry)) {
                    unsigned state;
                    if (sscanf(line, " %*u: %*s %*s %2x", &state) != 1 || state == 10) out->complete = false;
                    listening = false;
                }
                else if (container || (entry.uid == engine->uid && uses_port(&engine->command, entry.port))) {
                    if (out->count < sizeof out->entries / sizeof *out->entries) out->entries[out->count++] = entry;
                    else out->complete = false;
                }
                line = stop + 1;
            }
            used -= (size_t)(line - text);
            memmove(text, line, used);
        }
        close(fd);
    }
}

static bool same_network(const struct in6_addr *a, const struct in6_addr *b, const struct sockaddr *mask) {
    struct in_addr bits = ((const struct sockaddr_in *)mask)->sin_addr;
    struct in_addr left, right;
    memcpy(&left, a->s6_addr + 12, sizeof left);
    memcpy(&right, b->s6_addr + 12, sizeof right);
    return !((left.s_addr ^ right.s_addr) & bits.s_addr);
}

static uint64_t process_start(int directory, char *state) {
    char text[1024];
    unsigned long long started;
    ssize_t size = read_file(directory, "stat", text, sizeof text - 1);
    if (size <= 0) return 0;
    text[size] = 0;
    const char *fields = strrchr(text, ')');
    return fields && sscanf(fields, ") %c %*d %*d %*d %*d %*d %*u %*u %*u %*u %*u %*u %*u %*d %*d %*d %*d %*d %*d %llu",
                            state, &started) == 2 ? started : 0;
}

enum process_state process_state(const struct candidate *process) {
    int directory = open_process(process->pid);
    if (directory < 0) return errno == ENOENT ? PROCESS_EXITED : PROCESS_UNKNOWN;
    char state;
    uint64_t started = process_start(directory, &state);
    close(directory);
    if (!started || !process->started) return PROCESS_UNKNOWN;
    if (started != process->started || state == 'Z' || state == 'X' || state == 'x') return PROCESS_EXITED;
    return PROCESS_RUNNING;
}

void locate_again(uint32_t pid) {
    for (size_t i = 0; i < candidate_count; ++i) {
        if (candidates[i].pid == pid) candidates[i].checks = LOCATED_SCANS;
    }
}

static bool local_interface(const struct in6_addr *address, bool bridge) {
    struct ifaddrs *list;
    if (getifaddrs(&list)) return false;
    bool found = false;
    for (struct ifaddrs *it = list; it && !found; it = it->ifa_next) {
        if (!it->ifa_addr || !(it->ifa_flags & IFF_UP)) continue;
        struct in6_addr own = {.s6_addr = {[10] = 0xff, [11] = 0xff}};
        if (it->ifa_addr->sa_family == AF_INET) {
            memcpy(own.s6_addr + 12, &((const struct sockaddr_in *)it->ifa_addr)->sin_addr, 4);
        } else if (it->ifa_addr->sa_family == AF_INET6 && !bridge) {
            own = ((const struct sockaddr_in6 *)it->ifa_addr)->sin6_addr;
        } else continue;
        if (!bridge) found = IN6_ARE_ADDR_EQUAL(&own, address);
        else if (it->ifa_netmask && same_network(&own, address, it->ifa_netmask)) {
            char path[64];
            snprintf(path, sizeof path, "/sys/class/net/%s/bridge", it->ifa_name);
            found = access(path, F_OK) == 0;
        }
    }
    freeifaddrs(list);
    return found;
}

static bool wildcard_host(const struct in6_addr *address) {
    const uint32_t zero = 0;
    return IN6_IS_ADDR_UNSPECIFIED(address) ||
           (IN6_IS_ADDR_V4MAPPED(address) && !memcmp(address->s6_addr + 12, &zero, sizeof zero));
}

static bool container_address(int directory, struct inventory *inventory, const struct listener *listener,
                              uint16_t metrics_port, struct candidate *out) {
    char text[8192];
    struct in6_addr own[8];
    struct published_port ports[sizeof inventory->proxies / sizeof *inventory->proxies];
    for (size_t i = 0; i < inventory->proxy_count; ++i) ports[i] = inventory->proxies[i].port;
    ssize_t size = read_file(directory, "net/fib_trie", text, sizeof text);
    size_t count = size > 0 ? parse_local_addresses(text, (size_t)size, own, sizeof own / sizeof *own) : 0;
    if (size == sizeof text || count == sizeof own / sizeof *own) inventory->complete = false;
    char ip[INET6_ADDRSTRLEN];
    connect_address(&listener->address, ip);
    bool specific = strcmp(ip, "127.0.0.1") && strcmp(ip, "::1");
    for (size_t i = 0; i < count; ++i) {
        if (specific && !IN6_ARE_ADDR_EQUAL(&own[i], &listener->address)) continue;
        const struct published_port *published = find_published(ports, inventory->proxy_count, &own[i], listener->port);
        if (!published) continue;
        connect_address(&published->host, out->ip);
        if (strcmp(out->ip, "127.0.0.1") && strcmp(out->ip, "::1") &&
            !local_interface(&published->host, false)) continue;
        const struct published_port *metrics = find_published(ports, inventory->proxy_count, &own[i], metrics_port);
        out->port = published->host_port;
        out->wildcard = wildcard_host(&published->host);
        out->metrics_port = metrics && IN6_ARE_ADDR_EQUAL(&metrics->host, &published->host) ? metrics->host_port : 0;
        for (size_t j = 0; j < inventory->proxy_count; ++j) {
            if (ports[j].host_port == published->host_port || ports[j].container_port != listener->port ||
                !IN6_ARE_ADDR_EQUAL(&ports[j].container, &own[i])) continue;
            if (out->other_count == MAX_PUBLICATIONS) {
                inventory->complete = false;
                break;
            }
            struct publication *other = &out->others[out->other_count++];
            connect_address(&ports[j].host, other->ip);
            other->port = ports[j].host_port;
            other->wildcard = wildcard_host(&ports[j].host);
        }
        return true;
    }
    for (size_t i = 0; i < count; ++i) {
        if ((specific && !IN6_ARE_ADDR_EQUAL(&own[i], &listener->address)) || !local_interface(&own[i], true)) continue;
        connect_address(&own[i], out->ip);
        out->port = listener->port;
        out->metrics_port = metrics_port;
        out->on_link = true;
        return true;
    }
    return false;
}

static size_t runner_ports(const struct inventory *inventory, const struct engine_process *parent, uint16_t *out) {
    size_t count = 0;
    for (size_t i = 0; parent->command.kind == ENGINE_OLLAMA && i < inventory->engine_count; ++i) {
        const struct engine_process *engine = &inventory->engines[i];
        if (engine->parent == parent->pid && engine->command.port) out[count++] = engine->command.port;
    }
    return count;
}

static uint32_t runner_parent(const struct inventory *inventory, const struct engine_process *runner) {
    for (size_t i = 0; runner->command.kind == ENGINE_LLAMACPP && i < inventory->engine_count; ++i) {
        const struct engine_process *engine = &inventory->engines[i];
        bool starts_runners = engine->command.kind == ENGINE_OLLAMA || engine->command.kind == ENGINE_LLAMACPP;
        if (starts_runners && engine->pid == runner->parent) return engine->pid;
    }
    return 0;
}

static bool locate_engine(struct inventory *inventory, const struct engine_process *engine,
                          uint64_t until, struct candidate *out) {
    struct listener_list listeners;
    struct stat process, own, other;
    uint16_t ignored[sizeof inventory->engines / sizeof *inventory->engines];
    int directory = open_process(engine->pid);
    if (directory < 0) {
        inventory->complete = false;
        return false;
    }
    bool found = false;
    if (fstat(directory, &process) == 0 && (uint32_t)process.st_ino == engine->inode &&
        stat("/proc/self/net/tcp", &own) == 0 && fstatat(directory, "net/tcp", &other, 0) == 0) {
        char state;
        *out = (struct candidate){.coordination = engine->command.coordination, .flags = engine->command.flags,
                                  .container = own.st_ino != other.st_ino, .pid = engine->pid,
                                  .inode = engine->inode,
                                  .parent = runner_parent(inventory, engine),
                                  .started = process_start(directory, &state)};
        strcpy(out->kind, engine_kind_name(engine->command.kind));
        read_listeners(directory, engine, out->container, until, &listeners);
        if (!out->started || !listeners.complete) inventory->complete = false;
        const struct listener *listener = select_listener(&engine->command, engine->uid, &listeners, out->container,
                                                          ignored, runner_ports(inventory, engine, ignored));
        uint16_t metrics_port = reachable_metrics_port(&engine->command, engine->uid, &listeners, out->container);
        if (listener && out->container) {
            found = container_address(directory, inventory, listener, metrics_port, out);
            if (!found) inventory->complete = false;
        } else if (listener) {
            connect_address(&listener->address, out->ip);
            out->port = listener->port;
            out->metrics_port = metrics_port;
            out->wildcard = wildcard_host(&listener->address);
            found = true;
        }
    } else inventory->complete = false;
    close(directory);
    return found;
}

static bool located_before(const struct engine_process *engine, bool expired, struct candidate *out) {
    const struct start_command *command = &engine->command;
    for (size_t i = 0; i < candidate_count; ++i) {
        if (candidates[i].pid != engine->pid) continue;
        const bool same = !strcmp(candidates[i].kind, engine_kind_name(command->kind)) &&
            candidates[i].flags == command->flags && candidates[i].coordination == command->coordination;
        if (!expired && (!same || candidates[i].checks >= LOCATED_SCANS ||
                         process_state(&candidates[i]) != PROCESS_RUNNING)) return false;
        *out = candidates[i];
        ++out->checks;
        return true;
    }
    return false;
}

static void locate_engines(struct inventory *inventory, uint64_t until) {
    struct candidate next[sizeof candidates / sizeof *candidates];
    bool port_given[sizeof candidates / sizeof *candidates];
    size_t count = 0;
    for (size_t i = 0; i < inventory->engine_count; ++i) {
        struct engine_process *engine = &inventory->engines[i];
        if (!engine->command.serving) continue;
        port_given[count] = engine->command.port_given;
        bool found = located_before(engine, false, &next[count]);
        if (found) next[count].parent = runner_parent(inventory, engine);
        const bool eager = engine->misses < EAGER_SCANS || engine->misses % 4 == 0;
        if (!found && !eager) inventory->complete = false;
        if (!found && eager && discovery_now() < until) found = locate_engine(inventory, engine, until, &next[count]);
        if (!found && discovery_now() >= until) found = located_before(engine, true, &next[count]);
        engine->misses = found ? 0 : engine->misses + 1;
        count += found;
    }
    bool ambiguous;
    candidate_count = settle_candidates(next, port_given, count, &ambiguous);
    if (ambiguous) inventory->complete = false;
    memcpy(candidates, next, candidate_count * sizeof *candidates);
}

bool scan_processes(uint64_t until) {
    if (!walk_processes(&inventories[!current], &inventories[current], until)) return false;
    current = !current;
    locate_engines(&inventories[current], until);
    return inventories[current].complete && discovery_now() < until;
}

size_t group_claims(struct group_claim *out, size_t capacity) {
    const struct inventory *inventory = &inventories[current];
    size_t count = 0;
    for (size_t i = 0; i < inventory->engine_count && count < capacity; ++i) {
        const struct start_command *command = &inventory->engines[i].command;
        bool seen = !command->coordination;
        for (size_t j = 0; j < count; ++j) {
            if (out[j].port != command->coordination || out[j].kind != command->kind) continue;
            out[j].heads |= command->serving;
            seen = true;
        }
        if (!seen) out[count++] = (struct group_claim){command->coordination, command->kind, command->serving};
    }
    return count;
}

void present_workers(uint8_t *confirmed, uint8_t *possible) {
    const struct inventory *inventory = &inventories[current];
    *confirmed = *possible = 0;
    for (size_t i = 0; i < inventory->worker_count; ++i) {
        const struct worker_process *worker = &inventory->workers[i];
        uint8_t *present = worker->confirmed ? confirmed : possible;
        uint8_t kind = (uint8_t)(1U << worker->kind);
        if (*present & kind) continue;
        int directory = open_process(worker->pid);
        if (directory < 0) continue;
        char name[16];
        ssize_t length = read_file(directory, "comm", name, sizeof name);
        close(directory);
        if (length <= 0) continue;
        struct process_name known = classify_name(name, (size_t)length);
        if (known.kind == worker->kind &&
            (known.role == PROCESS_WORKER || known.kind == ENGINE_TENSORFOLD)) *present |= kind;
    }
}

size_t engine_candidates(struct candidate *out, size_t capacity) {
    size_t count = candidate_count < capacity ? candidate_count : capacity;
    memcpy(out, candidates, count * sizeof *out);
    return count;
}
