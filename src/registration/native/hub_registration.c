#include "hub.h"
#include <openssl/rand.h>
#include <sqlite3.h>
#include <stdlib.h>
#include <string.h>

static sqlite3 *registry;

static bool execute(const char *sql) {
    return sqlite3_exec(registry, sql, NULL, NULL, NULL) == SQLITE_OK;
}

static sqlite3_stmt *prepare(const char *sql) {
    sqlite3_stmt *statement = NULL;
    if (sqlite3_prepare_v2(registry, sql, -1, &statement, NULL)) return NULL;
    return statement;
}

static bool bind_text(sqlite3_stmt *statement, int index, const char *value, size_t length) {
    return !sqlite3_bind_text(statement, index, value, (int)length, SQLITE_STATIC);
}

bool hub_registration_open(void) {
    if (sqlite3_open_v2(HUB_DB, &registry, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW, NULL)) return false;
    sqlite3_stmt *version = prepare("PRAGMA user_version");
    int schema = version && sqlite3_step(version) == SQLITE_ROW ? sqlite3_column_int(version, 0) : -1;
    sqlite3_finalize(version);
    if (schema < 0) return false;
    if (schema == 0 && !execute(
        "BEGIN IMMEDIATE;"
        "CREATE TABLE agents("
            "id TEXT PRIMARY KEY CHECK(length(id)=64 AND id NOT GLOB '*[^a-f0-9]*'),"
            "name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK(length(name) BETWEEN 1 AND 96),"
            "verifier BLOB UNIQUE CHECK(length(verifier)=32),"
            "pending BLOB UNIQUE CHECK(length(pending)=32),"
            "expires INTEGER,"
            "CHECK((pending IS NULL)=(expires IS NULL)),"
            "CHECK(verifier IS NOT NULL OR pending IS NOT NULL)"
        ") STRICT;"
        "PRAGMA user_version=1;"
        "COMMIT;")) return false;
    return execute("SELECT id,name,verifier,pending,expires FROM agents LIMIT 0;"
                   "PRAGMA temp_store=MEMORY;"
                   "CREATE TEMP TABLE live("
                       "id TEXT PRIMARY KEY,generation TEXT NOT NULL,"
                       "sequence INTEGER NOT NULL,tick INTEGER NOT NULL,latest TEXT,latest_slot INTEGER"
                   ") STRICT;");
}

bool hub_random_hex(char *output, size_t length) {
    unsigned char bytes[32];
    char encoded[TOKEN_LENGTH + 1];
    if (length > TOKEN_LENGTH || RAND_bytes(bytes, sizeof bytes) != 1) return false;
    hex_encode(bytes, encoded);
    memcpy(output, encoded, length);
    OPENSSL_cleanse(bytes, sizeof bytes);
    OPENSSL_cleanse(encoded, sizeof encoded);
    return true;
}

static bool clear_pending(const char *id, size_t length, int64_t now) {
    if (!length) {
        sqlite3_stmt *expired = prepare("SELECT 1 FROM agents WHERE expires<=? LIMIT 1");
        int result = expired && !sqlite3_bind_int64(expired, 1, now) ? sqlite3_step(expired) : SQLITE_ERROR;
        sqlite3_finalize(expired);
        if (result != SQLITE_ROW) return result == SQLITE_DONE;
    }
    const char *statements[] = {
        "DELETE FROM agents WHERE verifier IS NULL AND (expires<=? OR id=?)",
        "UPDATE agents SET pending=NULL,expires=NULL WHERE pending IS NOT NULL AND (expires<=? OR id=?)"
    };
    for (size_t i = 0; i < 2; ++i) {
        sqlite3_stmt *statement = prepare(statements[i]);
        bool ok = statement && !sqlite3_bind_int64(statement, 1, now) &&
                  bind_text(statement, 2, id, length) && sqlite3_step(statement) == SQLITE_DONE;
        sqlite3_finalize(statement);
        if (!ok) return false;
    }
    return true;
}

