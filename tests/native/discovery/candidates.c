#define _GNU_SOURCE
#include "discovery.h"

#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/inet_diag.h>
#include <linux/netlink.h>
#include <linux/sock_diag.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define PARSE(text) parsed(text, sizeof text)
#define REJECTED(text) (!parse_start_command(text, sizeof text, &(struct start_command){0}))
#define PROXY(text, out) parse_published_port(text, sizeof text, out)
#define LISTENERS(...) {.entries = {__VA_ARGS__}, \
    .count = sizeof((struct listener[]){__VA_ARGS__}) / sizeof(struct listener), .complete = true}

uint64_t agent_peer_data(char *out, size_t capacity);

static uint64_t inspection_time;

uint64_t discovery_now(void) {
    if (inspection_time) return inspection_time;
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}

static struct start_command parsed(const char *text, size_t size) {
    struct start_command command;
    assert(parse_start_command(text, size, &command));
    return command;
}

static struct in6_addr address(const char *text) {
    struct in6_addr out;
    char mapped[INET6_ADDRSTRLEN + 8];
    snprintf(mapped, sizeof mapped, strchr(text, ':') ? "%s" : "::ffff:%s", text);
    assert(inet_pton(AF_INET6, mapped, &out) == 1);
    return out;
}

static struct listener at(const char *ip, uint16_t port, uint32_t uid) {
    return (struct listener){.address = address(ip), .port = port, .uid = uid};
}

static uint16_t chosen(const struct start_command *command, const struct listener_list *listeners, bool container) {
    const struct listener *found = select_listener(command, 1000, listeners, container, NULL, 0);
    return found ? found->port : 0;
}

static void every_supported_start_form_is_recognised(void) {
    struct start_command command = PARSE("/usr/bin/python3\0/usr/local/bin/vllm\0serve\0org/model\0--port\0" "9000");
    assert(command.kind == ENGINE_VLLM && command.port == 9000 && command.serving);
    command = PARSE("python3.12\0-u\0-X\0dev\0-m\0vllm.entrypoints.openai.api_server\0--port=9001\0--master_port\0" "29600");
    assert(command.kind == ENGINE_VLLM && command.port == 9001 && command.coordination == 29600);
    command = PARSE("python3\0-m\0sglang.launch_server\0--host\0" "0.0.0.0\0--port\0" "30001\0--enable-metrics\0"
                    "--metrics-server-port=9100\0--dist-init-addr\0[fd00::1]:20000");
    assert(command.kind == ENGINE_SGLANG && command.port == 30001 && command.scope == HOST_WILDCARD);
    assert(command.flags == CANDIDATE_ENABLE_METRICS && command.metrics_port == 9100 && command.coordination == 20000);
    command = PARSE("python3\0-usm\0sglang.launch_server\0--nccl-init\0" "10.0.0.1:20001");
    assert(command.coordination == 20001 && !command.port_given);
    command = PARSE("/opt/tensorfold/bin/tensorfold-native\0serve\0model\0--master\0head\0--master-port\0" "29583");
    assert(command.kind == ENGINE_TENSORFOLD && command.coordination == 29583);
    command = PARSE("tensorfold\0serve\0model\0--tp\0" "2\0--rank\0" "0\0--master\0head");
    assert(command.coordination == 29551 && command.serving);
    command = PARSE("/app/llama-server\0-p\0" "7000\0--port\0" "8081\0--no-slots\0--sleep-idle-seconds\0" "60");
    assert(command.kind == ENGINE_LLAMACPP && command.port == 8081);
    assert(command.flags == (CANDIDATE_NO_SLOTS | CANDIDATE_SLEEP_IDLE));
    command = PARSE("llama\0serve\0--no-slots\0--slots\0--sleep-idle-seconds\0-1");
    assert(command.kind == ENGINE_LLAMACPP && !command.flags && !command.port_given);
    command = PARSE("/bin/ollama\0serve");
    assert(command.kind == ENGINE_OLLAMA && !command.port_given);
    command = PARSE("/usr/bin/python3\0/usr/local/bin/trtllm-serve\0org/model\0--port\0" "8355");
    assert(command.kind == ENGINE_TRTLLM && command.port == 8355);
    puts(__func__);
}

