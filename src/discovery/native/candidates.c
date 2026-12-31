#define _GNU_SOURCE
#include "discovery.h"

#include <stdio.h>
#include <string.h>

#define KIND(kind) (1U << (kind))
#define GROUPED (KIND(ENGINE_VLLM) | KIND(ENGINE_SGLANG) | KIND(ENGINE_TENSORFOLD))
#define SERVERS (GROUPED | KIND(ENGINE_LLAMACPP) | KIND(ENGINE_TRTLLM))

struct engine_traits {
    const char *name;
    uint16_t ports[2];
    uint16_t coordination;
};

static const struct engine_traits traits[] = {
    [ENGINE_NONE] = {"", {0}, 0},
    [ENGINE_VLLM] = {"vllm", {8000}, 29501},
    [ENGINE_SGLANG] = {"sglang", {30000}, 0},
    [ENGINE_TENSORFOLD] = {"tensorfold", {8080}, 29551},
    [ENGINE_LLAMACPP] = {"llamacpp", {9931, 8080}, 0},
    [ENGINE_OLLAMA] = {"ollama", {11434}, 0},
    [ENGINE_TRTLLM] = {"trtllm", {8000}, 0}
};

struct launcher {
    const char *name;
    enum engine_kind kind;
    const char *commands[2];
};

static const struct launcher programs[] = {
    {"vllm", ENGINE_VLLM, {"serve"}},
    {"sglang", ENGINE_SGLANG, {"serve"}},
    {"tensorfold", ENGINE_TENSORFOLD, {"serve"}},
    {"tensorfold-native", ENGINE_TENSORFOLD, {"serve"}},
    {"tensorfold-dsv41", ENGINE_TENSORFOLD, {"serve"}},
    {"llama-server", ENGINE_LLAMACPP, {NULL}},
    {"llama", ENGINE_LLAMACPP, {"serve", "server"}},
    {"ollama", ENGINE_OLLAMA, {"serve", "start"}},
    {"trtllm-serve", ENGINE_TRTLLM, {NULL}}
};

static const struct launcher modules[] = {
    {"vllm.entrypoints.openai.api_server", ENGINE_VLLM, {NULL}},
    {"vllm.entrypoints.cli.main", ENGINE_VLLM, {"serve"}},
    {"sglang.launch_server", ENGINE_SGLANG, {NULL}},
    {"sglang.cli.main", ENGINE_SGLANG, {"serve"}},
    {"tensorrt_llm.commands.serve", ENGINE_TRTLLM, {NULL}}
};

static const char *const trtllm_tools[] = {
    "disaggregated", "disaggregated_mpi_worker", "mm_embedding_serve", "embeddings",
    "rerank", "mooncake_donor", "mooncake_master"
};

enum option_role {
    OPTION_PORT,
    OPTION_HOST,
    OPTION_COORDINATION_PORT,
    OPTION_COORDINATION_ADDRESS,
    OPTION_COORDINATION_HOST,
    OPTION_METRICS_PORT,
    OPTION_ENABLE_METRICS,
    OPTION_SLOTS,
    OPTION_NO_SLOTS,
    OPTION_SLEEP_IDLE,
    OPTION_RANK,
    OPTION_WITHOUT_TCP,
    OPTION_HEADLESS
};

struct option {
    const char *name;
    enum option_role role;
    unsigned kinds;
    bool alone;
};

