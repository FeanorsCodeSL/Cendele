#include "hub.h"
#include <arpa/inet.h>
#include <ctype.h>
#include <dirent.h>
#include <fcntl.h>
#include <openssl/rand.h>
#include <sqlite3.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

static sqlite3 *database;

typedef struct {
    unsigned char salt[16];
    unsigned char verifier[32];
    char name[HOST_LENGTH + 1];
    char fingerprint[TOKEN_LENGTH + 1];
} Administrator;

static Administrator administrator;

int64_t hub_now(void) {
#ifdef CENDELE_TESTING
    char value[32] = {0};
    FILE *clock = fopen("/tmp/cendele-time", "r");
    const char *test_time = getenv("CENDELE_TEST_TIME");
    if (clock) {
        if (fgets(value, sizeof value, clock)) test_time = value;
        fclose(clock);
    }
    if (test_time) return strtoll(test_time, NULL, 10);
#endif
    return time(NULL);
}

void hex_encode(const unsigned char bytes[32], char hex[TOKEN_LENGTH + 1]) {
    const char digits[] = "0123456789abcdef";
    for (size_t i = 0; i < 32; ++i) {
        hex[2*i] = digits[bytes[i] >> 4];
        hex[2*i + 1] = digits[bytes[i] & 15];
    }
    hex[TOKEN_LENGTH] = 0;
}

bool secure_file(const char *path) {
    struct stat status;
    return lstat(path, &status) == 0 && S_ISREG(status.st_mode) && status.st_uid == geteuid() &&
           status.st_nlink == 1 && (status.st_mode & 077) == 0;
}

static bool storage_ready(void) {
    struct stat status;
    umask(077);
    return lstat("/data", &status) == 0 && S_ISDIR(status.st_mode) && status.st_uid == geteuid() &&
           (status.st_mode & 077) == 0;
}

static bool valid_dns_name(const char *name) {
    size_t label = 0;
    bool alphabetic = false;
    for (const char *p = name; *p; ++p) {
        if (*p == '.') {
            if (!label || p[-1] == '-') return false;
            label = 0;
        } else {
            if (!isalnum((unsigned char)*p) && (*p != '-' || !label)) return false;
            if (++label > 63) return false;
            if (isalpha((unsigned char)*p)) alphabetic = true;
        }
    }
    return alphabetic && label && name[strlen(name) - 1] != '-';
}

static bool configure_name(const char *name, size_t length) {
    if (!length || length > HOST_LENGTH || memchr(name, 0, length)) return false;
    for (size_t i = 0; i < length; ++i) identity.name[i] = tolower((unsigned char)name[i]);
    identity.name[length] = 0;
    struct in6_addr address;
    if (inet_pton(AF_INET6, identity.name, &address) == 1) {
        if (!inet_ntop(AF_INET6, &address, identity.name, sizeof identity.name)) return false;
        snprintf(identity.authority, sizeof identity.authority, "[%s]", identity.name);
    } else {
        if (!valid_dns_name(identity.name) && inet_pton(AF_INET, identity.name, &address) != 1) return false;
        strcpy(identity.authority, identity.name);
    }
    return true;
}

static bool derive_password(const char *password, unsigned char out[32]) {
    return EVP_PBE_scrypt(password, strlen(password), administrator.salt, sizeof administrator.salt,
                          32768, 8, 3, 64 * 1024 * 1024, out, 32) == 1;
}

static bool set_password(void) {
    struct termios original;
    bool terminal = isatty(STDIN_FILENO);
    if (terminal) {
        if (tcgetattr(STDIN_FILENO, &original)) return false;
        struct termios hidden = original;
        hidden.c_lflag &= ~ECHO;
        if (tcsetattr(STDIN_FILENO, TCSANOW, &hidden)) return false;
    }
    fputs("Administrator password (12–256 bytes): ", stderr);
    char password[PASSWORD_LIMIT + 3] = {0};
    bool read = fgets(password, sizeof password, stdin) != NULL;
    if (terminal && tcsetattr(STDIN_FILENO, TCSANOW, &original)) read = false;
    fputc('\n', stderr);
    size_t length = strcspn(password, "\r\n");
    password[length] = 0;
    bool ok = read && length >= 12 && length <= PASSWORD_LIMIT &&
              RAND_bytes(administrator.salt, sizeof administrator.salt) &&
              derive_password(password, administrator.verifier);
    OPENSSL_cleanse(password, sizeof password);
    return ok;
}