static void mentions_clients_and_wrappers_are_not_engines(void) {
    assert(REJECTED("bash\0-c\0vllm serve model --port 9000"));
    assert(REJECTED("vim\0/etc/vllm/serve.yaml"));
    assert(REJECTED("vim\0vllm\0serve\0--port\0" "9000"));
    assert(REJECTED("grep\0-r\0llama-server\0."));
    assert(REJECTED("docker\0run\0-p\0" "8000:8000\0vllm\0serve"));
    assert(REJECTED("tini\0--\0vllm\0serve"));
    assert(REJECTED("python3\0client.py\0--backend\0vllm\0--port\0" "9000"));
    assert(REJECTED("python3\0-c\0import vllm\0serve"));
    assert(REJECTED("python3\0-\0vllm\0serve"));
    assert(REJECTED("python3\0-m\0vllm.client\0serve"));
    assert(REJECTED("python3\0/usr/bin/vllm\0bench\0serve\0--port\0" "8000"));
    assert(REJECTED("ollama\0run\0model"));
    assert(REJECTED("tensorfold\0run\0model\0--serve\0--port\0" "8080"));
    assert(REJECTED("trtllm-serve\0disaggregated\0-c\0config"));
    assert(REJECTED("VLLM::EngineCore"));
    assert(REJECTED(""));
    assert(!parse_start_command("", 0, &(struct start_command){0}));
    puts(__func__);
}

static void unusable_ports_never_become_another_port(void) {
    const struct listener_list listeners = LISTENERS(at("0.0.0.0", 8000, 1000));
    static const char *const values[] = {"0", "65536", "99999999999", "-1", "80a", "", " 8000"};
    for (size_t i = 0; i < sizeof values / sizeof *values; ++i) {
        char text[64] = "vllm\0serve\0--port";
        size_t size = sizeof "vllm\0serve\0--port";
        strcpy(text + size, values[i]);
        struct start_command command = parsed(text, size + strlen(values[i]) + 1);
        assert(command.port_given && !command.port && !chosen(&command, &listeners, false));
    }
    struct start_command command = PARSE("vllm\0serve\0--port\0" "9000\0--port\0" "9001");
    assert(command.port == 9001);
    puts(__func__);
}

static void start_command_secrets_never_reach_the_result(void) {
    const struct start_command plain = PARSE("vllm\0serve\0--host\0" "10.0.0.5\0--port\0" "9000");
    const struct start_command secret = PARSE("vllm\0serve\0sk-private\0--api-key\0sk-private\0--host\0" "10.0.0.5\0"
                                              "--api-key=sk-private\0--port\0" "9000\0--hf-token\0hf_private");
    assert(!memcmp(&plain, &secret, sizeof plain));
    const struct start_command named = PARSE("vllm\0serve\0--host\0sk-private\0--port\0sk-private\0--master-port\0sk-private");
    assert(!memmem(&named, sizeof named, "private", 7) && !named.port && !named.coordination);
    struct published_port port;
    assert(!PROXY("docker-proxy\0-host-ip\0sk-private\0-host-port\0" "1\0-container-ip\0" "172.17.0.2\0-container-port\0" "1", &port));
    assert(!memmem(&port, sizeof port, "private", 7));
    puts(__func__);
}

static void truncated_commands_are_refused_at_every_length(void) {
    static const char text[] = "python3\0-m\0sglang.launch_server\0--host\0" "::1\0--port\0" "30001\0--dist-init-addr\0a:1";
    static const char proxy[] = "docker-proxy\0-proto\0tcp\0-host-ip\0" "0.0.0.0\0-host-port\0" "80\0-container-ip\0"
                                "172.17.0.2\0-container-port\0" "80";
    for (size_t size = 1; size <= sizeof text; ++size) {
        struct start_command command;
        char *exact = malloc(size);
        memcpy(exact, text, size);
        bool found = parse_start_command(exact, size, &command);
        assert(!found || !exact[size - 1]);
        free(exact);
    }
    for (size_t size = 1; size <= sizeof proxy; ++size) {
        struct published_port port;
        char *exact = malloc(size);
        memcpy(exact, proxy, size);
        assert(parse_published_port(exact, size, &port) == (size == sizeof proxy));
        free(exact);
    }
    puts(__func__);
}

static void ranks_and_sockets_without_an_api_do_not_serve(void) {
    const struct listener_list listeners = LISTENERS(at("0.0.0.0", 8000, 1000), at("0.0.0.0", 8080, 1000),
                                                     at("0.0.0.0", 30000, 1000), at("0.0.0.0", 9931, 1000));
    const struct start_command commands[] = {
        PARSE("vllm\0serve\0m\0--headless\0--master-port\0" "29600"),
        PARSE("vllm\0serve\0m\0--uds\0/run/vllm"),
        PARSE("sglang\0serve\0m\0--node-rank\0" "1\0--dist-init-addr\0a:20000"),
        PARSE("tensorfold\0serve\0m\0--rank\0" "1"),
        PARSE("llama-server\0--host\0/run/llama.sock")
    };
    for (size_t i = 0; i < sizeof commands / sizeof *commands; ++i) assert(!chosen(&commands[i], &listeners, false));
    assert(commands[0].coordination == 29600 && commands[2].coordination == 20000);
    puts(__func__);
}

