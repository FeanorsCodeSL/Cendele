#include "hub.h"
#include <sqlite3.h>
#include <stdlib.h>
#include <string.h>

static sqlite3 *database;
static char *cache;
static size_t cached_size;

void hub_membership_cache(const char *data, size_t size) {
    char *next = realloc(cache, size);
    if (!next) abort();
    cache = next;
    memcpy(cache, data, size);
    cached_size = size;
}

uint64_t hub_membership_read(char *out, size_t capacity) {
    if (cached_size <= capacity) memcpy(out, cache, cached_size);
    return cached_size;
}

static sqlite3_stmt *prepare(const char *sql) {
    sqlite3_stmt *statement = NULL;
    if (sqlite3_prepare_v2(database, sql, -1, &statement, NULL)) return NULL;
    return statement;
}

bool hub_membership_open(void) {
    if (!hub_open_database(&database, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW)) return false;
    sqlite3_stmt *version = prepare("PRAGMA user_version");
    int schema = version && sqlite3_step(version) == SQLITE_ROW ? sqlite3_column_int(version, 0) : -1;
    sqlite3_finalize(version);
    if (schema != 1 && schema != 2 && schema != 3) return false;
    if (schema == 1 && sqlite3_exec(database,
            "BEGIN IMMEDIATE;"
            "CREATE TABLE membership(id INTEGER PRIMARY KEY CHECK(id=1), "
                "choices TEXT NOT NULL CHECK(json_valid(choices))) STRICT;"
            "INSERT INTO membership VALUES(1,'[]');"
            "PRAGMA user_version=3;"
            "COMMIT;", NULL, NULL, NULL)) {
        sqlite3_exec(database, "ROLLBACK;", NULL, NULL, NULL);
        return false;
    }
    if (schema == 2 && sqlite3_exec(database,
            "BEGIN IMMEDIATE;"
            "UPDATE membership SET choices='[]' WHERE id=1;"
            "PRAGMA user_version=3;"
            "COMMIT;", NULL, NULL, NULL)) {
        sqlite3_exec(database, "ROLLBACK;", NULL, NULL, NULL);
        return false;
    }
    sqlite3_stmt *settings = prepare("SELECT choices FROM membership WHERE id=1");
    bool valid = settings && sqlite3_step(settings) == SQLITE_ROW;
    if (valid) {
        const char *data = (const char *)sqlite3_column_text(settings, 0);
        int size = sqlite3_column_bytes(settings, 0);
        valid = data && size > 0 && size <= 1048576;
        if (valid) hub_membership_cache(data, size);
    }
    sqlite3_finalize(settings);
    return valid;
}

bool hub_membership_save(const char *choices, size_t size) {
    if (!size || size > 1048576) return false;
    sqlite3_stmt *statement = prepare("UPDATE membership SET choices=? WHERE id=1");
    bool saved = statement && !sqlite3_bind_text(statement, 1, choices, (int)size, SQLITE_STATIC) &&
                 sqlite3_step(statement) == SQLITE_DONE && sqlite3_changes(database) == 1;
    sqlite3_finalize(statement);
    return saved;
}
