#define _GNU_SOURCE
#include "discovery.h"

#include <curl/curl.h>
#include <fcntl.h>
#include <openssl/rand.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define MAX_TRANSFERS 24

struct transfer {
    CURL *request;
    size_t limit;
    size_t received;
    long status;
    bool interrupted;
    bool answered;
    char server[32];
    char body[262144];
};

struct resource {
    const char *path;
    size_t limit;
    const char *kinds[6];
};

enum target {
    TARGET_SERVICE,
    TARGET_METRICS,
    TARGET_RUNNER
};

static const struct resource resources[] = {
    {"/v1/models", 65536, {NULL}},
    {"/api/ps", 65536, {"ollama"}},
    {"/metrics", 262144, {"vllm", "nim-vllm", "sglang", "nim-sglang", "tensorfold", "ollama"}},
    {"/v1/metrics", 262144, {"vllm", "nim-vllm", "sglang", "nim-sglang"}},
    {"/prometheus/metrics", 262144, {"trtllm"}},
    {"/v1/loads", 262144, {"sglang", "nim-sglang"}},
    {"/slots", 262144, {"llamacpp", "ollama"}}
};

static struct service_registry registry;
static struct listener_plan plan;
static struct transfer transfers[MAX_TRANSFERS];
static CURLM *multi;
static uint64_t sockets[MAX_SERVICES];
static uint64_t attached;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static bool started, pending;
static uint64_t tick, deadline;

uint64_t discovery_now(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}

