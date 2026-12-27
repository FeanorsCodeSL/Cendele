#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define HARDWARE_CAPACITY 8192

typedef void hardware_probe(const char *source, char *out, size_t capacity);

uint64_t hardware_now(void);
bool hardware_open_shared_gpu(void);
hardware_probe hardware_shared_gpu;
hardware_probe hardware_nvml;
hardware_probe hardware_thermal;
hardware_probe hardware_pressure;
hardware_probe hardware_ethernet;
hardware_probe hardware_rdma;
