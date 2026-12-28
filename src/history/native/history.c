#include "hub.h"
#include <sqlite3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static sqlite3 *window;
static char boot[33];
static int64_t wall_epoch;
static uint64_t admitted_sequence;

uint64_t hub_history_clock(const char *query, size_t length) {
#ifdef CENDELE_TESTING
    FILE *clock = fopen("/tmp/cendele-history-ms", "r");
    if (clock) {
        unsigned long long ms;
        int valid = fscanf(clock, "%llu", &ms);
        fclose(clock);
        if (valid == 1) return ms;
    }
    if (getenv("CENDELE_TEST_TIME")) {
        static uint64_t injected;
        if (length && length <= 2048) {
            char input[2049];
            memcpy(input, query, length);
            input[length] = 0;
            const char *key = "history_ms=";
            for (char *part = strtok(input, "&"); part; part = strtok(NULL, "&")) {
                if (!strncmp(part, key, strlen(key))) {
                    char *end;
                    unsigned long long ms = strtoull(part + strlen(key), &end, 10);
                    if (!*end && ms && ms <= 9007199254740991ULL) injected = ms;
                }
            }
        }
        return injected ? injected : (uint64_t)hub_now() * 1000;
    }
#else
    (void)query;
    (void)length;
#endif
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) abort();
    return (uint64_t)now.tv_sec * 1000 + now.tv_nsec / 1000000;
}

int64_t hub_history_wall(uint64_t slot) {
    return wall_epoch + (int64_t)slot;
}

bool hub_history_start(const char *identity, size_t size) {
    if (size != sizeof boot - 1 || sqlite3_open(":memory:", &window)) return false;
    wall_epoch = hub_now() - (int64_t)(hub_history_clock(NULL, 0) / 1000);
    admitted_sequence = 0;
    memcpy(boot, identity, size);
    return sqlite3_exec(window,
        "PRAGMA temp_store=MEMORY;"
        "CREATE TABLE contact(id TEXT PRIMARY KEY, anchor TEXT NOT NULL);"
        "CREATE TABLE source(id TEXT, slot INTEGER, observation TEXT);"
        "CREATE INDEX source_agent ON source(id);"
        "CREATE INDEX source_slot ON source(slot);"
        "CREATE TABLE pending(id TEXT, slot INTEGER, ms INTEGER, admitted INTEGER, keys TEXT, point TEXT, "
            "PRIMARY KEY(id,slot));"
        "CREATE TABLE points(revision INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, slot INTEGER, admitted INTEGER, "
            "point TEXT, UNIQUE(id,slot));"
        "CREATE INDEX point_expiry ON points(slot);"
        "CREATE INDEX point_changes ON points(id,revision);"
        "CREATE INDEX point_latest ON points(id,admitted DESC);"
        "CREATE TABLE seen(id TEXT, name TEXT, slot INTEGER, ms INTEGER, PRIMARY KEY(id,name));"
        "CREATE INDEX sensor_expiry ON seen(slot);"
        "CREATE INDEX sensor_age ON seen(id,ms DESC);",
        NULL, NULL, NULL) == SQLITE_OK;
}

static sqlite3_stmt *prepare(const char *sql) {
    sqlite3_stmt *statement = NULL;
    if (sqlite3_prepare_v2(window, sql, -1, &statement, NULL)) abort();
    return statement;
}

static void bind_text(sqlite3_stmt *statement, int index, const char *text, size_t length) {
    if (sqlite3_bind_text(statement, index, text, (int)length, SQLITE_STATIC)) abort();
}

static void run(sqlite3_stmt *statement) {
    if (sqlite3_step(statement) != SQLITE_DONE) abort();
    sqlite3_finalize(statement);
}

void hub_history_add(const char *id, size_t length, const char *anchor, size_t anchor_size,
                     uint64_t slot, uint64_t ms, const char *keys, size_t keys_size,
                     const char *point, size_t point_size, const char *source, size_t source_size) {
    sqlite3_stmt *contact = prepare("INSERT OR REPLACE INTO contact VALUES(?,?)");
    bind_text(contact, 1, id, length);
    bind_text(contact, 2, anchor, anchor_size);
    run(contact);
    uint64_t admitted = ++admitted_sequence;
    sqlite3_stmt *incoming = prepare("INSERT OR REPLACE INTO pending VALUES(?,?,?,?,?,?)");
    bind_text(incoming, 1, id, length);
    sqlite3_bind_int64(incoming, 2, slot);
    sqlite3_bind_int64(incoming, 3, ms);
    sqlite3_bind_int64(incoming, 4, admitted);
    bind_text(incoming, 5, keys, keys_size);
    bind_text(incoming, 6, point, point_size);
    run(incoming);
    sqlite3_stmt *append = prepare("INSERT INTO source VALUES(?,?,?)");
    bind_text(append, 1, id, length);
    sqlite3_bind_int64(append, 2, slot);
    bind_text(append, 3, source, source_size);
    run(append);
    sqlite3_stmt *trim = prepare("DELETE FROM source WHERE id=?1 AND rowid < "
                                 "(SELECT rowid FROM source WHERE id=?1 ORDER BY rowid DESC LIMIT 1 OFFSET 59)");
    bind_text(trim, 1, id, length);
    run(trim);
}