static void kernel_listeners_decode_in_both_families(void) {
    struct listener entry;
    assert(parse_listener("   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 1 1", &entry));
    assert(entry.port == 8080 && entry.uid == 1000);
    char ip[INET6_ADDRSTRLEN];
    connect_address(&entry.address, ip);
    assert(!strcmp(ip, "127.0.0.1"));
    assert(parse_listener("  12: 00000000000000000000000000000000:7530 00000000000000000000000000000000:0000 0A "
                          "00000000:00000000 00:00000000 00000000     0        0 1 1", &entry));
    connect_address(&entry.address, ip);
    assert(!strcmp(ip, "::1") && entry.port == 30000 && !entry.uid);
    assert(parse_listener("   1: 0000000000000000FFFF0000020011AC:1F40 00000000000000000000000000000000:0000 0A "
                          "00000000:00000000 00:00000000 00000000     7        0 1 1", &entry));
    connect_address(&entry.address, ip);
    assert(!strcmp(ip, "172.17.0.2"));
    assert(!parse_listener("   0: 0100007F:1F90 0100007F:C350 01 00000000:00000000 00:00000000 00000000  1000        0 1 1", &entry));
    assert(!parse_listener("  sl  local_address rem_address   st tx_queue", &entry));
    assert(!parse_listener("   0: 0100007F:1F", &entry));
    assert(!parse_listener("", &entry));
    puts(__func__);
}

static void container_addresses_come_from_local_host_entries(void) {
    static const char table[] =
        "Main:\n  +-- 0.0.0.0/0 3 0 5\n     |-- 0.0.0.0\n        /0 universe UNICAST\n"
        "     |-- 172.17.0.0\n        /16 link UNICAST\n"
        "Local:\n     |-- 127.0.0.1\n        /32 host LOCAL\n     |-- 172.17.0.2\n        /32 host LOCAL\n"
        "     |-- 172.17.255.255\n        /32 link BROADCAST\n     |-- 172.17.0.2\n        /32 host LOCAL\n"
        "     |-- 10.9.0.2\n        /32 host LO";
    struct in6_addr found[4];
    const struct in6_addr expected = address("172.17.0.2");
    assert(parse_local_addresses(table, sizeof table - 1, found, 4) == 1);
    assert(IN6_ARE_ADDR_EQUAL(&found[0], &expected));
    puts(__func__);
}

static void only_the_engine_listener_is_selected(void) {
    const struct start_command given = PARSE("vllm\0serve\0--port\0" "9000");
    const struct start_command plain = PARSE("llama-server");
    const struct start_command local = PARSE("llama-server\0--host\0" "127.0.0.1\0--port\0" "9000");
    const struct listener_list foreign = LISTENERS(at("0.0.0.0", 9000, 0), at("0.0.0.0", 9931, 0));
    assert(!chosen(&given, &foreign, false) && !chosen(&plain, &foreign, false) && !chosen(&given, &foreign, true));
    const struct listener_list unrelated = LISTENERS(at("0.0.0.0", 5000, 1000));
    assert(!chosen(&given, &unrelated, false) && !chosen(&plain, &unrelated, false) && !chosen(&given, &unrelated, true));
    const struct listener_list other_address = LISTENERS(at("10.0.0.5", 9000, 1000));
    assert(!chosen(&local, &other_address, false) && chosen(&given, &other_address, false) == 9000);
    const struct listener_list defaults = LISTENERS(at("127.0.0.1", 8080, 1000), at("::1", 9931, 1000));
    assert(chosen(&plain, &defaults, false) == 9931);
    const struct listener_list both = LISTENERS(at("::", 9000, 1000), at("0.0.0.0", 9000, 1000));
    assert(select_listener(&given, 1000, &both, false, NULL, 0) == &both.entries[1]);
    puts(__func__);
}

