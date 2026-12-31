#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define HARDWARE_CAPACITY 8192

typedef void hardware_probe(const char *source, char *out, size_t capacity);

enum driver_support { DRIVER_ABSENT, DRIVER_OTHER, DRIVER_UNSUPPORTED, DRIVER_UNVERIFIED, DRIVER_SUPPORTED };
enum gpu_page { PAGE_UNOPENED, PAGE_ON_TRIAL, PAGE_READY, PAGE_REFUSED };
enum gpu_source { SOURCE_NONE, SOURCE_SHARED, SOURCE_NVML };

uint64_t hardware_now(void);
bool hardware_read_value(const char *base, const char *entry, char *out, size_t capacity);

void hardware_identify_driver(void);
const char *hardware_driver_version(void);
enum driver_support hardware_driver_support(void);
void hardware_publish_source(enum gpu_source source);

bool hardware_lists_driver(const char *version);
enum gpu_page hardware_open_page(void);
enum gpu_page hardware_try_page(void);

hardware_probe hardware_shared_gpu;
hardware_probe hardware_nvml;
hardware_probe hardware_thermal;
hardware_probe hardware_pressure;
hardware_probe hardware_ethernet;
hardware_probe hardware_rdma;