static bool execute(const char *sql) {
    return sqlite3_exec(database, sql, NULL, NULL, NULL) == SQLITE_OK;
}

static sqlite3_stmt *prepare(const char *sql) {
    sqlite3_stmt *statement = NULL;
    if (sqlite3_prepare_v2(database, sql, -1, &statement, NULL) != SQLITE_OK) return NULL;
    return statement;
}

static uint64_t busy_budget_ms = HUB_DB_BUSY_TIMEOUT_MS;
static uint64_t last_busy_ms;
static bool busy_seen;
static bool busy_exhausted;

static bool monotonic_ms(uint64_t *out) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) return false;
    *out = (uint64_t)now.tv_sec * 1000ULL + (uint64_t)now.tv_nsec / 1000000ULL;
    return true;
}

void hub_database_idle(uint64_t idle_ms) {
    if (idle_ms < HUB_DB_BUSY_IDLE_MS || busy_exhausted) return;
    busy_budget_ms = HUB_DB_BUSY_TIMEOUT_MS;
}

static int hub_busy_wait(void *unused, int prior_calls) {
    static const uint32_t delays[] = {1, 2, 5, 10, 15, 20, 25, 25, 25, 50, 50, 100};
    (void)unused;
    uint64_t now;
    if (!monotonic_ms(&now)) return 0;
    if (prior_calls == 0 && busy_seen && now >= last_busy_ms &&
        now - last_busy_ms >= HUB_DB_BUSY_TIMEOUT_MS) {
        busy_budget_ms = HUB_DB_BUSY_TIMEOUT_MS;
        busy_exhausted = false;
    }
    if (busy_budget_ms == 0) {
        busy_seen = true;
        busy_exhausted = true;
        last_busy_ms = now;
        return 0;
    }
#ifdef CENDELE_TESTING
    if (prior_calls == 0) unlink(HUB_DB ".waiting");
#endif
    size_t index = prior_calls < 0 ? 0 : (size_t)prior_calls;
    if (index >= sizeof delays / sizeof delays[0]) index = sizeof delays / sizeof delays[0] - 1;
    uint64_t step = delays[index];
    if (step > busy_budget_ms) step = busy_budget_ms;
    struct timespec pause = { .tv_sec = (time_t)(step / 1000), .tv_nsec = (long)((step % 1000) * 1000000ULL) };
    nanosleep(&pause, NULL);
    uint64_t after = 0;
    bool measured = monotonic_ms(&after) && after > now;
    uint64_t spent = measured ? after - now : step;
    if (spent >= busy_budget_ms) {
        busy_budget_ms = 0;
        busy_exhausted = true;
    } else {
        busy_budget_ms -= spent;
    }
    busy_seen = true;
    last_busy_ms = measured ? after : now + step;
    return 1;
}

bool hub_open_database(sqlite3 **out, int flags) {
    *out = NULL;
    if (sqlite3_open_v2(HUB_DB, out, flags, NULL) != SQLITE_OK ||
        sqlite3_busy_handler(*out, hub_busy_wait, NULL) != SQLITE_OK) {
        sqlite3_close(*out);
        *out = NULL;
        return false;
    }
    return true;
}

static bool create_database(void) {
    strcpy(administrator.name, identity.name);
    strcpy(administrator.fingerprint, identity.fingerprint);
    unsigned char digest[32];
    if (!SHA256((void *)&administrator, sizeof administrator, digest) ||
        !hub_open_database(&database, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOFOLLOW) ||
        !execute("BEGIN;"
                 "CREATE TABLE administrator(id INTEGER PRIMARY KEY CHECK(id=1), account BLOB NOT NULL, digest BLOB NOT NULL) STRICT;"
                 "CREATE TABLE sessions(verifier BLOB PRIMARY KEY CHECK(length(verifier)=32), expires INTEGER NOT NULL) STRICT;"
                 "CREATE TABLE failures(peer TEXT NOT NULL, operation TEXT NOT NULL, occurred INTEGER NOT NULL) STRICT;")) return false;
    sqlite3_stmt *statement = prepare("INSERT INTO administrator VALUES(1,?,?)");
    bool ok = statement && !sqlite3_bind_blob(statement, 1, &administrator, sizeof administrator, SQLITE_STATIC) &&
              !sqlite3_bind_blob(statement, 2, digest, sizeof digest, SQLITE_STATIC) &&
              sqlite3_step(statement) == SQLITE_DONE;
    sqlite3_finalize(statement);
    return ok && execute("COMMIT");
}