static void a_container_accepts_one_unnamed_listener_only(void) {
    const struct start_command ollama = PARSE("ollama\0serve");
    const struct start_command grouped = PARSE("vllm\0serve\0--config\0f\0--master-port\0" "29600");
    const struct listener_list single = LISTENERS(at("::", 9000, 1000), at("0.0.0.0", 9000, 1000), at("127.0.0.11", 41000, 0));
    assert(chosen(&ollama, &single, true) == 9000 && !chosen(&ollama, &single, false));
    struct listener_list partial = single;
    partial.complete = false;
    assert(!chosen(&ollama, &partial, true));
    const struct listener_list runner = LISTENERS(at("::", 9000, 1000), at("127.0.0.1", 40123, 1000));
    assert(!chosen(&ollama, &runner, true));
    assert(select_listener(&ollama, 1000, &runner, true, (uint16_t[]){40123}, 1)->port == 9000);
    const struct listener_list foreign = LISTENERS(at("0.0.0.0", 80, 0));
    const struct listener_list inside = LISTENERS(at("127.0.0.1", 11434, 1000));
    const struct listener_list loading = LISTENERS(at("0.0.0.0", 29600, 1000));
    assert(!chosen(&ollama, &foreign, true) && !chosen(&ollama, &inside, true) && !chosen(&grouped, &loading, true));
    puts(__func__);
}

static void published_ports_match_the_container_address_and_port(void) {
    struct published_port ports[3];
    assert(PROXY("/usr/bin/docker-proxy\0-proto\0tcp\0-host-ip\0::\0-host-port\0" "9000\0-container-ip\0" "172.17.0.2\0"
                 "-container-port\0" "8000\0-use-listen-fd", &ports[0]));
    assert(PROXY("docker-proxy\0-proto=tcp\0-host-ip=0.0.0.0\0-host-port=9000\0-container-ip=172.17.0.2\0-container-port=8000", &ports[1]));
    assert(PROXY("docker-proxy\0-proto\0tcp\0-host-ip\0" "0.0.0.0\0-host-port\0" "9001\0-container-ip\0" "172.17.0.3\0"
                 "-container-port\0" "8000", &ports[2]));
    assert(!PROXY("docker-proxy\0-proto\0udp\0-host-ip\0" "0.0.0.0\0-host-port\0" "9000\0-container-ip\0" "172.17.0.2\0"
                  "-container-port\0" "8000", &(struct published_port){0}));
    const struct in6_addr container = address("172.17.0.2");
    assert(find_published(ports, 3, &container, 8000) == &ports[1]);
    assert(!find_published(ports, 3, &container, 8001));
    puts(__func__);
}

static struct candidate offered(enum engine_kind kind, uint16_t port, uint32_t pid) {
    struct candidate candidate = {.ip = "127.0.0.1", .port = port, .pid = pid};
    strcpy(candidate.kind, engine_kind_name(kind));
    return candidate;
}

static void one_address_names_at_most_one_engine(void) {
    bool ambiguous;
    struct candidate forks[] = {offered(ENGINE_VLLM, 8000, 1), offered(ENGINE_VLLM, 8000, 2), offered(ENGINE_OLLAMA, 11434, 3)};
    assert(settle_candidates(forks, (bool[]){true, true, false}, 3, &ambiguous) == 2);
    assert(!ambiguous && forks[0].pid == 1 && forks[1].pid == 3);
    struct candidate claimed[] = {offered(ENGINE_LLAMACPP, 8080, 1), offered(ENGINE_TENSORFOLD, 8080, 2)};
    assert(settle_candidates(claimed, (bool[]){false, true}, 2, &ambiguous) == 1);
    assert(!ambiguous && claimed[0].pid == 2);
    struct candidate preferred[] = {
        offered(ENGINE_VLLM, 8000, 1), offered(ENGINE_TRTLLM, 8000, 2), offered(ENGINE_SGLANG, 8000, 3)
    };
    assert(settle_candidates(preferred, (bool[]){false, false, true}, 3, &ambiguous) == 1);
    assert(!ambiguous && preferred[0].pid == 3);
    struct candidate unclear[] = {offered(ENGINE_VLLM, 8000, 1), offered(ENGINE_TRTLLM, 8000, 2)};
    assert(settle_candidates(unclear, (bool[]){false, false}, 2, &ambiguous) == 0 && ambiguous);
    puts(__func__);
}

static void coordination_ports_name_the_engine_of_their_worker(void) {
    const uint8_t vllm = 1U << ENGINE_VLLM, sglang = 1U << ENGINE_SGLANG, tensorfold = 1U << ENGINE_TENSORFOLD;
    const struct group_claim claims[] = {{20000, ENGINE_SGLANG, true}, {29583, ENGINE_TENSORFOLD, false}};
    assert(port_workers(20000, claims, 2, vllm | sglang, 0) == sglang);
    assert(port_workers(20000, claims, 2, vllm, 0) == 0);
    assert(port_workers(29583, claims, 2, vllm | tensorfold, 0) == tensorfold);
    assert(port_workers(29501, claims, 2, vllm | sglang | tensorfold, 0) == vllm);
    assert(port_workers(29501, claims, 2, sglang, tensorfold) == tensorfold);
    assert(port_workers(29501, NULL, 0, vllm, tensorfold) == vllm);
    assert(port_workers(29501, NULL, 0, vllm | sglang, 0) == (vllm | sglang));
    assert(port_workers(29501, NULL, 0, 0, 0) == 0);
    puts(__func__);
}