bool hub_clear_pairings(const char *id, size_t length) {
    return clear_pending(id, length, hub_now());
}

int32_t hub_reserve_pairing(const char *name, size_t length, const char *replace, size_t replace_length,
                            const char *code, size_t code_length, int64_t expires, char *out, size_t capacity) {
    unsigned char digest[32];
    char id[TOKEN_LENGTH];
    if (capacity != TOKEN_LENGTH || (replace_length && replace_length != capacity) ||
        !SHA256((const unsigned char *)code, code_length, digest) ||
        !clear_pending("", 0, hub_now()) || (!replace_length && !hub_random_hex(id, sizeof id))) return -1;
    sqlite3_stmt *statement = prepare(replace_length ?
        "UPDATE agents SET pending=?,expires=? WHERE id=? AND name=? AND verifier IS NOT NULL" :
        "INSERT INTO agents(pending,expires,id,name) SELECT ?,?,?,? WHERE (SELECT count(*) FROM agents)<32 "
        "ON CONFLICT(name) DO NOTHING");
    bool ok = statement && !sqlite3_bind_blob(statement, 1, digest, sizeof digest, SQLITE_STATIC) &&
              !sqlite3_bind_int64(statement, 2, expires) &&
              bind_text(statement, 3, replace_length ? replace : id, replace_length ? replace_length : sizeof id) &&
              bind_text(statement, 4, name, length) && sqlite3_step(statement) == SQLITE_DONE;
    sqlite3_finalize(statement);
    if (!ok) return -1;
    if (!sqlite3_changes(registry)) return 0;
    memcpy(out, replace_length ? replace : id, capacity);
    return 1;
}

static int32_t take_id(sqlite3_stmt *statement, char *out, size_t capacity) {
    int result = sqlite3_step(statement);
    if (result == SQLITE_DONE) return 0;
    if (result != SQLITE_ROW || capacity != TOKEN_LENGTH || sqlite3_column_bytes(statement, 0) != TOKEN_LENGTH) return -1;
    memcpy(out, sqlite3_column_text(statement, 0), TOKEN_LENGTH);
    return sqlite3_step(statement) == SQLITE_DONE ? 1 : -1;
}

int32_t hub_consume_pairing(const char *code, size_t length, const char *token, size_t token_length,
                            char *out, size_t capacity) {
    unsigned char pending[32], verifier[32];
    if (!SHA256((const unsigned char *)code, length, pending) ||
        !SHA256((const unsigned char *)token, token_length, verifier) || !execute("BEGIN IMMEDIATE")) return -1;
    sqlite3_stmt *consume = prepare("UPDATE agents SET verifier=?,pending=NULL,expires=NULL "
                                    "WHERE pending=? AND expires>? RETURNING id");
    bool ready = consume && !sqlite3_bind_blob(consume, 1, verifier, sizeof verifier, SQLITE_STATIC) &&
                 !sqlite3_bind_blob(consume, 2, pending, sizeof pending, SQLITE_STATIC) &&
                 !sqlite3_bind_int64(consume, 3, hub_now());
    int32_t found = ready ? take_id(consume, out, capacity) : -1;
    sqlite3_finalize(consume);
    if (found == 1) {
        sqlite3_stmt *forget = prepare("DELETE FROM live WHERE id=?");
        if (!forget || !bind_text(forget, 1, out, capacity) || sqlite3_step(forget) != SQLITE_DONE) found = -1;
        sqlite3_finalize(forget);
        sqlite3_stmt *reset = prepare("DELETE FROM failures WHERE peer=? AND operation='pair'");
        if (!reset || sqlite3_bind_text(reset, 1, client_address(), -1, SQLITE_STATIC) ||
            sqlite3_step(reset) != SQLITE_DONE) found = -1;
        sqlite3_finalize(reset);
    }
    if (found >= 0 && execute("COMMIT")) return found;
    execute("ROLLBACK");
    return -1;
}