static const struct option options[] = {
    {"--port", OPTION_PORT, SERVERS, false},
    {"--host", OPTION_HOST, SERVERS, false},
    {"--master-port", OPTION_COORDINATION_PORT, KIND(ENGINE_VLLM) | KIND(ENGINE_TENSORFOLD), false},
    {"--master-addr", OPTION_COORDINATION_HOST, KIND(ENGINE_VLLM), false},
    {"--master", OPTION_COORDINATION_HOST, KIND(ENGINE_TENSORFOLD), false},
    {"--dist-init-addr", OPTION_COORDINATION_ADDRESS, KIND(ENGINE_SGLANG), false},
    {"--nccl-init-addr", OPTION_COORDINATION_ADDRESS, KIND(ENGINE_SGLANG), false},
    {"--nccl-init", OPTION_COORDINATION_ADDRESS, KIND(ENGINE_SGLANG), false},
    {"--metrics-server-port", OPTION_METRICS_PORT, KIND(ENGINE_SGLANG), false},
    {"--enable-metrics", OPTION_ENABLE_METRICS, KIND(ENGINE_SGLANG), true},
    {"--slots", OPTION_SLOTS, KIND(ENGINE_LLAMACPP), true},
    {"--no-slots", OPTION_NO_SLOTS, KIND(ENGINE_LLAMACPP), true},
    {"--sleep-idle-seconds", OPTION_SLEEP_IDLE, KIND(ENGINE_LLAMACPP), false},
    {"--node-rank", OPTION_RANK, KIND(ENGINE_SGLANG), false},
    {"--rank", OPTION_RANK, KIND(ENGINE_TENSORFOLD), false},
    {"--uds", OPTION_WITHOUT_TCP, KIND(ENGINE_VLLM), false},
    {"--unix-socket", OPTION_WITHOUT_TCP, KIND(ENGINE_TENSORFOLD), false},
    {"--headless", OPTION_HEADLESS, KIND(ENGINE_VLLM), true}
};

struct arguments {
    const char *cursor;
    const char *end;
};

static const char *next_argument(struct arguments *arguments) {
    if (arguments->cursor >= arguments->end) return NULL;
    const char *argument = arguments->cursor;
    arguments->cursor += strlen(argument) + 1;
    return argument;
}

static const char *base_name(const char *path) {
    const char *slash = strrchr(path, '/');
    return slash ? slash + 1 : path;
}

static uint16_t parse_port(const char *text) {
    unsigned port = 0;
    size_t length = strspn(text, "0123456789");
    if (!length || length > 5 || text[length]) return 0;
    for (size_t i = 0; i < length; ++i) port = port * 10 + (unsigned)(text[i] - '0');
    return port <= 65535 ? (uint16_t)port : 0;
}

static struct in6_addr mapped_address(const void *v4) {
    struct in6_addr address = {.s6_addr = {[10] = 0xff, [11] = 0xff}};
    memcpy(address.s6_addr + 12, v4, 4);
    return address;
}

static bool parse_address(const char *text, struct in6_addr *out) {
    char ip[INET6_ADDRSTRLEN];
    struct in_addr v4;
    size_t length = strlen(text);
    if (length > 2 && text[0] == '[' && text[length - 1] == ']') {
        ++text;
        length -= 2;
    }
    if (length >= sizeof ip) return false;
    memcpy(ip, text, length);
    ip[length] = 0;
    bool found = inet_pton(AF_INET, ip, &v4) == 1;
    if (found) *out = mapped_address(&v4);
    else found = inet_pton(AF_INET6, ip, out) == 1;
    explicit_bzero(ip, sizeof ip);
    return found;
}

static bool wildcard_address(const struct in6_addr *address) {
    const uint32_t zero = 0;
    return IN6_IS_ADDR_UNSPECIFIED(address) ||
           (IN6_IS_ADDR_V4MAPPED(address) && !memcmp(address->s6_addr + 12, &zero, sizeof zero));
}

static bool loopback_address(const struct in6_addr *address) {
    return IN6_IS_ADDR_LOOPBACK(address) ||
           (IN6_IS_ADDR_V4MAPPED(address) && address->s6_addr[12] == 127);
}

const char *engine_kind_name(enum engine_kind kind) {
    return traits[kind].name;
}