uint64_t agent_discovery_config(char *out, size_t capacity) {
    int fd = open("/etc/cendele/agent.json", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return 0;
    struct stat status;
    ssize_t size = 0;
    if (fstat(fd, &status) == 0 && S_ISREG(status.st_mode) && status.st_size > 0 &&
        (uint64_t)status.st_size <= capacity) {
        size = read(fd, out, capacity);
        if (size != status.st_size) size = 0;
    }
    close(fd);
    return size > 0 ? (uint64_t)size : 0;
}

static bool canonical_address(const char *text, size_t length, char *out, int *family) {
    char ip[INET6_ADDRSTRLEN] = {0};
    if (!length || length >= sizeof ip || memchr(text, 0, length)) return false;
    memcpy(ip, text, length);
    struct in_addr v4;
    struct in6_addr v6;
    *family = AF_INET;
    if (inet_pton(AF_INET6, ip, &v6) == 1) {
        if (!IN6_IS_ADDR_V4MAPPED(&v6)) {
            *family = AF_INET6;
            return !IN6_IS_ADDR_UNSPECIFIED(&v6) && !IN6_IS_ADDR_MULTICAST(&v6) &&
                !IN6_IS_ADDR_LINKLOCAL(&v6) && inet_ntop(AF_INET6, &v6, out, INET6_ADDRSTRLEN);
        }
        memcpy(&v4, v6.s6_addr + 12, sizeof v4);
    } else if (inet_pton(AF_INET, ip, &v4) != 1) return false;
    return v4.s_addr && !IN_MULTICAST(ntohl(v4.s_addr)) && v4.s_addr != INADDR_BROADCAST &&
        inet_ntop(AF_INET, &v4, out, INET6_ADDRSTRLEN);
}

void agent_bind_service(const char *text, size_t length, uint64_t port, const char *kind, size_t kind_length) {
    char ip[INET6_ADDRSTRLEN];
    int family;
    if (!port || port > 65535 || !canonical_address(text, length, ip, &family)) return;
    const bool standard = !registry.count;
    size_t index = register_binding(&registry, ip, family, (uint16_t)port);
    if (index == MAX_SERVICES) return;
    struct service_origin *origin = &registry.origins[index];
    origin->configured = true;
    origin->standard = standard;
    if (kind_length < sizeof origin->kind) memcpy(origin->kind, kind, kind_length);
}

static size_t append_body(char *data, size_t size, size_t n, void *target) {
    struct transfer *t = target;
    size_t bytes = size * n;
    if (bytes > t->limit - t->received || memchr(data, 0, bytes)) return 0;
    memcpy(t->body + t->received, data, bytes);
    t->received += bytes;
    return bytes;
}

static void release(struct transfer *t) {
    if (t->request) {
        curl_multi_remove_handle(multi, t->request);
        curl_easy_cleanup(t->request);
    }
    memset(t->body, 0, t->received);
    t->request = NULL;
    t->received = 0;
    t->answered = false;
}

static bool enqueue(struct transfer *t, const char *ip, uint16_t port, bool on_link, const struct resource *resource) {
    char url[128];
    snprintf(url, sizeof url, strchr(ip, ':') ? "http://[%s]:%u%s" : "http://%s:%u%s", ip, port, resource->path);
    t->limit = resource->limit;
    CURL *r = t->request = curl_easy_init();
    return r && !curl_easy_setopt(r, CURLOPT_URL, url) &&
        !curl_easy_setopt(r, CURLOPT_PROTOCOLS_STR, "http") &&
        !curl_easy_setopt(r, CURLOPT_PROXY, "") &&
        !curl_easy_setopt(r, CURLOPT_FOLLOWLOCATION, 0L) &&
        !curl_easy_setopt(r, CURLOPT_NOSIGNAL, 1L) &&
        (on_link || !curl_easy_setopt(r, CURLOPT_INTERFACE, ip)) &&
        !curl_easy_setopt(r, CURLOPT_CONNECTTIMEOUT_MS, 80L) &&
        !curl_easy_setopt(r, CURLOPT_TIMEOUT_MS, 180L) &&
        !curl_easy_setopt(r, CURLOPT_MAXFILESIZE_LARGE, (curl_off_t)t->limit) &&
        !curl_easy_setopt(r, CURLOPT_WRITEFUNCTION, append_body) &&
        !curl_easy_setopt(r, CURLOPT_WRITEDATA, t) &&
        !curl_easy_setopt(r, CURLOPT_PRIVATE, t) &&
        curl_multi_add_handle(multi, r) == CURLM_OK;
}

static void check_engines(struct listener_evidence *evidence) {
    for (size_t i = 0; i < registry.count; ++i) {
        struct service_origin *origin = &registry.origins[i];
        uint64_t current = sockets[i] = evidence->sockets[i];
        if (origin->owner.pid) evidence->owners[i] = process_state(&origin->owner);
        if (!origin->engine.pid) continue;
        if (evidence->owners[i] == PROCESS_RUNNING &&
            observe_engine(origin, current, evidence->metrics_sockets[i], registry.bindings[i].on_link)) continue;
        locate_again(origin->engine.pid);
        origin->engine.pid = 0;
        origin->left = tick;
        request_scan();
    }
}

static void inspect(void) {
    struct candidate candidates[64];
    if (attached != completed_scans()) {
        attached = completed_scans();
        attach_engines(&registry, candidates, engine_candidates(candidates, 64), tick);
    }
    struct listener_evidence evidence = inspect_links(registry.bindings, registry.count, deadline, tick);
    plan = select_listeners(&registry.listeners, registry.bindings, registry.count, &evidence, tick);
    check_engines(&evidence);
    size_t count = evidence.inventory == INVENTORY_FRESH ? engine_candidates(candidates, 64) : 0;
    confirm_services(&registry, &plan, &evidence, candidates, count);
}

static void *collect(void *unused) {
    (void)unused;
    pthread_mutex_lock(&lock);
    for (;;) {
        while (!pending) pthread_cond_wait(&changed, &lock);
        pthread_mutex_unlock(&lock);
        inspect();
        pthread_mutex_lock(&lock);
        pending = false;
        pthread_cond_signal(&changed);
    }
}

void agent_discover(uint64_t current, uint64_t budget) {
    pthread_mutex_lock(&lock);
    if (!started) {
        pthread_t collector;
        started = pthread_create(&collector, NULL, collect, NULL) == 0 && pthread_detach(collector) == 0;
    }
    if (started && !pending) {
        tick = current;
        deadline = discovery_now() + (budget < 240000000 ? budget : 240000000);
        pending = true;
        pthread_cond_signal(&changed);
    }
    pthread_mutex_unlock(&lock);
}

bool agent_discovery_ready(uint64_t current, uint64_t budget) {
    uint64_t until = discovery_now() + budget;
    pthread_mutex_lock(&lock);
    if (until > deadline) until = deadline;
    struct timespec end = {until / 1000000000, until % 1000000000};
    while (pending && !pthread_cond_clockwait(&changed, &lock, CLOCK_MONOTONIC, &end)) continue;
    bool ready = started && !pending && tick == current;
    pthread_mutex_unlock(&lock);
    return ready;
}

static uint64_t process_key(const struct candidate *process) {
    uint64_t value = (process->started ^ (uint64_t)process->pid << 40) * 0x9e3779b97f4a7c15;
    return value ^ value >> 32;
}

static void append(char *out, size_t capacity, size_t *size, const char *format, ...) {
    va_list values;
    if (*size >= capacity) return;
    va_start(values, format);
    int n = vsnprintf(out + *size, capacity - *size, format, values);
    va_end(values);
    *size = n < 0 ? capacity : *size + (size_t)n;
}

static const char *json_flag(bool value) {
    return value ? "true" : "false";
}

uint64_t agent_service_source(uint64_t index, char *out, size_t capacity) {
    if (index >= registry.count) return 0;
    struct service_origin *origin = &registry.origins[index];
    const struct candidate *engine = &origin->engine;
    const struct service_cache *service = &registry.listeners.services[index];
    enum service_presence presence = plan.presence[index];
    size_t size = 0;
    append(out, capacity, &size,
           "{\"endpoint\":\"%s\",\"selected\":%s,\"due\":%s,\"rotated\":%s,\"automatic\":%s,\"standard\":%s,\"kind\":\"%s\"",
           registry.bindings[index].endpoint, json_flag(plan.selected[index]), json_flag(plan.scrape[index]),
           json_flag(service->rotated), json_flag(!origin->configured),
           json_flag(origin->standard), origin->kind);
    append(out, capacity, &size,
           ",\"absent\":%s,\"absence_cached\":%s,\"present\":%s,\"retired\":%s,\"fresh_generation\":%s",
           json_flag(presence == SERVICE_ABSENT || presence == SERVICE_ABSENCE_CACHED),
           json_flag(presence == SERVICE_ABSENCE_CACHED), json_flag(presence == SERVICE_PRESENT),
           json_flag(service->retired), json_flag(service->fresh_generation));
    if (sockets[index]) append(out, capacity, &size, ",\"sockets\":\"%llx\"", (unsigned long long)sockets[index]);
    if (engine->pid) {
        append(out, capacity, &size,
               ",\"process\":\"%s\",\"key\":\"%llx\",\"contained\":%s,\"slots_off\":%s,\"sleeps\":%s,"
               "\"metrics_port\":%s,\"metrics_lost\":%s,\"coordination\":%u,\"crowded\":%s,\"runners\":[",
               engine->kind, (unsigned long long)process_key(engine), json_flag(engine->container),
               json_flag(engine->flags & CANDIDATE_NO_SLOTS), json_flag(engine->flags & CANDIDATE_SLEEP_IDLE),
               json_flag(origin->metrics_ready),
               json_flag(engine->metrics_port && !origin->metrics_ready), engine->coordination, json_flag(origin->crowded));
        for (size_t i = 0; i < origin->runner_count; ++i) {
            struct candidate *runner = &origin->runners[i];
            const bool readable = !(runner->flags & (CANDIDATE_NO_SLOTS | CANDIDATE_SLEEP_IDLE)) &&
                process_state(runner) == PROCESS_RUNNING;
            append(out, capacity, &size, "%s{\"key\":\"%llx\",\"readable\":%s}", i ? "," : "",
                   (unsigned long long)process_key(runner), json_flag(readable));
        }
        append(out, capacity, &size, "]");
    }
    append(out, capacity, &size, "}");
    return size < capacity ? size : 0;
}

uint64_t agent_service_cache(uint64_t index, char *out, size_t capacity) {
    if (index >= registry.count) return 0;
    const struct service_cache *service = &registry.listeners.services[index];
    if (service->saved > capacity) return service->saved;
    memcpy(out, service->data, service->saved);
    return service->saved;
}

void agent_save_service(uint64_t index, const char *data, size_t length, uint64_t due,
                        bool observed, bool available, bool retired) {
    if (index >= registry.count || length > SERVICE_STATE) return;
    struct service_cache *service = &registry.listeners.services[index];
    memcpy(service->data, data, length);
    service->saved = length;
    service->observed = observed;
    set_retirement(service, retired);
    if (available) service->rotated = false;
    if (!observed) service->kind = LISTENER_UNKNOWN;
    else if (plan.kind[index] != LISTENER_UNKNOWN && (available || service->kind == LISTENER_UNKNOWN)) {
        service->kind = plan.kind[index];
    }
    if (service->due <= tick || (observed && due < service->due)) service->due = due;
}

static bool serves(const struct resource *resource, const char *kind, size_t length) {
    if (!resource->kinds[0]) return true;
    for (size_t i = 0; i < sizeof resource->kinds / sizeof *resource->kinds && resource->kinds[i]; ++i) {
        if (strlen(resource->kinds[i]) == length && !memcmp(resource->kinds[i], kind, length)) return true;
    }
    return false;
}

static bool closed_slots(const struct candidate *process) {
    return !process->pid || process->flags & (CANDIDATE_NO_SLOTS | CANDIDATE_SLEEP_IDLE);
}

uint64_t agent_request(uint64_t index, uint64_t target, const char *path, size_t length,
                       const char *kind, size_t kind_length) {
    const struct resource *resource = NULL;
    for (size_t i = 0; i < sizeof resources / sizeof *resources; ++i) {
        if (strlen(resources[i].path) == length && !memcmp(resources[i].path, path, length)) resource = &resources[i];
    }
    if (!resource || index >= registry.count || !plan.selected[index] || !serves(resource, kind, kind_length)) return 0;
    const bool slots = !strcmp(resource->path, "/slots");
    if ((target == TARGET_METRICS && strcmp(resource->path, "/metrics")) || (target >= TARGET_RUNNER && !slots)) return 0;
    const struct binding *binding = &registry.bindings[index];
    const struct service_origin *origin = &registry.origins[index];
    const char *ip = binding->ip;
    uint16_t port = binding->port;
    if (target == TARGET_SERVICE && slots && closed_slots(&origin->engine)) return 0;
    if (target == TARGET_METRICS) {
        if (!origin->metrics_ready) return 0;
        ip = origin->engine.ip;
        port = origin->engine.metrics_port;
    } else if (target >= TARGET_RUNNER) {
        size_t runner = target - TARGET_RUNNER;
        if (runner >= origin->runner_count || closed_slots(&origin->runners[runner])) return 0;
        ip = origin->runners[runner].ip;
        port = origin->runners[runner].port;
    }
    if (!port || (!multi && !(multi = curl_multi_init()))) return 0;
    for (size_t i = 0; i < MAX_TRANSFERS; ++i) {
        struct transfer *t = &transfers[i];
        if (t->request || t->answered) continue;
        if (enqueue(t, ip, port, binding->on_link, resource)) return i + 1;
        release(t);
        return 0;
    }
    return 0;
}

static uint64_t accept_answer(CURL *request, CURLcode result) {
    struct transfer *t = NULL;
    struct curl_header *server;
    curl_easy_getinfo(request, CURLINFO_PRIVATE, &t);
    long code = 0;
    curl_easy_getinfo(request, CURLINFO_RESPONSE_CODE, &code);
    t->status = result == CURLE_OK ? code : 0;
    t->interrupted = result != CURLE_OK && code > 0;
    t->server[0] = 0;
    if (t->status == 200 && curl_easy_header(request, "Server", 0, CURLH_HEADER, -1, &server) == CURLHE_OK) {
        snprintf(t->server, sizeof t->server, "%s", server->value);
    }
    if (t->status == 200) {
        curl_multi_remove_handle(multi, request);
        curl_easy_cleanup(request);
        t->request = NULL;
        t->answered = true;
    } else release(t);
    return (uint64_t)(t - transfers) + 1;
}

uint64_t agent_next_answer(uint64_t budget) {
    const uint64_t until = discovery_now() + budget;
    int running = 0, remaining;
    while (multi && curl_multi_perform(multi, &running) == CURLM_OK) {
        CURLMsg *message;
        while ((message = curl_multi_info_read(multi, &remaining))) {
            if (message->msg == CURLMSG_DONE) return accept_answer(message->easy_handle, message->data.result);
        }
        uint64_t now = discovery_now();
        if (!running || now >= until ||
            curl_multi_poll(multi, NULL, 0, (int)((until - now) / 1000000), NULL) != CURLM_OK) break;
    }
    return 0;
}

uint64_t agent_answer_status(uint64_t ticket) {
    return ticket && ticket <= MAX_TRANSFERS ? (uint64_t)transfers[ticket - 1].status : 0;
}

bool agent_answer_interrupted(uint64_t ticket) {
    if (!ticket || ticket > MAX_TRANSFERS) return false;
    const struct transfer *t = &transfers[ticket - 1];
    if (!t->request) return t->interrupted;
    long code = 0;
    return curl_easy_getinfo(t->request, CURLINFO_RESPONSE_CODE, &code) == CURLE_OK && code > 0;
}

uint64_t agent_answer_server(uint64_t ticket, char *out, size_t capacity) {
    if (!ticket || ticket > MAX_TRANSFERS) return 0;
    size_t length = strlen(transfers[ticket - 1].server);
    if (length > capacity) return 0;
    memcpy(out, transfers[ticket - 1].server, length);
    return length;
}

uint64_t agent_answer_body(uint64_t ticket, char *out, size_t capacity) {
    if (!ticket || ticket > MAX_TRANSFERS || !transfers[ticket - 1].answered) return 0;
    struct transfer *t = &transfers[ticket - 1];
    const size_t length = t->received;
    if (length > capacity) return length;
    memcpy(out, t->body, length);
    release(t);
    return length;
}

void agent_finish_requests(void) {
    for (size_t i = 0; i < MAX_TRANSFERS; ++i) release(&transfers[i]);
    if (multi) curl_multi_cleanup(multi);
    multi = NULL;
}

uint64_t agent_run_id(char *out, size_t capacity) {
    unsigned char bytes[16];
    if (capacity < 32 || RAND_bytes(bytes, sizeof bytes) != 1) return 0;
    const char *hex = "0123456789abcdef";
    for (size_t i = 0; i < sizeof bytes; ++i) {
        out[i*2] = hex[bytes[i] >> 4];
        out[i*2+1] = hex[bytes[i] & 15];
    }
    return 32;
}
