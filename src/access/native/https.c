#include "hub.h"
#include <ctype.h>
#include <event2/buffer.h>
#include <event2/bufferevent_ssl.h>
#include <event2/event.h>
#include <event2/http.h>
#include <event2/keyvalq_struct.h>
#include <fcntl.h>
#include <signal.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static const size_t snapshot_budget = 16 * 1024 * 1024;
static size_t queued_snapshots;
static struct event_base *loop;
static struct evhttp_request *request;
static struct evkeyvalq form;
static char token[TOKEN_LENGTH + 1];

static struct bufferevent *accept_https(struct event_base *base, void *unused) {
    (void)unused;
    SSL *ssl = SSL_new(identity.context);
    if (!ssl) return NULL;
    struct bufferevent *stream = bufferevent_openssl_socket_new(
        base, -1, ssl, BUFFEREVENT_SSL_ACCEPTING, BEV_OPT_CLOSE_ON_FREE);
    if (!stream) SSL_free(ssl);
    return stream;
}

static const char *input(const char *name) {
    return evhttp_find_header(evhttp_request_get_input_headers(request), name);
}

static void output(const char *name, const char *value) {
    evhttp_add_header(evhttp_request_get_output_headers(request), name, value);
}

static bool unique_header(const char *name, size_t limit) {
    bool found = false;
    struct evkeyvalq *headers = evhttp_request_get_input_headers(request);
    for (struct evkeyval *h = headers->tqh_first; h; h = h->next.tqe_next) {
        if (strcasecmp(name, h->key)) continue;
        if (found || !h->value[0] || strlen(h->value) > limit) return false;
        for (const unsigned char *c = (const unsigned char *)h->value; *c; ++c) {
            if (*c < 32 || *c > 126) return false;
        }
        found = true;
    }
    return true;
}

static void incoming(struct evhttp_request *received, void *unused) {
    (void)unused;
    request = received;
    output("Cache-Control", "no-store");
    output("X-Content-Type-Options", "nosniff");
    output("Referrer-Policy", "same-origin");
    output("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'");
    const char *target = evhttp_request_get_uri(received);
    if (!target || target[0] != '/' || !evhttp_request_get_evhttp_uri(received) ||
        !unique_header("Origin", 288) || !unique_header("Host", 272) ||
        !unique_header("Cookie", 8192) || !unique_header("Content-Type", 256) ||
        !unique_header("Authorization", 4096)) {
        evhttp_send_reply(request, 403, NULL, NULL);
        request = NULL;
        return;
    }
    memset(&form, 0, sizeof form);
    form.tqh_last = &form.tqh_first;
    event_base_loopbreak(loop);
}

static void tick(evutil_socket_t fd, short events, void *unused) {
    (void)fd;
    (void)events;
    (void)unused;
#ifdef CENDELE_TESTING
    if (access(HUB_DB ".waiting", F_OK) == 0) {
        unlink(HUB_DB ".tick");
        return;
    }
#endif
    event_base_loopbreak(loop);
}

bool hub_start(void) {
    signal(SIGPIPE, SIG_IGN);
    loop = event_base_new();
    if (!loop) return false;
    struct evhttp *server = evhttp_new(loop);
    if (!server) return false;
    evhttp_set_timeout(server, 10);
    evhttp_set_max_headers_size(server, 16384);
    evhttp_set_max_body_size(server, 65536);
    evhttp_set_allowed_methods(server, EVHTTP_REQ_GET | EVHTTP_REQ_POST);
    evhttp_set_bevcb(server, accept_https, NULL);
    evhttp_set_gencb(server, incoming, NULL);
    struct event *timer = event_new(loop, -1, EV_PERSIST, tick, NULL);
    struct timeval interval = { .tv_sec = 1 };
    return timer && event_add(timer, &interval) == 0 &&
           (evhttp_bind_socket(server, "::", 8443) == 0 || evhttp_bind_socket(server, "0.0.0.0", 8443) == 0);
}