struct process_name classify_name(const char *name, size_t length) {
    static const struct { const char *prefix; enum engine_kind kind; } workers[] = {
        {"vllm::worker", ENGINE_VLLM}, {"vllm-worker", ENGINE_VLLM}, {"sglang::sched", ENGINE_SGLANG}
    };
    static const char *const interpreters[] = {"python", "pt_main_thread"};
    static const char *const shells[] = {"sh", "bash", "dash", "ash", "zsh", "busybox"};
    char text[16] = {0};
    if (length && name[length - 1] == '\n') --length;
    if (!length || length >= sizeof text) return (struct process_name){PROCESS_OTHER, ENGINE_NONE};
    memcpy(text, name, length);
    for (size_t i = 0; i < sizeof workers / sizeof *workers; ++i) {
        if (!strncasecmp(text, workers[i].prefix, strlen(workers[i].prefix))) {
            return (struct process_name){PROCESS_WORKER, workers[i].kind};
        }
    }
    for (size_t i = 0; i < sizeof programs / sizeof *programs; ++i) {
        if (!strncmp(text, programs[i].name, sizeof text - 1)) {
            return (struct process_name){PROCESS_ENGINE, programs[i].kind};
        }
    }
    if (!strcmp(text, "docker-proxy")) return (struct process_name){PROCESS_PROXY, ENGINE_NONE};
    for (size_t i = 0; i < sizeof interpreters / sizeof *interpreters; ++i) {
        if (!strncmp(text, interpreters[i], strlen(interpreters[i]))) {
            return (struct process_name){PROCESS_INTERPRETER, ENGINE_NONE};
        }
    }
    for (size_t i = 0; i < sizeof shells / sizeof *shells; ++i) {
        if (!strcmp(text, shells[i])) return (struct process_name){PROCESS_SHELL, ENGINE_NONE};
    }
    return (struct process_name){PROCESS_OTHER, ENGINE_NONE};
}

static const struct launcher *find_launcher(const struct launcher *launchers, size_t count, const char *name) {
    for (size_t i = 0; i < count; ++i) {
        if (!strcmp(name, launchers[i].name)) return &launchers[i];
    }
    return NULL;
}

static const struct launcher *python_launcher(struct arguments *arguments) {
    const char *argument;
    while ((argument = next_argument(arguments)) && argument[0] == '-') {
        if (argument[1] == '-') {
            if (!strcmp(argument, "--check-hash-based-pycs")) next_argument(arguments);
            continue;
        }
        if (!argument[1]) return NULL;
        size_t letter = strcspn(argument + 1, "cmWX") + 1;
        if (!argument[letter]) continue;
        const char *value = argument[letter + 1] ? argument + letter + 1 : next_argument(arguments);
        if (argument[letter] == 'c' || !value) return NULL;
        if (argument[letter] == 'm') {
            return find_launcher(modules, sizeof modules / sizeof *modules, value);
        }
    }
    return argument ? find_launcher(programs, sizeof programs / sizeof *programs, base_name(argument)) : NULL;
}

static bool starts_server(const struct launcher *launcher, struct arguments *arguments) {
    if (launcher->kind == ENGINE_TRTLLM) {
        struct arguments ahead = *arguments;
        const char *command = next_argument(&ahead);
        for (size_t i = 0; command && i < sizeof trtllm_tools / sizeof *trtllm_tools; ++i) {
            if (!strcmp(command, trtllm_tools[i])) return false;
        }
        return command != NULL;
    }
    if (!launcher->commands[0]) return true;
    const char *command = next_argument(arguments);
    return command && (!strcmp(command, launcher->commands[0]) ||
                       (launcher->commands[1] && !strcmp(command, launcher->commands[1])));
}

static const struct option *find_option(enum engine_kind kind, const char *argument, const char **value) {
    size_t length = strcspn(argument, "=");
    for (size_t i = 0; i < sizeof options / sizeof *options; ++i) {
        const char *name = options[i].name;
        if (!(options[i].kinds & KIND(kind)) || strlen(name) != length) continue;
        size_t same = 0;
        while (same < length && (argument[same] == name[same] || (argument[same] == '_' && name[same] == '-'))) ++same;
        if (same != length) continue;
        *value = argument[length] ? argument + length + 1 : NULL;
        return &options[i];
    }
    return NULL;
}

