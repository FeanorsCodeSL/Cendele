#include "hardware.h"
#include "gb10.h"
#include <string.h>

enum counter { UTILIZATION, POWER, TEMPERATURE, COUNTERS };

struct layout {
    size_t size;
    size_t stamps[COUNTERS];
};

static const struct layout layouts[] = {
    {GB10_LAYOUT1_SIZE, {GB10_UTILIZATION, GB10_LAYOUT1_POWER, GB10_TEMPERATURE}},
    {GB10_LAYOUT2_SIZE, {GB10_UTILIZATION, GB10_LAYOUT2_POWER, GB10_TEMPERATURE}}
};

enum { LAYOUTS = sizeof layouts / sizeof *layouts };

static const struct {
    const char *version;
    const struct layout *layout;
} listed[] = {
    {"580.95.05", &layouts[0]},
    {"580.126.09", &layouts[0]},
    {"580.142", &layouts[0]},
    {"580.159.03", &layouts[1]},
    {"580.173.02", &layouts[1]},
    {"580.178.04", &layouts[1]},
    {"580.196.07", &layouts[1]},
    {"580.196.11", &layouts[1]}
};

static const struct layout *listed_layout(const char *version) {
    for (size_t i = 0; i < sizeof listed / sizeof *listed; ++i) {
        if (strcmp(listed[i].version, version) == 0) return listed[i].layout;
    }
    return NULL;
}

bool hardware_lists_driver(const char *version) {
    return listed_layout(version) != NULL;
}

#ifdef CENDELE_GB10
#include <fcntl.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <nv-ioctl.h>
#include <nv-unix-nvos-params-wrappers.h>
#include <nv_escape.h>
#include <class/cl0000.h>
#include <class/cl0080.h>
#include <class/cl2080.h>
#include <class/cl00de.h>

GB10_ASSERT_LAYOUT(GB10_LAYOUT2_SIZE, GB10_LAYOUT2_POWER);

static struct {
    const volatile unsigned char *data;
    size_t size;
    int ctl;
    int gpu;
} page = {.ctl = -1, .gpu = -1};

static const struct layout *layout;

static NvHandle allocate(int fd, NvHandle root, NvHandle parent, NvU32 type, void *data, NvU32 size) {
    NVOS21_PARAMETERS request = {
        .hRoot = root, .hObjectParent = parent, .hClass = type, .pAllocParms = data, .paramsSize = size
    };
    if (ioctl(fd, _IOWR(NV_IOCTL_MAGIC, NV_ESC_RM_ALLOC, NVOS21_PARAMETERS), &request) || request.status)
        return 0;
    return request.hObjectNew;
}

static bool map_counters(int ctl, int gpu, int view, size_t size) {
    nv_ioctl_register_fd_t registration = {.ctl_fd = ctl};
    if (ioctl(gpu, _IOWR(NV_IOCTL_MAGIC, NV_ESC_REGISTER_FD, nv_ioctl_register_fd_t), &registration))
        return false;
    NV0000_ALLOC_PARAMETERS client = {0};
    NV0080_ALLOC_PARAMETERS device = {0};
    NV2080_ALLOC_PARAMETERS subdevice = {0};
    NV00DE_ALLOC_PARAMETERS data = {
        .polledDataMask = NV00DE_RUSD_POLL_PERF | NV00DE_RUSD_POLL_POWER | NV00DE_RUSD_POLL_THERMAL
    };
    NvHandle root = allocate(ctl, 0, 0, NV01_ROOT_CLIENT, &client, sizeof client);
    if (!root) return false;
    NvHandle dev = allocate(ctl, root, root, NV01_DEVICE_0, &device, sizeof device);
    if (!dev) return false;
    NvHandle sub = allocate(ctl, root, dev, NV20_SUBDEVICE_0, &subdevice, sizeof subdevice);
    if (!sub) return false;
    NvHandle shared = allocate(ctl, root, sub, RM_USER_SHARED_DATA, &data, sizeof data);
    if (!shared) return false;
    nv_ioctl_nvos33_parameters_with_fd mapping = {
        .params = {.hClient = root, .hDevice = sub, .hMemory = shared, .length = size,
                   .flags = NVOS33_FLAGS_ACCESS_READ_ONLY},
        .fd = view
    };
    return ioctl(ctl, _IOWR(NV_IOCTL_MAGIC, NV_ESC_RM_MAP_MEMORY, nv_ioctl_nvos33_parameters_with_fd),
                 &mapping) == 0 && mapping.params.status == 0;
}

static bool read_only_view(int fd, size_t size) {
    void *result = mmap(NULL, size, PROT_READ, MAP_SHARED, fd, 0);
    if (result == MAP_FAILED) return false;
    page.data = result;
    page.size = size;
    return true;
}

static bool map_page(size_t size) {
#ifdef CENDELE_TESTING
    int fixture = open("/sys/class/gb10", O_RDONLY | O_CLOEXEC);
    if (fixture >= 0) {
        struct stat status;
        bool mapped = !fstat(fixture, &status) && (size_t)status.st_size == size && read_only_view(fixture, size);
        close(fixture);
        return mapped;
    }
#endif
    int ctl = open("/dev/nvidiactl", O_RDWR | O_CLOEXEC);
    int gpu = open("/dev/nvidia0", O_RDWR | O_CLOEXEC);
    int view = open("/dev/nvidiactl", O_RDWR | O_CLOEXEC);
    bool mapped = ctl >= 0 && gpu >= 0 && view >= 0 && map_counters(ctl, gpu, view, size) &&
                  read_only_view(view, size);
    if (view >= 0) close(view);
    if (mapped) {
        page.ctl = ctl;
        page.gpu = gpu;
        return true;
    }
    if (gpu >= 0) close(gpu);
    if (ctl >= 0) close(ctl);
    return false;
}

