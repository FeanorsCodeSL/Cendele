#include "hardware.h"
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static char version[64];
static enum driver_support support;
static pthread_mutex_t publication = PTHREAD_MUTEX_INITIALIZER;
static enum gpu_source published;

static bool fixture_driver(void) {
#ifdef CENDELE_TESTING
    if (hardware_read_value("/sys/class", "gb10-version", version, sizeof version)) return true;
    if (access("/sys/class/gb10", F_OK) == 0) {
        strcpy(version, "580.196.07");
        return true;
    }
#endif
    return false;
}

static bool dgx_spark(void) {
    char product[64];
    return hardware_read_value("/sys/class/dmi/id", "product_name", product, sizeof product) &&
           strcmp(product, "NVIDIA_DGX_Spark") == 0;
}

void hardware_identify_driver(void) {
    bool fixture = fixture_driver();
    if (!fixture && !hardware_read_value("/sys/module/nvidia", "version", version, sizeof version)) return;
    if (!fixture && !dgx_spark()) support = DRIVER_OTHER;
    else if (hardware_lists_driver(version)) support = DRIVER_SUPPORTED;
    else if (strncmp(version, "580.", 4) == 0) support = DRIVER_UNVERIFIED;
    else support = DRIVER_UNSUPPORTED;
}

const char *hardware_driver_version(void) {
    return version;
}

enum driver_support hardware_driver_support(void) {
    return support;
}

void hardware_publish_source(enum gpu_source source) {
    pthread_mutex_lock(&publication);
    published = source;
    pthread_mutex_unlock(&publication);
}

uint64_t agent_hardware_driver(char *out, size_t capacity) {
    static const char *const sources[] = {
        [SOURCE_NONE] = "none", [SOURCE_SHARED] = "shared", [SOURCE_NVML] = "nvml"
    };
    static const char *const levels[] = {
        [DRIVER_OTHER] = "other", [DRIVER_UNSUPPORTED] = "unsupported",
        [DRIVER_UNVERIFIED] = "unverified", [DRIVER_SUPPORTED] = "supported"
    };
    if (support == DRIVER_ABSENT) return 0;
    pthread_mutex_lock(&publication);
    enum gpu_source source = published;
    pthread_mutex_unlock(&publication);
    int length = snprintf(out, capacity, "%s\t%s\t%s", version, sources[source], levels[support]);
    return length > 0 && (size_t)length < capacity ? length : 0;
}
