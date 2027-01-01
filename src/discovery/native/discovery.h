#pragma once

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <arpa/inet.h>

#define MAX_SERVICES 8
#define MAX_RUNNERS 8
#define MAX_PUBLICATIONS 4
#define SERVICE_STATE 65536

struct binding {
    char ip[INET6_ADDRSTRLEN];
    char endpoint[INET6_ADDRSTRLEN + 8];
    uint16_t port;
    int family;
    bool on_link;
    char metrics_ip[INET6_ADDRSTRLEN];
    uint16_t metrics_port;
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

enum socket_state {
    SOCKET_UNKNOWN,
    SOCKET_EMPTY,
    SOCKET_LISTENING
};

enum process_state {
    PROCESS_UNKNOWN,
    PROCESS_RUNNING,
    PROCESS_EXITED
};

enum inventory_state {
    INVENTORY_UNKNOWN,
    INVENTORY_FRESH,
    INVENTORY_CACHED
};

struct listener_evidence {
    bool local[MAX_SERVICES];
    bool group[MAX_SERVICES];
    bool attempted;
    enum socket_state listeners[MAX_SERVICES];
    enum process_state owners[MAX_SERVICES];
    enum inventory_state inventory;
    uint64_t sockets[MAX_SERVICES];
    uint64_t metrics_sockets[MAX_SERVICES];
    struct listener_scan v4, v6;
};

enum listener_kind {
    LISTENER_UNKNOWN,
    LISTENER_SPECIFIC,
    LISTENER_WILDCARD
};

struct service_cache {
    uint64_t due;
    char data[SERVICE_STATE];
    size_t saved;
    bool was_local;
    bool observed;
    bool rotated;
    bool retired;
    bool fresh_generation;
    enum listener_kind kind;
};

struct listener_state {
    struct listener_scan v4, v6;
    struct service_cache services[MAX_SERVICES];
};

enum service_presence {
    SERVICE_UNKNOWN,
    SERVICE_PRESENT,
    SERVICE_ABSENT,
    SERVICE_ABSENCE_CACHED
};

struct listener_plan {
    enum listener_kind kind[MAX_SERVICES];
    enum service_presence presence[MAX_SERVICES];
    bool selected[MAX_SERVICES];
    bool scrape[MAX_SERVICES];
};

enum engine_kind {
    ENGINE_NONE,
    ENGINE_VLLM,
    ENGINE_SGLANG,
    ENGINE_TENSORFOLD,
    ENGINE_LLAMACPP,
    ENGINE_OLLAMA,
    ENGINE_TRTLLM
};

enum process_role {
    PROCESS_OTHER,
    PROCESS_ENGINE,
    PROCESS_INTERPRETER,
    PROCESS_SHELL,
    PROCESS_WORKER,
    PROCESS_PROXY
};

struct process_name {
    enum process_role role;
    enum engine_kind kind;
};

enum candidate_flag {
    CANDIDATE_ENABLE_METRICS = 1,
    CANDIDATE_NO_SLOTS = 2,
    CANDIDATE_SLEEP_IDLE = 4
};

enum host_scope {
    HOST_ANY,
    HOST_LOOPBACK,
    HOST_WILDCARD,
    HOST_ADDRESS
};

struct start_command {
    enum engine_kind kind;
    enum host_scope scope;
    struct in6_addr host;
    uint16_t port;
    uint16_t coordination;
    uint16_t metrics_port;
    uint8_t flags;
    bool port_given;
    bool serving;
};

struct published_port {
    struct in6_addr host;
    struct in6_addr container;
    uint16_t host_port;
    uint16_t container_port;
};

struct listener {
    struct in6_addr address;
    uint32_t uid;
    uint16_t port;
};

struct listener_list {
    struct listener entries[64];
    size_t count;
    bool complete;
};

struct publication {
    char ip[INET6_ADDRSTRLEN];
    uint16_t port;
    bool wildcard;
};

struct candidate {
    char kind[12];
    char ip[INET6_ADDRSTRLEN];
    uint16_t port;
    uint16_t coordination;
    uint16_t metrics_port;
    uint8_t flags;
    bool container;
    bool on_link;
    bool wildcard;
    uint32_t pid;
    uint32_t parent;
    uint32_t inode;
    uint32_t checks;
    uint64_t started;
    struct publication others[MAX_PUBLICATIONS];
    size_t other_count;
};

struct service_origin {
    bool configured;
    bool duplicate;
    bool standard;
    bool settled;
    bool crowded;
    char kind[12];
    struct candidate engine;
    struct candidate owner;
    bool container_absent;
    struct candidate runners[MAX_RUNNERS];
    size_t runner_count;
    uint64_t sockets;
    uint64_t metrics_sockets;
    bool metrics_ready;
    uint64_t left;
};

struct service_registry {
    struct binding bindings[MAX_SERVICES];
    struct service_origin origins[MAX_SERVICES];
    struct listener_state listeners;
    size_t count;
};

struct group_claim {
    uint16_t port;
    enum engine_kind kind;
    bool heads;
};

const char *engine_kind_name(enum engine_kind kind);
struct process_name classify_name(const char *name, size_t length);
bool parse_start_command(const char *text, size_t size, struct start_command *out);
bool parse_published_port(const char *text, size_t size, struct published_port *out);
bool parse_listener(const char *line, struct listener *out);
size_t parse_local_addresses(const char *text, size_t size, struct in6_addr *out, size_t capacity);
bool uses_port(const struct start_command *command, uint16_t port);
const struct listener *select_listener(const struct start_command *command, uint32_t uid,
                                       const struct listener_list *listeners, bool container,
                                       const uint16_t *ignored, size_t ignored_count);
uint16_t reachable_metrics_port(const struct start_command *command, uint32_t uid,
                                const struct listener_list *listeners, bool container);
const struct published_port *find_published(const struct published_port *ports, size_t count,
                                            const struct in6_addr *container, uint16_t port);
void connect_address(const struct in6_addr *listening, char *out);
bool observe_engine(struct service_origin *origin, uint64_t current, uint64_t metrics, bool on_link);
size_t settle_candidates(struct candidate *candidates, const bool *port_given, size_t count, bool *ambiguous);
uint8_t port_workers(uint16_t port, const struct group_claim *claims, size_t count,
                     uint8_t confirmed, uint8_t possible);

bool scan_processes(uint64_t until);
enum process_state process_state(const struct candidate *process);
void locate_again(uint32_t pid);
size_t group_claims(struct group_claim *out, size_t capacity);
void present_workers(uint8_t *confirmed, uint8_t *possible);
size_t engine_candidates(struct candidate *out, size_t capacity);

uint64_t discovery_now(void);
void request_scan(void);
uint64_t completed_scans(void);
struct nlmsghdr;
enum socket_state listener_reply(const struct nlmsghdr *request, const struct nlmsghdr *reply,
                                 size_t bytes, uint64_t *identity);
struct listener_evidence inspect_links(const struct binding *bindings, size_t count,
                                       uint64_t deadline, uint64_t tick);
struct listener_plan select_listeners(struct listener_state *state, const struct binding *bindings,
                                      size_t count, const struct listener_evidence *evidence, uint64_t tick);
size_t register_binding(struct service_registry *registry, const char *ip, int family, uint16_t port);
void attach_engines(struct service_registry *registry, const struct candidate *candidates, size_t count,
                    uint64_t tick);
void confirm_services(struct service_registry *registry, struct listener_plan *plan,
                      const struct listener_evidence *evidence, const struct candidate *candidates, size_t count);
void set_retirement(struct service_cache *service, bool retired);