bool hub_initialize(const char *name, size_t length) {
    if (!configure_name(name, length) || !storage_ready()) return false;
    DIR *dir = opendir("/data");
    if (!dir) return false;
    bool empty = flock(dirfd(dir), LOCK_EX | LOCK_NB) == 0;
    struct dirent *entry;
    while (empty && (entry = readdir(dir))) {
        if (strcmp(entry->d_name, ".") && strcmp(entry->d_name, "..")) empty = false;
    }
    bool ready = empty && set_password() && create_issuer() && create_database();
    closedir(dir);
    if (!ready || !hub_renew()) return false;
    printf("Public trust certificate: %s\nIssuer SHA-256: %s\n", ISSUER_CERT, identity.fingerprint);
    fflush(stdout);
    return true;
}

static bool healthy_database(void) {
    sqlite3_stmt *check = prepare("PRAGMA integrity_check(1)");
    bool valid = check && sqlite3_step(check) == SQLITE_ROW &&
                 strcmp((const char *)sqlite3_column_text(check, 0), "ok") == 0;
    sqlite3_finalize(check);
    return valid && execute("SELECT verifier, expires FROM sessions LIMIT 0;"
                            "SELECT peer, operation, occurred FROM failures LIMIT 0");
}

bool hub_open(void) {
    if (!storage_ready() || !secure_file(HUB_DB) ||
        !hub_open_database(&database, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW) ||
        !healthy_database()) return false;
    sqlite3_stmt *statement = prepare("SELECT account,digest FROM administrator WHERE id=1");
    bool ok = statement && sqlite3_step(statement) == SQLITE_ROW &&
              sqlite3_column_bytes(statement, 0) == sizeof administrator &&
              sqlite3_column_bytes(statement, 1) == 32;
    if (ok) {
        unsigned char digest[32];
        memcpy(&administrator, sqlite3_column_blob(statement, 0), sizeof administrator);
        ok = SHA256((void *)&administrator, sizeof administrator, digest) &&
             CRYPTO_memcmp(digest, sqlite3_column_blob(statement, 1), sizeof digest) == 0 &&
             administrator.fingerprint[TOKEN_LENGTH] == 0 &&
             configure_name(administrator.name, strnlen(administrator.name, sizeof administrator.name));
    }
    sqlite3_finalize(statement);
    if (!ok) return false;
    strcpy(identity.fingerprint, administrator.fingerprint);
    return load_trust();
}

int32_t hub_verify(void) {
    const char *password = form_value("password");
    unsigned char verifier[32];
    if (!password || strlen(password) > PASSWORD_LIMIT) return 0;
    if (!derive_password(password, verifier)) return -1;
    bool valid = CRYPTO_memcmp(verifier, administrator.verifier, sizeof verifier) == 0;
    OPENSSL_cleanse(verifier, sizeof verifier);
    return valid ? 1 : 0;
}

int32_t hub_attempts(const char *operation, size_t length, int64_t since) {
    sqlite3_stmt *count = prepare("SELECT count(*) FROM failures WHERE peer=? AND operation=? AND occurred>?");
    int failures = -1;
    if (count && !sqlite3_bind_text(count, 1, client_address(), -1, SQLITE_STATIC) &&
        !sqlite3_bind_text(count, 2, operation, (int)length, SQLITE_STATIC) &&
        !sqlite3_bind_int64(count, 3, since) && sqlite3_step(count) == SQLITE_ROW) {
        failures = sqlite3_column_int(count, 0);
    }
    sqlite3_finalize(count);
    return failures;
}

bool hub_record(const char *operation, size_t length, bool success) {
    sqlite3_stmt *prune = prepare("DELETE FROM failures WHERE occurred<=?");
    bool ok = prune && !sqlite3_bind_int64(prune, 1, hub_now() - 60) && sqlite3_step(prune) == SQLITE_DONE;
    sqlite3_finalize(prune);
    if (!ok) return false;
    sqlite3_stmt *statement = prepare(success ? "DELETE FROM failures WHERE peer=? AND operation=?" :
                                               "INSERT INTO failures VALUES(?,?,?)");
    ok = statement && !sqlite3_bind_text(statement, 1, client_address(), -1, SQLITE_STATIC) &&
         !sqlite3_bind_text(statement, 2, operation, (int)length, SQLITE_STATIC) &&
         (success || !sqlite3_bind_int64(statement, 3, hub_now())) && sqlite3_step(statement) == SQLITE_DONE;
    sqlite3_finalize(statement);
    return ok;
}

