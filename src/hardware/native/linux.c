#include "hardware.h"
#include <dirent.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

bool hardware_read_value(const char *base, const char *entry, char *out, size_t capacity) {
    char path[256];
    out[0] = 0;
    int size = snprintf(path, sizeof path, "%s/%s", base, entry);
    if (size < 0 || (size_t)size >= sizeof path) return false;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t n = read(fd, out, capacity);
    close(fd);
    if (n <= 0 || (size_t)n == capacity) {
        out[0] = 0;
        return false;
    }
    while (n && out[n - 1] == '\n') --n;
    out[n] = 0;
    return n > 0;
}

void hardware_pressure(const char *source, char *out, size_t capacity) {
    (void)source;
    hardware_read_value("/proc/pressure", "memory", out, capacity);
}

static bool read_zone(const char *directory, const char *source, char *out, size_t capacity) {
    char path[256];
    if (!hardware_read_value(directory, "device/path", path, sizeof path)) return false;
    const char *label = strrchr(path, '.');
    return strcmp(label ? label + 1 : path, source) == 0 && hardware_read_value(directory, "temp", out, capacity);
}

void hardware_thermal(const char *source, char *out, size_t capacity) {
    static _Thread_local char found[64];
    const char *root = "/sys/class/thermal";
    if (*found && read_zone(found, source, out, capacity)) return;
    *found = 0;
    out[0] = 0;
    DIR *zones = opendir(root);
    if (!zones) return;
    struct dirent *zone;
    while (!*found && (zone = readdir(zones))) {
        if (strncmp(zone->d_name, "thermal_zone", 12) || strlen(zone->d_name) > 24) continue;
        char directory[sizeof found];
        snprintf(directory, sizeof directory, "%s/%.24s", root, zone->d_name);
        if (read_zone(directory, source, out, capacity)) strcpy(found, directory);
    }
    closedir(zones);
}

static bool valid_name(const char *name) {
    return name[0] != '.' && strlen(name) <= 64 &&
           name[strspn(name, "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_.:")] == 0;
}

static size_t read_port(const char *base, const char *port, bool rdma, char *out, size_t capacity) {
    char index[24], state[64], rx[24], tx[24];
    if (rdma) {
        strcpy(index, "-");
        hardware_read_value(base, "state", state, sizeof state);
    } else {
        char type[16];
        if (!hardware_read_value(base, "type", type, sizeof type) || strcmp(type, "1") != 0 ||
            !hardware_read_value(base, "ifindex", index, sizeof index)) return 0;
        state[0] = 0;
    }
    hardware_read_value(base, rdma ? "counters/port_rcv_data" : "statistics/rx_bytes", rx, sizeof rx);
    hardware_read_value(base, rdma ? "counters/port_xmit_data" : "statistics/tx_bytes", tx, sizeof tx);
    const char *values[] = {index, rx, tx, state};
    for (size_t i = 0; i < sizeof values / sizeof *values; ++i) {
        if (strpbrk(values[i], "\n\r\t")) return 0;
    }
    int length = snprintf(out, capacity, "%s\t%s\t%" PRIu64 "\t%s\t%s\t%s\n",
                          port, index, hardware_now(), rx, tx, state);
    if (length < 0 || (size_t)length >= capacity) {
        out[0] = 0;
        return 0;
    }
    return length;
}

static bool virtual_interface(int directory, const char *name) {
    char target[256];
    ssize_t length = readlinkat(directory, name, target, sizeof target - 1);
    if (length <= 0) return false;
    target[length] = 0;
    return strstr(target, "/virtual/") != NULL;
}

static bool bridge_member(int directory, const char *name) {
    char path[80];
    snprintf(path, sizeof path, "%.64s/master", name);
    return faccessat(directory, path, F_OK, 0) == 0;
}

void hardware_ethernet(const char *source, char *out, size_t capacity) {
    (void)source;
    const char *root = "/sys/class/net";
    DIR *interfaces = opendir(root);
    if (!interfaces) return;
    size_t used = 0;
    for (int virtual = 0; virtual < 2; ++virtual) {
        struct dirent *item;
        rewinddir(interfaces);
        while (capacity - used >= 256 && (item = readdir(interfaces))) {
            if (!valid_name(item->d_name) || virtual_interface(dirfd(interfaces), item->d_name) != virtual ||
                (virtual && bridge_member(dirfd(interfaces), item->d_name))) continue;
            char directory[128];
            snprintf(directory, sizeof directory, "%s/%s", root, item->d_name);
            used += read_port(directory, item->d_name, false, out + used, capacity - used);
        }
    }
    closedir(interfaces);
}

void hardware_rdma(const char *source, char *out, size_t capacity) {
    (void)source;
    const char *root = "/sys/class/infiniband";
    DIR *devices = opendir(root);
    if (!devices) return;
    size_t used = 0;
    struct dirent *device;
    while (capacity - used >= 256 && (device = readdir(devices))) {
        if (!valid_name(device->d_name)) continue;
        char parent[128];
        snprintf(parent, sizeof parent, "%s/%s/ports", root, device->d_name);
        DIR *ports = opendir(parent);
        if (!ports) continue;
        struct dirent *port;
        while (capacity - used >= 256 && (port = readdir(ports))) {
            if (strspn(port->d_name, "0123456789") != strlen(port->d_name)) continue;
            char identity[65], directory[192];
            int length = snprintf(identity, sizeof identity, "%s:%s", device->d_name, port->d_name);
            if (length < 0 || (size_t)length >= sizeof identity) continue;
            snprintf(directory, sizeof directory, "%s/%s", parent, port->d_name);
            used += read_port(directory, identity, true, out + used, capacity - used);
        }
        closedir(ports);
    }
    closedir(devices);
}