int32_t hub_next(void) {
    if (request) return 0;
    struct timespec before, after;
    bool timed = clock_gettime(CLOCK_MONOTONIC, &before) == 0;
    if (event_base_dispatch(loop) != 0) return 0;
    if (timed && clock_gettime(CLOCK_MONOTONIC, &after) == 0) {
        uint64_t start = (uint64_t)before.tv_sec * 1000ULL + (uint64_t)before.tv_nsec / 1000000ULL;
        uint64_t finish = (uint64_t)after.tv_sec * 1000ULL + (uint64_t)after.tv_nsec / 1000000ULL;
        if (finish > start) hub_database_idle(finish - start);
    }
    return request ? 1 : 2;
}

const char *client_address(void) {
    char *address = NULL;
    ev_uint16_t port;
    evhttp_connection_get_peer(evhttp_request_get_connection(request), &address, &port);
    return address ? address : "";
}

const char *cookie_value(bool login) {
    const char *name = login ? "__Host-cendele-login=" : "__Host-cendele=";
    const char *cookies = input("Cookie");
    size_t length = strlen(name);
    bool found = false;
    while (cookies && *cookies) {
        cookies += strspn(cookies, " \t;");
        size_t size = strcspn(cookies, ";");
        if (size >= length && !memcmp(cookies, name, length)) {
            if (found || size != length + TOKEN_LENGTH) return NULL;
            memcpy(token, cookies + length, TOKEN_LENGTH);
            if (strspn(token, "0123456789abcdef") != TOKEN_LENGTH) return NULL;
            found = true;
        }
        cookies += size;
    }
    return found ? token : NULL;
}

void set_cookie(bool login, const char *value, int64_t lifetime) {
    char header[200];
    snprintf(header, sizeof header, "__Host-cendele%s=%s; Path=/; Max-Age=%ld; Secure; HttpOnly; SameSite=Strict",
             login ? "-login" : "", value, (long)lifetime);
    output("Set-Cookie", header);
}

bool hub_form(void) {
    const char *content = input("Content-Type");
    const char *type = "application/x-www-form-urlencoded";
    size_t prefix = strlen(type);
    if (!content || strncasecmp(content, type, prefix) || (content[prefix] && content[prefix] != ';')) return false;
    struct evbuffer *body = evhttp_request_get_input_buffer(request);
    size_t length = evbuffer_get_length(body);
    if (!length || length > 8192) return false;
    char data[8193];
    if (evbuffer_copyout(body, data, length) != (ssize_t)length || memchr(data, 0, length)) return false;
    data[length] = 0;
    for (size_t i = 0; i < length; ++i) {
        if (data[i] == '%' && (i + 2 >= length || !isxdigit((unsigned char)data[i+1]) ||
            !isxdigit((unsigned char)data[i+2]) || (data[i+1] == '0' && data[i+2] == '0'))) return false;
    }
    bool parsed = evhttp_parse_query_str(data, &form) == 0;
    OPENSSL_cleanse(data, length);
    return parsed;
}

const char *form_value(const char *name) {
    const char *value = NULL;
    for (struct evkeyval *field = form.tqh_first; field; field = field->next.tqe_next) {
        if (!strcmp(field->key, name)) {
            if (value) return NULL;
            value = field->value;
        }
    }
    return value;
}

static const char *read_text(const char *name) {
    if (!strcmp(name, "name")) return identity.authority;
    if (!strcmp(name, "fingerprint")) return identity.fingerprint;
    if (!strcmp(name, "csrf")) return csrf_token();
    if (!strcmp(name, "host")) return input("Host");
    if (!strcmp(name, "origin")) return input("Origin");
    if (!strcmp(name, "authorization")) return input("Authorization");
    if (!strcmp(name, "method")) return evhttp_request_get_command(request) == EVHTTP_REQ_POST ? "POST" : "GET";
    if (!strcmp(name, "path")) return evhttp_uri_get_path(evhttp_request_get_evhttp_uri(request));
    if (!strcmp(name, "query")) return evhttp_uri_get_query(evhttp_request_get_evhttp_uri(request));
    if (!strncmp(name, "form.", 5)) return form_value(name + 5);
    return NULL;
}