static void read_host(struct start_command *command, const char *value) {
    size_t length = strlen(value);
    command->scope = HOST_ANY;
    if (length > 5 && !strcmp(value + length - 5, ".sock")) command->serving = false;
    else if (!strcmp(value, "localhost")) command->scope = HOST_LOOPBACK;
    else if (parse_address(value, &command->host)) {
        command->scope = wildcard_address(&command->host) ? HOST_WILDCARD : HOST_ADDRESS;
    }
}

static void apply_option(struct start_command *command, enum option_role role, const char *value,
                         bool *distributed) {
    const char *colon;
    switch (role) {
    case OPTION_PORT:
        command->port_given = true;
        command->port = parse_port(value);
        break;
    case OPTION_HOST:
        read_host(command, value);
        break;
    case OPTION_COORDINATION_PORT:
        command->coordination = parse_port(value);
        break;
    case OPTION_COORDINATION_ADDRESS:
        colon = strrchr(value, ':');
        command->coordination = colon ? parse_port(colon + 1) : 0;
        break;
    case OPTION_COORDINATION_HOST:
        *distributed = true;
        break;
    case OPTION_METRICS_PORT:
        command->metrics_port = parse_port(value);
        break;
    case OPTION_ENABLE_METRICS:
        command->flags |= CANDIDATE_ENABLE_METRICS;
        break;
    case OPTION_SLOTS:
        command->flags &= (uint8_t)~CANDIDATE_NO_SLOTS;
        break;
    case OPTION_NO_SLOTS:
        command->flags |= CANDIDATE_NO_SLOTS;
        break;
    case OPTION_SLEEP_IDLE:
        if (!strcmp(value, "-1")) command->flags &= (uint8_t)~CANDIDATE_SLEEP_IDLE;
        else command->flags |= CANDIDATE_SLEEP_IDLE;
        break;
    case OPTION_RANK:
        if (value[strspn(value, "0")]) command->serving = false;
        break;
    case OPTION_WITHOUT_TCP:
    case OPTION_HEADLESS:
        command->serving = false;
        break;
    }
}

bool parse_start_command(const char *text, size_t size, struct start_command *out) {
    memset(out, 0, sizeof *out);
    if (!size || text[size - 1]) return false;
    struct arguments arguments = {text, text + size};
    const char *argument = base_name(next_argument(&arguments));
    const struct launcher *launcher = strncmp(argument, "python", 6)
        ? find_launcher(programs, sizeof programs / sizeof *programs, argument)
        : python_launcher(&arguments);
    if (!launcher || !starts_server(launcher, &arguments)) return false;
    out->kind = launcher->kind;
    out->serving = true;
    bool distributed = false;
    while ((argument = next_argument(&arguments))) {
        const char *value = NULL;
        const struct option *option = find_option(out->kind, argument, &value);
        if (!option) continue;
        if (!value && !option->alone && !(value = next_argument(&arguments))) break;
        apply_option(out, option->role, value, &distributed);
    }
    if (distributed && !out->coordination) out->coordination = traits[out->kind].coordination;
    return true;
}

bool parse_published_port(const char *text, size_t size, struct published_port *out) {
    memset(out, 0, sizeof *out);
    if (!size || text[size - 1]) return false;
    struct arguments arguments = {text, text + size};
    const char *argument = next_argument(&arguments);
    if (strcmp(base_name(argument), "docker-proxy")) return false;
    bool tcp = true, host = false, container = false;
    while ((argument = next_argument(&arguments))) {
        const char *name = argument + strspn(argument, "-");
        size_t length = strcspn(name, "=");
        const char *value = name[length] ? name + length + 1 : NULL;
        char option[16] = {0};
        if (name == argument || length >= sizeof option) continue;
        memcpy(option, name, length);
        if (strcmp(option, "proto") && strcmp(option, "host-ip") && strcmp(option, "host-port") &&
            strcmp(option, "container-ip") && strcmp(option, "container-port")) continue;
        if (!value && !(value = next_argument(&arguments))) break;
        if (!strcmp(option, "proto")) tcp = !strcmp(value, "tcp");
        else if (!strcmp(option, "host-ip")) host = parse_address(value, &out->host);
        else if (!strcmp(option, "host-port")) out->host_port = parse_port(value);
        else if (!strcmp(option, "container-ip")) container = parse_address(value, &out->container);
        else out->container_port = parse_port(value);
    }
    return tcp && host && container && out->host_port && out->container_port;
}

