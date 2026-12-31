#pragma once

#include <stddef.h>

enum {
    GB10_UTILIZATION = 1976,
    GB10_TEMPERATURE = 2296,
    GB10_VALUE = 8,
    GB10_LAYOUT1_SIZE = 2600,
    GB10_LAYOUT1_POWER = 2416,
    GB10_LAYOUT2_SIZE = 2608,
    GB10_LAYOUT2_POWER = 2424
};

#define GB10_ASSERT_COUNTER(group, reading, offset) \
    _Static_assert(offsetof(NV00DE_SHARED_DATA, group.lastModifiedTimestamp) == (offset) && \
                   offsetof(NV00DE_SHARED_DATA, group.reading) == (offset) + GB10_VALUE && \
                   sizeof(((NV00DE_SHARED_DATA *)0)->group.reading) == 4, "Moved GPU counter: " #group)

#define GB10_ASSERT_LAYOUT(size, power) \
    _Static_assert(sizeof(NV00DE_SHARED_DATA) == (size), "Resized GPU telemetry page"); \
    GB10_ASSERT_COUNTER(perfDevUtil, info.gpuPercentBusy, GB10_UTILIZATION); \
    GB10_ASSERT_COUNTER(avgPowerUsage, info.averageGpuPower, power); \
    GB10_ASSERT_COUNTER(temperatures[RUSD_TEMPERATURE_TYPE_GPU], temperature, GB10_TEMPERATURE)
