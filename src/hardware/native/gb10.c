#include "hardware.h"

#ifdef CENDELE_GB10
#include <driver_version.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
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

static const volatile NV00DE_SHARED_DATA *page;

static bool matches(const char *path, const char *expected) {
    char value[64];
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t n = read(fd, value, sizeof value);
    close(fd);
    if (n > 0 && value[n - 1] == '\n') --n;
    return n > 0 && (size_t)n == strlen(expected) && !memcmp(value, expected, n);
}

static NvHandle allocate(int fd, NvHandle root, NvHandle parent, NvU32 type, void *data, NvU32 size) {
    NVOS21_PARAMETERS request = {
        .hRoot = root, .hObjectParent = parent, .hClass = type, .pAllocParms = data, .paramsSize = size
    };
    if (ioctl(fd, _IOWR(NV_IOCTL_MAGIC, NV_ESC_RM_ALLOC, NVOS21_PARAMETERS), &request) || request.status)
        return 0;
    return request.hObjectNew;
}

static bool map_counters(int ctl, int gpu, int view) {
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
        .params = {.hClient = root, .hDevice = sub, .hMemory = shared, .length = sizeof *page,
                   .flags = NVOS33_FLAGS_ACCESS_READ_ONLY},
        .fd = view
    };
    return ioctl(ctl, _IOWR(NV_IOCTL_MAGIC, NV_ESC_RM_MAP_MEMORY, nv_ioctl_nvos33_parameters_with_fd),
                 &mapping) == 0 && mapping.params.status == 0;
}

static bool read_only_view(int fd) {
    void *result = mmap(NULL, sizeof *page, PROT_READ, MAP_SHARED, fd, 0);
    if (result == MAP_FAILED) return false;
    page = result;
    return true;
}

bool hardware_open_shared_gpu(void) {
#ifdef CENDELE_TESTING
    int fixture = open("/sys/class/gb10", O_RDONLY | O_CLOEXEC);
    if (fixture >= 0) {
        struct stat status;
        bool mapped = !fstat(fixture, &status) && status.st_size == sizeof *page && read_only_view(fixture);
        close(fixture);
        return mapped;
    }
#endif
    if (!matches("/sys/class/dmi/id/product_name", "NVIDIA_DGX_Spark") ||
        !matches("/sys/module/nvidia/version", CENDELE_DRIVER_VERSION)) return false;
    int ctl = open("/dev/nvidiactl", O_RDWR | O_CLOEXEC);
    int gpu = open("/dev/nvidia0", O_RDWR | O_CLOEXEC);
    int view = open("/dev/nvidiactl", O_RDWR | O_CLOEXEC);
    bool mapped = ctl >= 0 && gpu >= 0 && view >= 0 && map_counters(ctl, gpu, view) && read_only_view(view);
    if (view >= 0) close(view);
    if (!mapped) {
        if (gpu >= 0) close(gpu);
        if (ctl >= 0) close(ctl);
    }
    return mapped;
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
    static struct freshness utilization, power, heat;
    struct freshness *sensor;
    const volatile NvU64 *stamp;
    if (!strcmp(source, "gpu_pct")) {
        sensor = &utilization;
        stamp = &page->perfDevUtil.lastModifiedTimestamp;
    } else if (!strcmp(source, "gpu_milliwatts")) {
        sensor = &power;
        stamp = &page->avgPowerUsage.lastModifiedTimestamp;
    } else {
        sensor = &heat;
        stamp = &page->temperatures[RUSD_TEMPERATURE_TYPE_GPU].lastModifiedTimestamp;
    }
    for (unsigned attempt = 0; attempt < 10; ++attempt) {
        uint64_t before = __atomic_load_n(stamp, __ATOMIC_ACQUIRE);
        if (!before || before >= RUSD_SEQ_START) continue;
        double value;
        if (sensor == &utilization) value = page->perfDevUtil.info.gpuPercentBusy;
        else if (sensor == &power) value = page->avgPowerUsage.info.averageGpuPower;
        else value = page->temperatures[RUSD_TEMPERATURE_TYPE_GPU].temperature / 256.0;
        __atomic_thread_fence(__ATOMIC_ACQUIRE);
        if (before != __atomic_load_n(stamp, __ATOMIC_RELAXED)) continue;
        if (current(sensor, before)) snprintf(out, capacity, "%.8f", value);
        return;
    }
}
#else
bool hardware_open_shared_gpu(void) {
    return false;
}

void hardware_shared_gpu(const char *source, char *out, size_t capacity) {
    (void)source;
    (void)out;
    (void)capacity;
}
#endif