bool parse_listener(const char *line, struct listener *out) {
    char address[33];
    unsigned port, state, uid;
    if (sscanf(line, " %*u: %32[0-9A-Fa-f]:%4x %*[0-9A-Fa-f]:%*x %2x %*x:%*x %*x:%*x %*x %u",
               address, &port, &state, &uid) != 4 || state != 10 || !port) return false;
    size_t words = strlen(address) / 8;
    uint32_t raw[4];
    if (strlen(address) % 8 || (words != 1 && words != 4)) return false;
    for (size_t i = 0; i < words; ++i) {
        if (sscanf(address + i * 8, "%8x", &raw[i]) != 1) return false;
    }
    if (words == 1) out->address = mapped_address(raw);
    else memcpy(&out->address, raw, sizeof out->address);
    out->port = (uint16_t)port;
    out->uid = uid;
    return true;
}

size_t parse_local_addresses(const char *text, size_t size, struct in6_addr *out, size_t capacity) {
    struct in6_addr address;
    bool named = false;
    size_t count = 0;
    for (const char *line = text, *end = text + size; line < end;) {
        const char *stop = memchr(line, '\n', (size_t)(end - line));
        if (!stop) break;
        char row[96] = {0};
        size_t length = (size_t)(stop - line);
        if (length < sizeof row) memcpy(row, line, length);
        line = stop + 1;
        const char *leaf = strstr(row, "|-- ");
        if (leaf) {
            named = parse_address(leaf + 4, &address);
            continue;
        }
        if (!named || !strstr(row, "/32 host LOCAL") || loopback_address(&address)) continue;
        bool seen = false;
        for (size_t i = 0; i < count; ++i) seen |= IN6_ARE_ADDR_EQUAL(&out[i], &address);
        if (!seen && count < capacity) out[count++] = address;
    }
    return count;
}

bool uses_port(const struct start_command *command, uint16_t port) {
    if (port == command->metrics_port) return true;
    if (command->port_given) return port == command->port;
    return port == traits[command->kind].ports[0] || port == traits[command->kind].ports[1];
}

static bool accepts_address(const struct start_command *command, const struct in6_addr *address) {
    if (IN6_IS_ADDR_LINKLOCAL(address)) return false;
    switch (command->scope) {
    case HOST_LOOPBACK: return loopback_address(address);
    case HOST_WILDCARD: return wildcard_address(address);
    case HOST_ADDRESS: return IN6_ARE_ADDR_EQUAL(address, &command->host);
    default: return true;
    }
}

static unsigned address_rank(const struct in6_addr *address) {
    unsigned family = IN6_IS_ADDR_V4MAPPED(address) ? 0 : 1;
    if (wildcard_address(address)) return family;
    return (loopback_address(address) ? 2 : 4) + family;
}

static const struct listener *listening(const struct start_command *command, uint32_t uid,
                                        const struct listener_list *listeners, uint16_t port) {
    const struct listener *best = NULL;
    for (size_t i = 0; port && i < listeners->count; ++i) {
        const struct listener *entry = &listeners->entries[i];
        if (entry->port != port || entry->uid != uid || !accepts_address(command, &entry->address)) continue;
        if (!best || address_rank(&entry->address) < address_rank(&best->address)) best = entry;
    }
    return best;
}

