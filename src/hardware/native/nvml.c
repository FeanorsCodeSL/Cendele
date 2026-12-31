#include "hardware.h"
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

typedef struct nvmlDevice_st *device;
typedef struct { unsigned gpu, memory; } utilization;

static device gpu;
static int (*activity)(device, utilization *);
static int (*power)(device, unsigned *);
static int (*temperature)(device, unsigned, unsigned *);

static void open_library(void) {
    void *library = dlopen("libnvidia-ml.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!library) return;
    int (*init)(void) = dlsym(library, "nvmlInit_v2");
    int (*get_device)(unsigned, device *) = dlsym(library, "nvmlDeviceGetHandleByIndex_v2");
    if (!init || !get_device || init() || get_device(0, &gpu)) {
        gpu = NULL;
        return;
    }
    activity = dlsym(library, "nvmlDeviceGetUtilizationRates");
    power = dlsym(library, "nvmlDeviceGetPowerUsage");
    temperature = dlsym(library, "nvmlDeviceGetTemperature");
}

static enum gpu_page select_page(const char *source) {
    static pthread_mutex_t selection = PTHREAD_MUTEX_INITIALIZER;
    static enum gpu_page page = PAGE_UNOPENED;
    pthread_mutex_lock(&selection);
    enum gpu_page before = page;
    if (page == PAGE_UNOPENED) page = hardware_open_page();
    else if (page == PAGE_ON_TRIAL && strcmp(source, "gpu_pct") == 0) page = hardware_try_page();
    if (page != before) {
        if (page == PAGE_REFUSED) open_library();
        hardware_publish_source(page == PAGE_READY ? SOURCE_SHARED : gpu ? SOURCE_NVML : SOURCE_NONE);
    }
    enum gpu_page selected = page;
    pthread_mutex_unlock(&selection);
    return selected;
}

void hardware_nvml(const char *source, char *out, size_t capacity) {
    enum gpu_page page = select_page(source);
    if (page == PAGE_ON_TRIAL) return;
    if (page == PAGE_READY) {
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
