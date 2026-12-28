#define _GNU_SOURCE
#include "discovery.h"

#include <curl/curl.h>
#include <fcntl.h>
#include <openssl/rand.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

enum {
    LISTENER_UNKNOWN = 0,
    LISTENER_SPECIFIC = 1,
    LISTENER_WILDCARD = 2
};

struct source {
    uint64_t due;
    char cache[8192];
    size_t saved;
    bool was_local;
    bool observed;
    bool rotated;
    uint8_t listener_kind;
    bool refresh;
    CURL *request;
    size_t limit;
    size_t received;
    bool accepted;
    char body[262144];
};

static struct source sources[MAX_SERVICES];
static struct binding bindings[MAX_SERVICES];
static size_t count;
static pthread_t collector;
static bool busy;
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

void agent_bind_service(const char *text, size_t length, uint64_t port) {
    char ip[INET6_ADDRSTRLEN] = {0};
    if (count == MAX_SERVICES || !port || port > 65535 ||
        !length || length >= sizeof ip || memchr(text, 0, length)) return;
    memcpy(ip, text, length);
    struct binding *b = &bindings[count];
    struct in_addr v4;
    struct in6_addr v6;
    if (inet_pton(AF_INET6, ip, &v6) == 1 && !IN6_IS_ADDR_V4MAPPED(&v6)) {
        if (IN6_IS_ADDR_UNSPECIFIED(&v6) || IN6_IS_ADDR_MULTICAST(&v6) ||
            IN6_IS_ADDR_LINKLOCAL(&v6) || !inet_ntop(AF_INET6, &v6, b->ip, sizeof b->ip)) return;
        b->family = AF_INET6;
    } else {
        if (inet_pton(AF_INET6, ip, &v6) == 1) memcpy(&v4, v6.s6_addr + 12, sizeof v4);
        else if (inet_pton(AF_INET, ip, &v4) != 1) return;
        if (!v4.s_addr || IN_MULTICAST(ntohl(v4.s_addr)) || v4.s_addr == INADDR_BROADCAST ||
            !inet_ntop(AF_INET, &v4, b->ip, sizeof b->ip)) return;
        b->family = AF_INET;
    }
    b->port = port;
    snprintf(b->endpoint, sizeof b->endpoint, b->family == AF_INET6 ? "[%s]:%u" : "%s:%u",
             b->ip, b->port);
    for (size_t i = 0; i < count; ++i) {
        if (!strcmp(bindings[i].endpoint, b->endpoint)) return;
    }
    ++count;
}

static size_t append_body(char *data, size_t size, size_t n, void *target) {
    struct source *s = target;
    size_t bytes = size * n;
    if (bytes > s->limit - s->received || memchr(data, 0, bytes)) return 0;
    memcpy(s->body + s->received, data, bytes);
    s->received += bytes;
    return bytes;
}

static bool enqueue(CURLM *multi, struct source *s, struct binding *b, bool inventory) {
    char url[128];
    snprintf(url, sizeof url, "http://%s/%s", b->endpoint, inventory ? "v1/models" : "metrics");
    s->limit = inventory ? 65536 : sizeof s->body;
    CURL *r = s->request = curl_easy_init();
    return r && !curl_easy_setopt(r, CURLOPT_URL, url) &&
        !curl_easy_setopt(r, CURLOPT_PROTOCOLS_STR, "http") &&
        !curl_easy_setopt(r, CURLOPT_PROXY, "") &&
        !curl_easy_setopt(r, CURLOPT_FOLLOWLOCATION, 0L) &&
        !curl_easy_setopt(r, CURLOPT_NOSIGNAL, 1L) &&
        !curl_easy_setopt(r, CURLOPT_INTERFACE, b->ip) &&
        !curl_easy_setopt(r, CURLOPT_CONNECTTIMEOUT_MS, 80L) &&
        !curl_easy_setopt(r, CURLOPT_TIMEOUT_MS, 180L) &&
        !curl_easy_setopt(r, CURLOPT_MAXFILESIZE_LARGE, (curl_off_t)s->limit) &&
        !curl_easy_setopt(r, CURLOPT_WRITEFUNCTION, append_body) &&
        !curl_easy_setopt(r, CURLOPT_WRITEDATA, s) &&
        !curl_easy_setopt(r, CURLOPT_PRIVATE, s) &&
        curl_multi_add_handle(multi, r) == CURLM_OK;
}

static void clear_source(struct source *s) {
    if (s->observed) s->rotated = true;
    if (s->saved) memset(s->cache, 0, s->saved);
    s->saved = 0;
    s->due = 0;
    s->observed = false;
    s->listener_kind = LISTENER_UNKNOWN;
}

static void handoff_wildcard(struct source *s, struct source *rep) {
    rep->due = 0;
    if (!rep->observed && s->saved) {
        memcpy(rep->cache, s->cache, s->saved);
        rep->saved = s->saved;
        rep->observed = true;
        rep->listener_kind = LISTENER_WILDCARD;
    }
}