static void process_names_survive_truncation_and_renaming(void) {
    static const struct { const char *name; enum process_role role; enum engine_kind kind; } names[] = {
        {"VLLM::Worker_TP\n", PROCESS_WORKER, ENGINE_VLLM}, {"vllm-worker\n", PROCESS_WORKER, ENGINE_VLLM},
        {"sglang::schedul\n", PROCESS_WORKER, ENGINE_SGLANG}, {"sglang::detoken\n", PROCESS_OTHER, ENGINE_NONE},
        {"VLLM::EngineCor\n", PROCESS_OTHER, ENGINE_NONE}, {"tensorfold-nati\n", PROCESS_ENGINE, ENGINE_TENSORFOLD},
        {"tensorfold\n", PROCESS_ENGINE, ENGINE_TENSORFOLD}, {"llama-server\n", PROCESS_ENGINE, ENGINE_LLAMACPP},
        {"pt_main_thread\n", PROCESS_INTERPRETER, ENGINE_NONE}, {"python3.12\n", PROCESS_INTERPRETER, ENGINE_NONE},
        {"bash\n", PROCESS_SHELL, ENGINE_NONE}, {"docker-proxy\n", PROCESS_PROXY, ENGINE_NONE},
        {"vllm-exporter\n", PROCESS_OTHER, ENGINE_NONE}, {"\n", PROCESS_OTHER, ENGINE_NONE}, {"", PROCESS_OTHER, ENGINE_NONE}
    };
    for (size_t i = 0; i < sizeof names / sizeof *names; ++i) {
        struct process_name found = classify_name(names[i].name, strlen(names[i].name));
        assert(found.role == names[i].role && found.kind == names[i].kind);
    }
    puts(__func__);
}

static size_t scanned(struct candidate *found) {
    scan_processes(discovery_now() + 5000000000);
    return engine_candidates(found, 8);
}

static pid_t start(const char *path, char *const *arguments, int *ready) {
    int channel[2];
    assert(pipe(channel) == 0);
    pid_t child = fork();
    assert(child >= 0);
    if (!child) {
        dup2(channel[1], STDOUT_FILENO);
        close(channel[0]);
        close(channel[1]);
        execv(path, arguments);
        _exit(1);
    }
    close(channel[1]);
    *ready = channel[0];
    return child;
}

static void await(int ready) {
    char byte;
    assert(read(ready, &byte, 1) == 1);
}

static void stop(pid_t child, int ready) {
    close(ready);
    kill(child, SIGKILL);
    assert(waitpid(child, NULL, 0) == child);
}

static void a_live_engine_is_found_without_its_secret_and_leaves_with_its_process(const char *engine) {
    int ready;
    struct candidate found[8];
    pid_t child = start(engine, (char *[]){(char *)engine, "--api-key", "sk-private", "--port", "18081", "--no-slots", NULL}, &ready);
    await(ready);
    assert(scanned(found) == 1);
    assert(!strcmp(found[0].kind, "llamacpp") && !strcmp(found[0].ip, "127.0.0.1") && found[0].port == 18081);
    assert(found[0].pid == (uint32_t)child && !found[0].parent && !found[0].container && found[0].flags == CANDIDATE_NO_SLOTS);
    assert(!memmem(found, sizeof *found, "private", 7));
    assert(process_state(&found[0]) == PROCESS_RUNNING);
    struct candidate reused = found[0];
    ++reused.started;
    assert(process_state(&reused) == PROCESS_EXITED);
    assert(kill(child, SIGKILL) == 0);
    siginfo_t status;
    assert(waitid(P_PID, child, &status, WEXITED | WNOWAIT) == 0);
    assert(process_state(&found[0]) == PROCESS_EXITED);
    stop(child, ready);
    assert(process_state(&found[0]) == PROCESS_EXITED);
    assert(scanned(found) == 0);
    assert(scan_processes(discovery_now() + 5000000000));
    puts(__func__);
}