static const struct listener *only_listener(const struct start_command *command, uint32_t uid,
                                            const struct listener_list *listeners,
                                            const uint16_t *ignored, size_t ignored_count) {
    const unsigned char docker_resolver[] = {127, 0, 0, 11};
    const struct in6_addr resolver = mapped_address(docker_resolver);
    uint16_t port = 0;
    if (!listeners->complete) return NULL;
    for (size_t i = 0; i < listeners->count; ++i) {
        const struct listener *entry = &listeners->entries[i];
        bool skip = IN6_ARE_ADDR_EQUAL(&entry->address, &resolver) || entry->port == command->coordination ||
                    entry->port == command->metrics_port;
        for (size_t j = 0; j < ignored_count; ++j) skip |= entry->port == ignored[j];
        if (skip) continue;
        if (port && port != entry->port) return NULL;
        port = entry->port;
    }
    return listening(command, uid, listeners, port);
}

const struct listener *select_listener(const struct start_command *command, uint32_t uid,
                                       const struct listener_list *listeners, bool container,
                                       const uint16_t *ignored, size_t ignored_count) {
    const struct listener *found = NULL;
    if (!command->serving) return NULL;
    if (command->port_given) found = listening(command, uid, listeners, command->port);
    else {
        for (size_t i = 0; !found && i < 2; ++i) {
            found = listening(command, uid, listeners, traits[command->kind].ports[i]);
        }
    }
    if (!found && container && !command->port) {
        found = only_listener(command, uid, listeners, ignored, ignored_count);
    }
    return found && container && loopback_address(&found->address) ? NULL : found;
}

uint16_t reachable_metrics_port(const struct start_command *command, uint32_t uid,
                                const struct listener_list *listeners, bool container) {
    const struct listener *found = listening(command, uid, listeners, command->metrics_port);
    return found && !(container && loopback_address(&found->address)) ? found->port : 0;
}

const struct published_port *find_published(const struct published_port *ports, size_t count,
                                            const struct in6_addr *container, uint16_t port) {
    const struct published_port *best = NULL;
    for (size_t i = 0; i < count; ++i) {
        if (ports[i].container_port != port || !IN6_ARE_ADDR_EQUAL(&ports[i].container, container)) continue;
        if (!best || address_rank(&ports[i].host) < address_rank(&best->host)) best = &ports[i];
    }
    return best;
}

void connect_address(const struct in6_addr *listening, char *out) {
    if (IN6_IS_ADDR_UNSPECIFIED(listening)) strcpy(out, "::1");
    else if (wildcard_address(listening)) strcpy(out, "127.0.0.1");
    else if (IN6_IS_ADDR_V4MAPPED(listening)) inet_ntop(AF_INET, listening->s6_addr + 12, out, INET6_ADDRSTRLEN);
    else inet_ntop(AF_INET6, listening, out, INET6_ADDRSTRLEN);
}

size_t settle_candidates(struct candidate *candidates, const bool *port_given, size_t count, bool *ambiguous) {
    *ambiguous = false;
    uint64_t dropped = 0;
    size_t kept = 0;
    for (size_t i = 0; i < count; ++i) {
        bool overridden = false, conflict = false, duplicate = false;
        for (size_t j = 0; j < count; ++j) {
            const struct candidate *a = &candidates[i], *b = &candidates[j];
            if (i == j || a->port != b->port || strcmp(a->ip, b->ip)) continue;
            if (port_given[i] != port_given[j]) overridden = port_given[j];
            else if (strcmp(a->kind, b->kind)) conflict = true;
            else if (j < i) duplicate = true;
        }
        if (conflict && !overridden) *ambiguous = true;
        if (overridden || conflict || duplicate) dropped |= 1ULL << i;
    }
    for (size_t i = 0; i < count; ++i) {
        if (!(dropped & 1ULL << i)) candidates[kept++] = candidates[i];
    }
    return kept;
}

uint8_t port_workers(uint16_t port, const struct group_claim *claims, size_t count,
                     uint8_t confirmed, uint8_t possible) {
    unsigned here = 0, claimed = 0;
    for (size_t i = 0; i < count; ++i) {
        claimed |= KIND(claims[i].kind);
        if (claims[i].port == port) here |= KIND(claims[i].kind);
    }
    if (here) return confirmed & here;
    unsigned rest = confirmed & ~claimed;
    if (rest) return (uint8_t)rest;
    return possible ? possible : confirmed;
}
