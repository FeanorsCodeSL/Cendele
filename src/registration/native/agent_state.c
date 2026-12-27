#include <fcntl.h>
#include <openssl/evp.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <string.h>
#include <unistd.h>

#define AGENT_DIRECTORY "/var/lib/cendele"
#define AGENT_FILE "agent.json"

static int directory = -1;

bool agent_open_state(bool pairing) {
    struct stat status;
    umask(0077);
    directory = open(AGENT_DIRECTORY, O_DIRECTORY | O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    return geteuid() != 0 && directory >= 0 && fstat(directory, &status) == 0 &&
           status.st_uid == geteuid() && (status.st_mode & 0777) == 0700 &&
           (!pairing || (faccessat(directory, ".", W_OK, 0) == 0 &&
                         flock(directory, LOCK_EX | LOCK_NB) == 0));
}

uint64_t agent_load(unsigned char *out, size_t capacity) {
    struct stat status;
    int fd = openat(directory, AGENT_FILE, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return 0;
    bool ok = fstat(fd, &status) == 0 && S_ISREG(status.st_mode) && status.st_nlink == 1 &&
              status.st_uid == geteuid() && (status.st_mode & 0777) == 0600 &&
              status.st_size > 0 && (size_t)status.st_size <= capacity &&
              read(fd, out, capacity) == status.st_size;
    close(fd);
    return ok ? status.st_size : 0;
}

bool agent_store(const unsigned char *data, size_t length) {
    char stage[] = AGENT_DIRECTORY "/.agent-XXXXXX";
    int fd = mkstemp(stage);
    if (fd < 0) return false;
    bool ok = write(fd, data, length) == (ssize_t)length && fsync(fd) == 0;
    ok = close(fd) == 0 && ok;
    if (!ok || renameat(AT_FDCWD, stage, directory, AGENT_FILE) != 0) {
        unlink(stage);
        return false;
    }
    return fsync(directory) == 0;
}

uint64_t agent_prompt(unsigned char *out, size_t capacity) {
    if (isatty(STDIN_FILENO)) {
        char input[34] = {0};
        bool ok = EVP_read_pw_string(input, sizeof input, "Pairing code: ", 0) == 0;
        size_t length = ok ? strlen(input) : 0;
        if (length > capacity) length = 0;
        memcpy(out, input, length);
        OPENSSL_cleanse(input, sizeof input);
        return length;
    }
    size_t length = 0;
    int c;
    while ((c = getchar()) != EOF && c != '\n' && c != '\r') {
        if (length == capacity) return 0;
        out[length++] = (unsigned char)c;
    }
    return ferror(stdin) ? 0 : length;
}