static void shared_engine_workers_keep_the_scan_complete_but_conflicting_engines_do_not(const char *engine) {
    int listener = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t size = sizeof local;
    assert(!bind(listener, (struct sockaddr *)&local, size) && !listen(listener, 1));
    assert(!getsockname(listener, (struct sockaddr *)&local, &size));
    char port[6];
    snprintf(port, sizeof port, "%u", ntohs(local.sin_port));
    int first, second, third;
    char *args[] = {"/build/vllm", "serve", "model", "--port", port, NULL};
    pid_t worker = start(engine, args, &first);
    pid_t sibling = start(engine, args, &second);
    await(first);
    await(second);
    struct candidate found[8];
    assert(scan_processes(discovery_now() + 5000000000));
    assert(engine_candidates(found, 8) == 1 && !strcmp(found[0].kind, "vllm"));
    assert(found[0].port == ntohs(local.sin_port));
    args[0] = "/build/tensorfold-native";
    pid_t other = start(engine, args, &third);
    await(third);
    assert(!scan_processes(discovery_now() + 5000000000));
    assert(!engine_candidates(found, 8));
    stop(other, third);
    assert(scan_processes(discovery_now() + 5000000000));
    assert(engine_candidates(found, 8) == 1);
    stop(sibling, second);
    stop(worker, first);
    close(listener);
    puts(__func__);
}

static void a_failed_process_read_cannot_prove_departure_or_a_complete_inventory(const char *engine) {
    int ready;
    struct candidate found[8];
    pid_t child = start(engine, (char *[]){(char *)engine, "--port", "18085", NULL}, &ready);
    await(ready);
    assert(scanned(found) == 1);
    struct rlimit original;
    assert(getrlimit(RLIMIT_NOFILE, &original) == 0);
    struct rlimit blocked = original;
    blocked.rlim_cur = 0;
    assert(setrlimit(RLIMIT_NOFILE, &blocked) == 0);
    assert(process_state(&found[0]) == PROCESS_UNKNOWN);
    assert(!scan_processes(discovery_now() + 5000000000));
    assert(setrlimit(RLIMIT_NOFILE, &original) == 0);
    assert(process_state(&found[0]) == PROCESS_RUNNING);
    stop(child, ready);
    puts(__func__);
}

static void a_shell_that_becomes_an_engine_late_is_found(const char *engine) {
    int ready, gate[2];
    char script[256];
    struct candidate found[8];
    assert(pipe(gate) == 0);
    snprintf(script, sizeof script, "printf s; read go <&%d; exec %s --port 18082", gate[0], engine);
    pid_t child = start("/bin/sh", (char *[]){"sh", "-c", script, NULL}, &ready);
    await(ready);
    for (size_t i = 0; i < 6; ++i) assert(scanned(found) == 0);
    assert(write(gate[1], "\n", 1) == 1);
    await(ready);
    assert(scanned(found) == 1 && found[0].port == 18082 && found[0].pid == (uint32_t)child);
    stop(child, ready);
    close(gate[0]);
    close(gate[1]);
    puts(__func__);
}

static void a_command_above_the_limit_is_ignored(const char *engine) {
    int ready;
    static char padding[17000];
    struct candidate found[8];
    memset(padding, 'x', sizeof padding - 1);
    pid_t child = start(engine, (char *[]){(char *)engine, "--port", "18083", padding, NULL}, &ready);
    await(ready);
    assert(!scan_processes(discovery_now() + 5000000000));
    assert(scanned(found) == 0);
    stop(child, ready);
    puts(__func__);
}

static void a_renamed_worker_is_seen_until_it_leaves(void) {
    int channel[2], ready[2];
    uint8_t confirmed, possible;
    assert(pipe(channel) == 0 && pipe(ready) == 0);
    pid_t child = fork();
    assert(child >= 0);
    if (!child) {
        char byte;
        prctl(PR_SET_NAME, "python3");
        if (write(ready[1], "r", 1) != 1 || read(channel[0], &byte, 1) != 1) _exit(1);
        prctl(PR_SET_NAME, "VLLM::Worker_TP0");
        if (write(ready[1], "r", 1) != 1) _exit(1);
        pause();
    }
    char byte;
    assert(read(ready[0], &byte, 1) == 1);
    for (size_t i = 0; i < 6; ++i) scan_processes(discovery_now() + 5000000000);
    present_workers(&confirmed, &possible);
    assert(!confirmed && !possible);
    assert(write(channel[1], "g", 1) == 1 && read(ready[0], &byte, 1) == 1);
    scan_processes(discovery_now() + 5000000000);
    present_workers(&confirmed, &possible);
    assert(confirmed == 1U << ENGINE_VLLM && !possible);
    stop(child, ready[0]);
    present_workers(&confirmed, &possible);
    assert(!confirmed);
    puts(__func__);
}