int32_t hub_authenticated_agent(const char *token, size_t length, char *out, size_t capacity) {
    unsigned char verifier[32];
    if (!SHA256((const unsigned char *)token, length, verifier)) return -1;
    sqlite3_stmt *lookup = prepare("SELECT id FROM agents WHERE verifier=?");
    bool ok = lookup && !sqlite3_bind_blob(lookup, 1, verifier, sizeof verifier, SQLITE_STATIC);
    int32_t found = ok ? take_id(lookup, out, capacity) : -1;
    sqlite3_finalize(lookup);
    return found;
}

bool hub_agent_session(const char *id, size_t length, const char *generation, size_t generation_length) {
    sqlite3_stmt *session = prepare(
        "INSERT INTO live(id,generation,sequence,tick) VALUES(?,?,0,-1) "
        "ON CONFLICT(id) DO UPDATE SET generation=excluded.generation,sequence=0,tick=-1");
    bool ok = session && bind_text(session, 1, id, length) &&
              bind_text(session, 2, generation, generation_length) && sqlite3_step(session) == SQLITE_DONE;
    sqlite3_finalize(session);
    return ok;
}

int32_t hub_accept_observation(const char *id, size_t length, const char *generation, size_t generation_length,
                               int64_t sequence, int64_t tick, const char *json, size_t json_length) {
    sqlite3_stmt *update = prepare("UPDATE live SET sequence=?1,tick=?2,latest=?3,latest_slot=NULL "
                                   "WHERE id=?4 AND generation=?5 AND sequence<?1 AND tick<?2");
    bool ok = update && !sqlite3_bind_int64(update, 1, sequence) && !sqlite3_bind_int64(update, 2, tick) &&
              bind_text(update, 3, json, json_length) && bind_text(update, 4, id, length) &&
              bind_text(update, 5, generation, generation_length) && sqlite3_step(update) == SQLITE_DONE;
    sqlite3_finalize(update);
    if (!ok) return -1;
    if (sqlite3_changes(registry)) return 1;
    sqlite3_stmt *current = prepare("SELECT 1 FROM live WHERE id=? AND generation=?");
    int result = current && bind_text(current, 1, id, length) && bind_text(current, 2, generation, generation_length)
        ? sqlite3_step(current) : SQLITE_ERROR;
    sqlite3_finalize(current);
    if (result == SQLITE_DONE) return 0;
    return result == SQLITE_ROW ? 2 : -1;
}

uint64_t hub_agent_list(bool pending, char *out, size_t capacity) {
    sqlite3_stmt *statement = prepare(pending ?
        "SELECT json_group_array(json_object('id',id,'name',name)) FROM agents WHERE expires>?" :
        "SELECT json_object('agents',json_group_array(json_object('id',id,'name',name,'latest',json(latest)))) "
        "FROM agents LEFT JOIN live USING(id) WHERE verifier IS NOT NULL");
    size_t size = 0;
    if (statement && (!pending || !sqlite3_bind_int64(statement, 1, hub_now())) &&
        sqlite3_step(statement) == SQLITE_ROW) {
        size = sqlite3_column_bytes(statement, 0);
        if (size <= capacity && size > 0) memcpy(out, sqlite3_column_text(statement, 0), size);
    }
    sqlite3_finalize(statement);
    return size;
}

void hub_assign_latest_slot(const char *id, size_t length, uint64_t slot) {
    sqlite3_stmt *set = prepare("UPDATE live SET latest_slot=? WHERE id=?");
    if (!set || sqlite3_bind_int64(set, 1, slot) || !bind_text(set, 2, id, length) ||
        sqlite3_step(set) != SQLITE_DONE) abort();
    sqlite3_finalize(set);
}

void hub_expire_latest(uint64_t oldest) {
    static uint64_t prior;
    if (prior == oldest) return;
    sqlite3_stmt *prune = prepare("UPDATE live SET latest=NULL,latest_slot=NULL WHERE latest_slot<?");
    if (!prune || sqlite3_bind_int64(prune, 1, oldest) || sqlite3_step(prune) != SQLITE_DONE) abort();
    sqlite3_finalize(prune);
    prior = oldest;
}
