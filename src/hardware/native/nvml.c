#include "hardware.h"
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

typedef struct nvmlDevice_st *device;
typedef struct { unsigned gpu, memory; } utilization;

static pthread_once_t setup = PTHREAD_ONCE_INIT;
static bool shared;
static device gpu;
static int (*activity)(device, utilization *);
static int (*power)(device, unsigned *);
static int (*temperature)(device, unsigned, unsigned *);

static void open_gpu(void) {
    shared = hardware_open_shared_gpu();
    if (shared) return;
    void *library = dlopen("libnvidia-ml.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!library) return;
    int (*init)(void) = dlsym(library, "nvmlInit_v2");
    int (*get_device)(unsigned, device *) = dlsym(library, "nvmlDeviceGetHandleByIndex_v2");
    if (!init || !get_device || init() || get_device(0, &gpu)) return;
    activity = dlsym(library, "nvmlDeviceGetUtilizationRates");
    power = dlsym(library, "nvmlDeviceGetPowerUsage");
    temperature = dlsym(library, "nvmlDeviceGetTemperature");
}

void hardware_nvml(const char *source, char *out, size_t capacity) {
    pthread_once(&setup, open_gpu);
    if (shared) {
        hardware_shared_gpu(source, out, capacity);
        return;
    }
    if (!gpu) return;
    unsigned value;
    if (strcmp(source, "gpu_pct") == 0) {
        utilization rates;
        if (!activity || activity(gpu, &rates)) return;
        value = rates.gpu;
    } else if (strcmp(source, "gpu_milliwatts") == 0) {
        if (!power || power(gpu, &value)) return;
    } else {
        if (!temperature || temperature(gpu, 0, &value)) return;
    }
    snprintf(out, capacity, "%u", value);
}