static void an_expired_deadline_keeps_the_last_candidates(const char *engine) {
    int ready;
    struct candidate found[8];
    pid_t child = start(engine, (char *[]){(char *)engine, "--port", "18084", NULL}, &ready);
    await(ready);
    assert(scanned(found) == 1);
    assert(!scan_processes(discovery_now()));
    assert(engine_candidates(found, 8) == 1 && found[0].port == 18084);
    assert(engine_candidates(found, 0) == 0);
    stop(child, ready);
    assert(scanned(found) == 0);
    puts(__func__);
}

static void only_an_exact_negative_reply_proves_an_empty_port(void) {
    struct {
        struct nlmsghdr header;
        struct inet_diag_req_v2 filter;
    } request = {
        .header = {.nlmsg_len = sizeof request, .nlmsg_seq = 7, .nlmsg_type = SOCK_DIAG_BY_FAMILY},
        .filter = {.sdiag_family = AF_INET, .sdiag_protocol = IPPROTO_TCP, .idiag_states = 1U << TCP_LISTEN,
                   .id = {.idiag_sport = htons(8000)}}
    };
    struct {
        struct nlmsghdr header;
        int error;
        struct nlmsghdr original;
        struct inet_diag_req_v2 filter;
    } failed = {
        .header = {.nlmsg_len = sizeof failed, .nlmsg_seq = 7, .nlmsg_type = NLMSG_ERROR},
        .error = -ENOENT, .original = request.header, .filter = request.filter
    };
    uint64_t identity = 0;
    assert(listener_reply(&request.header, &failed.header, sizeof failed, &identity) == SOCKET_EMPTY);
    failed.error = -EACCES;
    assert(listener_reply(&request.header, &failed.header, sizeof failed, &identity) == SOCKET_UNKNOWN);
    failed.error = -ENOENT;
    assert(listener_reply(&request.header, &failed.header, sizeof failed - 1, &identity) == SOCKET_UNKNOWN);
    failed.header.nlmsg_len = NLMSG_LENGTH(sizeof(int));
    assert(listener_reply(&request.header, &failed.header, failed.header.nlmsg_len, &identity) == SOCKET_UNKNOWN);
    failed.header.nlmsg_len = sizeof failed;
    failed.header.nlmsg_flags = NLM_F_DUMP_INTR;
    assert(listener_reply(&request.header, &failed.header, sizeof failed, &identity) == SOCKET_UNKNOWN);
    failed.header.nlmsg_flags = 0;
    failed.filter.id.idiag_sport = htons(8001);
    assert(listener_reply(&request.header, &failed.header, sizeof failed, &identity) == SOCKET_UNKNOWN);
    struct {
        struct nlmsghdr header;
        struct inet_diag_msg message;
    } answered = {
        .header = {.nlmsg_len = sizeof answered, .nlmsg_seq = 7, .nlmsg_type = SOCK_DIAG_BY_FAMILY},
        .message = {.idiag_family = AF_INET, .idiag_state = TCP_ESTABLISHED, .id = {.idiag_sport = htons(8000)}}
    };
    assert(listener_reply(&request.header, &answered.header, sizeof answered, &identity) == SOCKET_UNKNOWN);
    answered.message.idiag_state = TCP_LISTEN;
    assert(listener_reply(&request.header, &answered.header, sizeof answered, &identity) == SOCKET_LISTENING);
    assert(!identity);
    puts(__func__);
}

static void a_real_listener_and_a_closed_port_are_distinct_from_a_skipped_lookup(void) {
    struct binding binding = {.family = AF_INET, .ip = "127.0.0.1"};
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t size = sizeof local;
    int listener = socket(AF_INET, SOCK_STREAM, 0);
    assert(bind(listener, (struct sockaddr *)&local, size) == 0);
    assert(!getsockname(listener, (struct sockaddr *)&local, &size));
    binding.port = ntohs(local.sin_port);
    inspection_time = discovery_now();
    struct listener_evidence evidence = inspect_links(&binding, 1, discovery_now(), 1);
    assert(evidence.local[0] && evidence.listeners[0] == SOCKET_UNKNOWN && evidence.inventory == INVENTORY_UNKNOWN);
    assert(listen(listener, 1) == 0);
    evidence = inspect_links(&binding, 1, discovery_now() + 5000000000, 2);
    assert(evidence.listeners[0] == SOCKET_LISTENING && evidence.sockets[0]);
    assert(evidence.inventory == INVENTORY_FRESH);
    close(listener);
    for (uint64_t tick = 3; tick <= 5; ++tick) {
        evidence = inspect_links(&binding, 1, discovery_now() + 5000000000, tick);
        assert(evidence.listeners[0] == SOCKET_EMPTY && !evidence.sockets[0]);
        assert(evidence.inventory == INVENTORY_CACHED);
    }
    evidence = inspect_links(&binding, 1, discovery_now(), 6);
    assert(evidence.inventory == INVENTORY_UNKNOWN);
    inspection_time = 0;
    puts(__func__);
}