static void unmap_page(void) {
    munmap((void *)page.data, page.size);
    if (page.gpu >= 0) close(page.gpu);
    if (page.ctl >= 0) close(page.ctl);
    page.data = NULL;
}

static bool read_counter(const struct layout *candidate, enum counter counter, uint64_t *stamp, double *value) {
    const volatile unsigned char *group = page.data + candidate->stamps[counter];
    const volatile uint64_t *modified = (const volatile uint64_t *)group;
    for (unsigned attempt = 0; attempt < 10; ++attempt) {
        uint64_t before = __atomic_load_n(modified, __ATOMIC_ACQUIRE);
        if (!before || before >= RUSD_SEQ_START) continue;
        if (counter == TEMPERATURE) *value = *(const volatile int32_t *)(group + GB10_VALUE) / 256.0;
        else *value = *(const volatile uint32_t *)(group + GB10_VALUE);
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (before != __atomic_load_n(modified, __ATOMIC_RELAXED)) continue;
        *stamp = before;
        return true;
    }
    return false;
}

static const uint64_t trial_limit = 10000000000;
static const double stamp_tolerance = 5e9;

struct evidence {
    uint64_t first;
    uint64_t since;
    uint64_t stamp;
    unsigned advances;
};

static struct {
    uint64_t started;
    struct evidence seen[LAYOUTS][COUNTERS];
} trial;

static bool fits(const struct layout *candidate, struct evidence *seen, uint64_t now) {
    static const struct { double low, high; } ranges[] = {
        [UTILIZATION] = {0, 100}, [POWER] = {0, 1e8}, [TEMPERATURE] = {-273.15, 1000}
    };
    bool plausible = true;
    for (enum counter counter = 0; counter < COUNTERS; ++counter) {
        struct evidence *sensor = &seen[counter];
        uint64_t stamp;
        double value;
        if (!read_counter(candidate, counter, &stamp, &value)) {
            plausible = false;
            continue;
        }
        if (!sensor->stamp || stamp < sensor->stamp) *sensor = (struct evidence){.first = stamp, .since = now};
        else if (stamp > sensor->stamp) ++sensor->advances;
        sensor->stamp = stamp;
        if (sensor->advances < 2 || value < ranges[counter].low || value > ranges[counter].high) plausible = false;
    }
    if (!plausible) return false;
    const struct evidence *reference = &seen[UTILIZATION];
    double driver_rate = (double)(reference->stamp - reference->first) / (now - reference->since);
    uint64_t power = seen[POWER].stamp;
    uint64_t distance = power > reference->stamp ? power - reference->stamp : reference->stamp - power;
    return distance <= stamp_tolerance * driver_rate;
}

enum gpu_page hardware_try_page(void) {
    uint64_t now = hardware_now();
    unsigned fitting = 0;
    const bool expired = now - trial.started >= trial_limit;
    for (size_t i = 0; !expired && i < LAYOUTS; ++i) {
        if (!fits(&layouts[i], trial.seen[i], now)) continue;
        layout = &layouts[i];
        ++fitting;
    }
    if (fitting == 1) return PAGE_READY;
    if (!fitting && !expired) return PAGE_ON_TRIAL;
    unmap_page();
    return PAGE_REFUSED;
}

enum gpu_page hardware_open_page(void) {
    enum driver_support support = hardware_driver_support();
    if (support == DRIVER_SUPPORTED) {
        layout = listed_layout(hardware_driver_version());
        return map_page(layout->size) ? PAGE_READY : PAGE_REFUSED;
    }
    if (support != DRIVER_UNVERIFIED) return PAGE_REFUSED;
    for (size_t i = LAYOUTS; i-- > 0;) {
        if (!map_page(layouts[i].size)) continue;
        trial.started = hardware_now();
        return PAGE_ON_TRIAL;
    }
    return PAGE_REFUSED;
}

struct freshness {
    uint64_t stamp;
    uint64_t changed;
};

static bool current(struct freshness *sensor, uint64_t stamp) {
    uint64_t now = hardware_now();
    if (stamp != sensor->stamp) {
        sensor->changed = sensor->stamp && stamp > sensor->stamp ? now : 0;
        sensor->stamp = stamp;
    }
    return sensor->changed && now - sensor->changed < 1500000000;
}

void hardware_shared_gpu(const char *source, char *out, size_t capacity) {
    static struct freshness sensors[COUNTERS];
    enum counter counter = strcmp(source, "gpu_pct") == 0 ? UTILIZATION
                         : strcmp(source, "gpu_milliwatts") == 0 ? POWER : TEMPERATURE;
    uint64_t stamp;
    double value;
    if (read_counter(layout, counter, &stamp, &value) && current(&sensors[counter], stamp))
        snprintf(out, capacity, "%.8f", value);
}
#else
enum gpu_page hardware_open_page(void) {
    return PAGE_REFUSED;
}

enum gpu_page hardware_try_page(void) {
    return PAGE_REFUSED;
}

void hardware_shared_gpu(const char *source, char *out, size_t capacity) {
    (void)source;
    (void)out;
    (void)capacity;
}
#endif
