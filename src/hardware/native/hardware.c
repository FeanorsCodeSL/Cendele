#define _GNU_SOURCE
#include "hardware.h"
#include <pthread.h>
#include <string.h>
#include <time.h>

struct probe {
    const char *name;
    hardware_probe *read;
    bool enabled;
    bool busy;
    uint64_t tick;
    char data[2][HARDWARE_CAPACITY];
};

static struct probe probes[] = {
    {.name = "gpu_pct", .read = hardware_nvml},
    {.name = "gpu_milliwatts", .read = hardware_nvml},
    {.name = "gpu_celsius", .read = hardware_nvml},
    {.name = "TSOC", .read = hardware_thermal},
    {.name = "TGPU", .read = hardware_thermal},
    {.name = "pressure", .read = hardware_pressure},
    {.name = "rdma", .read = hardware_rdma},
    {.name = "ethernet", .read = hardware_ethernet}
};

static const size_t count = sizeof probes / sizeof *probes;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t begin = PTHREAD_COND_INITIALIZER;
static pthread_cond_t completed = PTHREAD_COND_INITIALIZER;
static uint64_t current_tick, deadline;
static unsigned slot;
static size_t pending;

uint64_t hardware_now(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}

static void *sample(void *argument) {
    struct probe *probe = argument;
    char result[HARDWARE_CAPACITY];
    pthread_mutex_lock(&lock);
    for (;;) {
        while (!probe->busy) pthread_cond_wait(&begin, &lock);
        uint64_t tick = probe->tick;
        if (tick == current_tick && hardware_now() < deadline) {
            pthread_mutex_unlock(&lock);
            result[0] = 0;
            probe->read(probe->name, result, sizeof result);
            pthread_mutex_lock(&lock);
            if (tick == current_tick && hardware_now() < deadline)
                memcpy(probe->data[slot], result, strlen(result) + 1);
        }
        probe->busy = false;
        if (tick == current_tick && --pending == 0) pthread_cond_signal(&completed);
    }
}

void agent_hardware_start(void) {
    hardware_identify_driver();
    for (size_t i = 0; i < count; ++i) {
        pthread_t thread;
        if (pthread_create(&thread, NULL, sample, &probes[i]) == 0) {
            probes[i].enabled = true;
            pthread_detach(thread);
        }
    }
}

void agent_hardware_begin(uint64_t tick, uint64_t budget) {
    pthread_mutex_lock(&lock);
    deadline = hardware_now() + budget;
    current_tick = tick;
    pending = 0;
    slot ^= 1;
    for (size_t i = 0; i < count; ++i) {
        struct probe *probe = &probes[i];
        probe->data[slot][0] = 0;
        if (probe->enabled && !probe->busy && budget > 0) {
            probe->tick = tick;
            probe->busy = true;
            ++pending;
        }
    }
    pthread_cond_broadcast(&begin);
    pthread_mutex_unlock(&lock);
}

void agent_hardware_finish(uint64_t budget) {
    uint64_t until = hardware_now() + budget;
    pthread_mutex_lock(&lock);
    if (until < deadline) deadline = until;
    struct timespec end = {.tv_sec = deadline / 1000000000, .tv_nsec = deadline % 1000000000};
    while (pending && pthread_cond_clockwait(&completed, &lock, CLOCK_MONOTONIC, &end) == 0) {}
    deadline = 0;
    pthread_mutex_unlock(&lock);
}

uint64_t agent_hardware_read(const char *name, size_t size, bool previous, char *out, size_t capacity) {
    for (size_t i = 0; i < count; ++i) {
        if (strlen(probes[i].name) != size || memcmp(name, probes[i].name, size)) continue;
        const char *data = probes[i].data[slot ^ previous];
        size_t length = strlen(data);
        if (length > capacity) return 0;
        memcpy(out, data, length);
        return length;
    }
    return 0;
}