static void acquire(bool inventory, uint64_t until) {
    CURLM *multi = curl_multi_init();
    if (!inventory) {
        for (size_t i = 0; i < count; ++i) {
            struct source *s = &sources[i];
            struct binding *b = &bindings[i];
            if (b->local && !s->was_local) s->due = 0;
            s->was_local = b->local;
            if (b->duplicate || !b->local || !b->wildcard_known) continue;
            if (s->listener_kind == LISTENER_SPECIFIC && b->wildcard) clear_source(s);
        }
        for (size_t i = 0; i < count; ++i) {
            struct source *s = &sources[i];
            struct binding *b = &bindings[i];
            if (b->duplicate || !b->local || !b->wildcard_known) continue;
            if (s->listener_kind == LISTENER_WILDCARD && b->specific) {
                if (s->observed && b->handoff_to < count) handoff_wildcard(s, &sources[b->handoff_to]);
                clear_source(s);
            }
        }
        for (size_t i = 0; i < count; ++i) {
            struct source *s = &sources[i];
            struct binding *b = &bindings[i];
            if (!b->duplicate) continue;
            if (!b->local && s->listener_kind == LISTENER_SPECIFIC) continue;
            if (s->observed && b->duplicate_of < count) {
                struct source *rep = &sources[b->duplicate_of];
                if (s->listener_kind != LISTENER_SPECIFIC) handoff_wildcard(s, rep);
                else if (!rep->observed) rep->due = 0;
            }
            clear_source(s);
        }
    }
    for (size_t i = 0; i < count; ++i) {
        struct source *s = &sources[i];
        struct binding *b = &bindings[i];
        if (s->received) memset(s->body, 0, s->received);
        s->received = 0;
        s->accepted = false;
        bool requested = inventory ? s->refresh : tick >= s->due;
        s->refresh = false;
        if (requested && multi && b->local && !b->duplicate && !enqueue(multi, s, b, inventory)) {
            curl_easy_cleanup(s->request);
            s->request = NULL;
        }
    }
    if (!multi) return;
    int running = 0;
    while (discovery_now() < until) {
        if (curl_multi_perform(multi, &running) != CURLM_OK || !running) break;
        uint64_t now = discovery_now();
        if (now >= until || curl_multi_poll(multi, NULL, 0, (int)((until - now) / 1000000), NULL)) break;
    }
    CURLMsg *message;
    int remaining;
    while ((message = curl_multi_info_read(multi, &remaining))) {
        if (message->msg != CURLMSG_DONE || message->data.result != CURLE_OK) continue;
        long status;
        struct source *s;
        if (!curl_easy_getinfo(message->easy_handle, CURLINFO_PRIVATE, &s) &&
            !curl_easy_getinfo(message->easy_handle, CURLINFO_RESPONSE_CODE, &status) &&
            status == 200) {
            s->accepted = true;
        }
    }
    for (size_t i = 0; i < count; ++i) {
        CURL *r = sources[i].request;
        if (!r) continue;
        curl_multi_remove_handle(multi, r);
        curl_easy_cleanup(r);
        sources[i].request = NULL;
        if (!sources[i].accepted) {
            memset(sources[i].body, 0, sources[i].received);
            sources[i].received = 0;
        }
    }
    curl_multi_cleanup(multi);
}

static void *read_metrics(void *unused) {
    (void)unused;
    inspect_links(bindings, count, deadline, tick);
    acquire(false, deadline);
    return NULL;
}

void agent_discover(uint64_t current, uint64_t budget) {
    if (busy && pthread_tryjoin_np(collector, NULL)) return;
    tick = current;
    deadline = discovery_now() + (budget < 240000000 ? budget : 240000000);
    busy = pthread_create(&collector, NULL, read_metrics, NULL) == 0;
}

bool agent_discovery_ready(uint64_t current, uint64_t budget) {
    if (!busy || current != tick) return false;
    uint64_t until = discovery_now() + budget;
    if (until > deadline) until = deadline;
    struct timespec end = {until / 1000000000, until % 1000000000};
    if (pthread_clockjoin_np(collector, NULL, CLOCK_MONOTONIC, &end)) return false;
    busy = false;
    return true;
}

uint64_t agent_endpoint(uint64_t index, char *out, size_t capacity) {
    if (index >= count) return 0;
    const char *endpoint = bindings[index].endpoint;
    size_t length = strlen(endpoint);
    if (length > capacity) return 0;
    memcpy(out, endpoint, length);
    return length;
}

uint64_t agent_service_cache(uint64_t index, char *out, size_t capacity) {
    if (index >= count || sources[index].saved > capacity) return 0;
    memcpy(out, sources[index].cache, sources[index].saved);
    return sources[index].saved;
}

bool agent_service_rotated(uint64_t index) {
    return index < count && sources[index].rotated;
}

void agent_save_service(uint64_t index, const char *data, size_t length, uint64_t due,
                        bool observed, bool available) {
    if (index >= count || length > sizeof sources[index].cache) return;
    struct source *s = &sources[index];
    memcpy(s->cache, data, length);
    s->saved = length;
    s->observed = observed;
    if (available) s->rotated = false;
    if (!observed) {
        s->listener_kind = LISTENER_UNKNOWN;
    } else if (bindings[index].wildcard_known &&
               (available || s->listener_kind == LISTENER_UNKNOWN)) {
        if (bindings[index].wildcard) s->listener_kind = LISTENER_WILDCARD;
        else if (bindings[index].specific) s->listener_kind = LISTENER_SPECIFIC;
    }
    if (s->due <= tick) s->due = due;
}

uint64_t agent_local_read(uint64_t index, char *out, size_t capacity) {
    if (index >= count || !sources[index].accepted) return 0;
    struct source *s = &sources[index];
    if (s->received > capacity) return s->received;
    memcpy(out, s->body, s->received);
    memset(s->body, 0, s->received);
    uint64_t length = s->received;
    s->received = 0;
    return length;
}

void agent_request_models(uint64_t index) {
    if (index < count) sources[index].refresh = true;
}

void agent_refresh_models(uint64_t budget) {
    acquire(true, discovery_now() + (budget < 180000000 ? budget : 180000000));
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
