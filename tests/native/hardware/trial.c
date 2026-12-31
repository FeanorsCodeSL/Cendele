#include "gb10.h"
#include "hardware.h"

#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static const uint64_t second = 1000000000;
static const uint64_t start = 5000000000;
static uint64_t clock_now;

uint64_t hardware_now(void) {
    return clock_now;
}

const char *hardware_driver_version(void) {
    return "580.205.01";
}

enum driver_support hardware_driver_support(void) {
    return DRIVER_UNVERIFIED;
}

static void write_page(uint64_t stamp) {
    const size_t counters[] = {GB10_UTILIZATION, GB10_LAYOUT2_POWER, GB10_TEMPERATURE};
    const uint32_t value = 31;
    int page = open("/fixture/gb10", O_CREAT | O_WRONLY, 0600);
    if (page < 0 || ftruncate(page, GB10_LAYOUT2_SIZE) != 0) {
        perror("prepare /fixture/gb10");
        _exit(1);
    }
    for (size_t i = 0; i < sizeof counters / sizeof *counters; ++i) {
        assert(pwrite(page, &stamp, sizeof stamp, (off_t)counters[i]) == sizeof stamp);
        assert(pwrite(page, &value, sizeof value, (off_t)(counters[i] + GB10_VALUE)) == sizeof value);
    }
    assert(close(page) == 0);
}

static bool page_is_mapped(void) {
    char line[512];
    bool mapped = false;
    FILE *maps = fopen("/proc/self/maps", "r");
    assert(maps);
    while (fgets(line, sizeof line, maps)) mapped |= strstr(line, "/sys/class/gb10") != NULL;
    fclose(maps);
    return mapped;
}

static enum gpu_page step(uint64_t elapsed) {
    clock_now = start + elapsed;
    return hardware_try_page();
}

static void open_frozen_page_for_nine_seconds(void) {
    clock_now = start;
    write_page(start);
    assert(hardware_open_page() == PAGE_ON_TRIAL);
    for (uint64_t elapsed = 0; elapsed <= 8; ++elapsed) assert(step(elapsed * second) == PAGE_ON_TRIAL);
    write_page(start + 9 * second);
    assert(step(9 * second) == PAGE_ON_TRIAL);
}

static void a_page_that_fits_just_before_the_limit_is_used(void) {
    open_frozen_page_for_nine_seconds();
    write_page(start + 10 * second - 1);
    assert(step(10 * second - 1) == PAGE_READY);
    assert(page_is_mapped());
}

static void a_page_that_fits_at_the_limit_is_refused(void) {
    open_frozen_page_for_nine_seconds();
    write_page(start + 10 * second);
    assert(step(10 * second) == PAGE_REFUSED);
    assert(!page_is_mapped());
}

static void a_frozen_page_is_refused_at_the_limit(void) {
    open_frozen_page_for_nine_seconds();
    assert(step(10 * second - 1) == PAGE_ON_TRIAL);
    assert(page_is_mapped());
    assert(step(10 * second) == PAGE_REFUSED);
    assert(!page_is_mapped());
}

static void run_alone(void (*test)(void), const char *name) {
    int status;
    pid_t child = fork();
    assert(child >= 0);
    if (!child) {
        test();
        _exit(0);
    }
    assert(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
    puts(name);
}

int main(void) {
    run_alone(a_page_that_fits_just_before_the_limit_is_used, "a_page_that_fits_just_before_the_limit_is_used");
    run_alone(a_page_that_fits_at_the_limit_is_refused, "a_page_that_fits_at_the_limit_is_refused");
    run_alone(a_frozen_page_is_refused_at_the_limit, "a_frozen_page_is_refused_at_the_limit");
    return 0;
}