static bool copy_text(char *out, size_t capacity, const char *value, size_t length) {
    if (length >= capacity || !length || memchr(value, 0, length)) return false;
    memcpy(out, value, length);
    out[length] = 0;
    return true;
}

uint64_t hub_read(const char *key, size_t length, char *out, size_t capacity) {
    char name[128];
    if (!copy_text(name, sizeof name, key, length)) return 0;
    if (!strcmp(name, "body")) {
        struct evbuffer *body = evhttp_request_get_input_buffer(request);
        size_t size = evbuffer_get_length(body);
        if (size > capacity) return size;
        return evbuffer_copyout(body, out, size) == (ssize_t)size ? size : 0;
    }
    const char *value = read_text(name);
    if (!value) return 0;
    size_t size = strlen(value);
    if (size && size <= capacity) memcpy(out, value, size);
    return size;
}

void hub_header(const char *key, size_t key_length, const char *value, size_t value_length) {
    char name[128], text[2049];
    if (copy_text(name, sizeof name, key, key_length) && copy_text(text, sizeof text, value, value_length) &&
        !strpbrk(name, "\r\n:") && !strpbrk(text, "\r\n")) output(name, text);
}

static void send_response(int32_t status, const char *type, struct evbuffer *body) {
    output("Content-Type", type);
    evhttp_send_reply(request, status, NULL, body);
    for (struct evkeyval *field = form.tqh_first; field; field = field->next.tqe_next) {
        OPENSSL_cleanse(field->value, strlen(field->value));
    }
    evhttp_clear_headers(&form);
    request = NULL;
}

static void release_snapshot(const void *data, size_t length, void *owner) {
    (void)data;
    queued_snapshots -= length;
    free(owner);
}

static bool enqueue_snapshot(struct evbuffer *body, const char *data, size_t length) {
    void *copy = malloc(length);
    if (!copy) return false;
    memcpy(copy, data, length);
    if (evbuffer_add_reference(body, copy, length, release_snapshot, copy) != 0) {
        free(copy);
        return false;
    }
    queued_snapshots += length;
    return true;
}

void hub_reply(int32_t status, const char *media, size_t media_size, const char *data, size_t length) {
    char type[128];
    const char *path = evhttp_uri_get_path(evhttp_request_get_evhttp_uri(request));
    bool snapshot = status == 200 && path && !strcmp(path, "/api/v1/snapshot");
    if (snapshot && length > snapshot_budget - queued_snapshots) {
        output("Retry-After", "1");
        send_response(503, "text/plain", NULL);
        return;
    }
    struct evbuffer *body = evbuffer_new();
    bool valid = body && copy_text(type, sizeof type, media, media_size);
    if (valid && length) {
        valid = snapshot ? enqueue_snapshot(body, data, length) : evbuffer_add(body, data, length) == 0;
    }
    if (!valid) {
        send_response(500, "text/plain", NULL);
    } else {
        send_response(status, type, body);
    }
    if (body) evbuffer_free(body);
}

bool hub_asset(const char *file, size_t length) {
    char path[256] = "/app/assets/";
    size_t prefix = strlen(path);
    if (!copy_text(path + prefix, sizeof path - prefix, file, length) || strchr(path + prefix, '/')) return false;
    const char *extension = strrchr(path, '.');
    if (!extension || (strcmp(extension, ".css") && strcmp(extension, ".js"))) return false;
    int fd = open(path, O_RDONLY | O_NOFOLLOW);
    if (fd < 0) return false;
    struct stat status;
    struct evbuffer *body = evbuffer_new();
    bool ok = body && fstat(fd, &status) == 0 && S_ISREG(status.st_mode) &&
              evbuffer_add_file(body, fd, 0, status.st_size) == 0;
    if (ok) send_response(200, !strcmp(extension, ".css") ? "text/css" : "text/javascript", body);
    else close(fd);
    if (body) evbuffer_free(body);
    return ok;
}