static int serve(const char *ip, uint16_t port) {
    struct sockaddr_in local = {.sin_family = AF_INET, .sin_port = htons(port)};
    int listener = socket(AF_INET, SOCK_STREAM, 0);
    if (inet_pton(AF_INET, ip, &local.sin_addr) != 1 || bind(listener, (struct sockaddr *)&local, sizeof local) ||
        listen(listener, 1) || write(STDOUT_FILENO, "r\n", 2) != 2) return 1;
    pause();
    return 0;
}

static int play_role(const char *name, int count, char **arguments) {
    if (!strcmp(name, "vllm") || !strcmp(name, "tensorfold-native")) {
        if (write(STDOUT_FILENO, "r", 1) != 1) return 1;
        return pause();
    }
    if (!strcmp(name, "llama-server")) {
        for (int i = 1; i + 1 < count; ++i) {
            if (!strcmp(arguments[i], "--port")) return serve("127.0.0.1", (uint16_t)atoi(arguments[i + 1]));
        }
        return 1;
    }
    if (!strcmp(name, "ollama")) {
        if (!fork()) execl("/build/llama-server", "/build/llama-server", "--api-key", "sk-private", "--port", "19001", NULL);
        return serve("0.0.0.0", 19000);
    }
    if (!strcmp(name, "tensorfold")) return serve("0.0.0.0", 19002);
    return pause();
}

static int print_scan(void) {
    struct candidate found[8];
    size_t count = scanned(found);
    for (size_t i = 0; i < count; ++i) {
        printf("%s %s %u %u %u %u %d %d\n", found[i].kind, found[i].ip, found[i].port, found[i].coordination,
               found[i].metrics_port, found[i].flags, found[i].container, found[i].parent != 0);
    }
    return 0;
}

static int print_peers(void) {
    char text[8192];
    for (uint64_t tick = 1; tick <= 2; ++tick) inspect_links(NULL, 0, discovery_now() + 5000000000, tick);
    fwrite(text, 1, agent_peer_data(text, sizeof text), stdout);
    return 0;
}

int main(int count, char **arguments) {
    const char *name = strrchr(arguments[0], '/');
    if (name && strcmp(name, "/candidates")) return play_role(name + 1, count, arguments);
    if (count == 2 && !strcmp(arguments[1], "scan")) return print_scan();
    if (count == 2 && !strcmp(arguments[1], "peers")) return print_peers();
    if (count != 2) return 2;
    setvbuf(stdout, NULL, _IOLBF, 0);
    every_supported_start_form_is_recognised();
    mentions_clients_and_wrappers_are_not_engines();
    unusable_ports_never_become_another_port();
    start_command_secrets_never_reach_the_result();
    truncated_commands_are_refused_at_every_length();
    ranks_and_sockets_without_an_api_do_not_serve();
    kernel_listeners_decode_in_both_families();
    container_addresses_come_from_local_host_entries();
    only_the_engine_listener_is_selected();
    a_container_accepts_one_unnamed_listener_only();
    published_ports_match_the_container_address_and_port();
    one_address_names_at_most_one_engine();
    coordination_ports_name_the_engine_of_their_worker();
    process_names_survive_truncation_and_renaming();
    a_live_engine_is_found_without_its_secret_and_leaves_with_its_process(arguments[1]);
    a_shell_that_becomes_an_engine_late_is_found(arguments[1]);
    a_command_above_the_limit_is_ignored(arguments[1]);
    a_renamed_worker_is_seen_until_it_leaves();
    shared_engine_workers_keep_the_scan_complete_but_conflicting_engines_do_not(arguments[1]);
    a_failed_process_read_cannot_prove_departure_or_a_complete_inventory(arguments[1]);
    only_an_exact_negative_reply_proves_an_empty_port();
    a_real_listener_and_a_closed_port_are_distinct_from_a_skipped_lookup();
    an_expired_deadline_keeps_the_last_candidates(arguments[1]);
    return 0;
}