static bool new_token(char token[TOKEN_LENGTH + 1]) {
    unsigned char secret[32];
    if (!RAND_bytes(secret, sizeof secret)) return false;
    hex_encode(secret, token);
    return true;
}

static char csrf[TOKEN_LENGTH + 1];

const char *csrf_token(void) {
    return csrf;
}

static bool derive_csrf(const char *cookie) {
    unsigned char digest[32];
    if (!cookie || !SHA256((const unsigned char *)cookie, TOKEN_LENGTH, digest)) return false;
    hex_encode(digest, csrf);
    return true;
}

bool hub_issue_challenge(void) {
    char token[TOKEN_LENGTH + 1];
    const char *current = cookie_value(true);
    if (current) return derive_csrf(current);
    if (!new_token(token) || !derive_csrf(token)) return false;
    set_cookie(true, token, 600);
    return true;
}

bool hub_forged(bool login) {
    const char *submitted = form_value("csrf");
    return !submitted || strlen(submitted) != TOKEN_LENGTH || !derive_csrf(cookie_value(login)) ||
           CRYPTO_memcmp(csrf, submitted, TOKEN_LENGTH) != 0;
}

static bool session_hash(const char *token, unsigned char digest[32]) {
    unsigned char input[TOKEN_LENGTH + 1] = {1};
    if (!token) return false;
    memcpy(input + 1, token, TOKEN_LENGTH);
    return SHA256(input, sizeof input, digest) != NULL;
}

bool hub_create_session(int64_t lifetime, int32_t capacity) {
    char token[TOKEN_LENGTH + 1];
    unsigned char digest[32];
    if (!new_token(token) || !session_hash(token, digest) || !execute("BEGIN IMMEDIATE")) return false;
    sqlite3_stmt *prune = prepare("DELETE FROM sessions WHERE expires<=? OR rowid NOT IN "
                                  "(SELECT rowid FROM sessions ORDER BY expires DESC, rowid DESC LIMIT ?)");
    bool ok = prune && !sqlite3_bind_int64(prune, 1, hub_now()) && !sqlite3_bind_int(prune, 2, capacity - 1) &&
              sqlite3_step(prune) == SQLITE_DONE;
    sqlite3_finalize(prune);
    sqlite3_stmt *add = prepare("INSERT INTO sessions VALUES(?,?)");
    ok = ok && add && !sqlite3_bind_blob(add, 1, digest, sizeof digest, SQLITE_STATIC) &&
         !sqlite3_bind_int64(add, 2, hub_now() + lifetime) && sqlite3_step(add) == SQLITE_DONE;
    sqlite3_finalize(add);
    if (!ok || !execute("COMMIT")) {
        execute("ROLLBACK");
        return false;
    }
    set_cookie(false, token, lifetime);
    set_cookie(true, "", 0);
    return true;
}

bool hub_valid_session(void) {
    const char *token = cookie_value(false);
    unsigned char digest[32];
    if (!session_hash(token, digest)) return false;
    sqlite3_stmt *lookup = prepare("SELECT 1 FROM sessions WHERE verifier=? AND expires>?");
    bool ok = lookup && !sqlite3_bind_blob(lookup, 1, digest, sizeof digest, SQLITE_STATIC) &&
              !sqlite3_bind_int64(lookup, 2, hub_now()) && sqlite3_step(lookup) == SQLITE_ROW;
    sqlite3_finalize(lookup);
    return ok && derive_csrf(token);
}

bool hub_revoke_session(void) {
    unsigned char digest[32];
    if (!session_hash(cookie_value(false), digest)) return false;
    sqlite3_stmt *remove = prepare("DELETE FROM sessions WHERE verifier=?");
    bool ok = remove && !sqlite3_bind_blob(remove, 1, digest, sizeof digest, SQLITE_STATIC) &&
              sqlite3_step(remove) == SQLITE_DONE;
    sqlite3_finalize(remove);
    if (ok) set_cookie(false, "", 0);
    return ok;
}