static void advance(const char *sql, uint64_t slot) {
    sqlite3_stmt *statement = prepare(sql);
    sqlite3_bind_int64(statement, 1, slot);
    run(statement);
}

void hub_history_advance(uint64_t now, uint64_t oldest) {
    advance("INSERT OR REPLACE INTO points(id,slot,admitted,point) SELECT id,slot,admitted,point FROM pending "
            "WHERE slot<=? ORDER BY slot", now);
    advance("INSERT INTO seen SELECT p.id,j.value,p.slot,p.ms FROM pending p,json_each(p.keys) j "
            "WHERE p.slot<=? ORDER BY p.slot,p.ms "
            "ON CONFLICT(id,name) DO UPDATE SET slot=max(seen.slot,excluded.slot),ms=max(seen.ms,excluded.ms)", now);
    advance("DELETE FROM pending WHERE slot<=?", now);
    advance("DELETE FROM points WHERE slot<?", oldest);
    advance("DELETE FROM source WHERE slot<?", oldest);
    advance("DELETE FROM seen WHERE slot<?", oldest);
}

uint64_t hub_history_page(uint64_t after, uint64_t limit) {
    sqlite3_stmt *rows = prepare("SELECT revision,length(CAST(point AS BLOB)) FROM points "
                                 "WHERE revision>? ORDER BY revision");
    sqlite3_bind_int64(rows, 1, after);
    uint64_t end = after;
    while (sqlite3_step(rows) == SQLITE_ROW) {
        uint64_t bytes = sqlite3_column_int64(rows, 1) + 1;
        if (bytes > limit) break;
        limit -= bytes;
        end = sqlite3_column_int64(rows, 0);
    }
    sqlite3_finalize(rows);
    return end;
}

static const struct { const char *kind; const char *sql; } reads[] = {
    {"revision", "SELECT coalesce(max(revision),0) FROM points"},
    {"contact", "SELECT anchor FROM contact WHERE id=?1"},
    {"source", "SELECT '['||coalesce(group_concat(observation),'')||']' FROM "
               "(SELECT observation FROM source WHERE id=?1 ORDER BY rowid)"},
    {"point", "SELECT point FROM points WHERE id=?1 AND slot=?2"},
    {"latest", "SELECT json_extract(point,'$.observation') FROM points WHERE id=?1 ORDER BY admitted DESC LIMIT 1"},
    {"freshness", "SELECT json_group_object(name,max(0,?2-ms)) FROM "
                  "(SELECT name,ms FROM seen WHERE id=?1 ORDER BY ms DESC LIMIT 1024)"},
    {"points", "SELECT '['||coalesce(group_concat(point),'')||']' FROM "
               "(SELECT point FROM points WHERE id=?1 AND revision>?2 AND revision<=?3 ORDER BY slot)"}
};

uint64_t hub_history_read(const char *kind, size_t length, const char *id, size_t id_length,
                          uint64_t first, uint64_t last, char *out, size_t capacity) {
    if (length == 4 && !memcmp(kind, "boot", length)) {
        if (capacity >= sizeof boot - 1) memcpy(out, boot, sizeof boot - 1);
        return sizeof boot - 1;
    }
    for (size_t i = 0; i < sizeof reads / sizeof *reads; i++) {
        if (strlen(reads[i].kind) != length || memcmp(kind, reads[i].kind, length)) continue;
        sqlite3_stmt *statement = prepare(reads[i].sql);
        int count = sqlite3_bind_parameter_count(statement);
        if (count > 0) bind_text(statement, 1, id, id_length);
        if (count > 1) sqlite3_bind_int64(statement, 2, first);
        if (count > 2) sqlite3_bind_int64(statement, 3, last);
        size_t size = 0;
        if (sqlite3_step(statement) == SQLITE_ROW) {
            const unsigned char *value = sqlite3_column_text(statement, 0);
            size = sqlite3_column_bytes(statement, 0);
            if (size && size <= capacity) memcpy(out, value, size);
        }
        sqlite3_finalize(statement);
        return size;
    }
    abort();
}

void hub_history_revise(const char *id, size_t length, uint64_t slot, const char *path, size_t path_size,
                        const char *value, size_t value_size) {
    const char *queries[] = {
        "UPDATE pending SET point=json_replace(point,?3,json(?4)) WHERE id=?1 AND slot=?2 "
            "AND json_type(point,?3) IS NOT NULL AND json_extract(point,?3) IS NOT json(?4)",
        "INSERT OR REPLACE INTO points(id,slot,admitted,point) "
            "SELECT id,slot,admitted,json_replace(point,?3,json(?4)) "
            "FROM points WHERE id=?1 AND slot=?2 AND json_type(point,?3) IS NOT NULL "
            "AND json_extract(point,?3) IS NOT json(?4)"
    };
    for (size_t i = 0; i < sizeof queries / sizeof *queries; ++i) {
        sqlite3_stmt *statement = prepare(queries[i]);
        bind_text(statement, 1, id, length);
        sqlite3_bind_int64(statement, 2, slot);
        bind_text(statement, 3, path, path_size);
        bind_text(statement, 4, value, value_size);
        run(statement);
    }
}
