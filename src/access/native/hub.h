#ifndef CENDELE_HUB_H
#define CENDELE_HUB_H

#include <openssl/ssl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#define ISSUER_CERT "/data/issuer.crt"
#define ISSUER_KEY "/data/issuer.key"
#define ACTIVE_CERT "/data/active.pem"
#define HUB_DB "/data/hub.db"
#define HUB_DB_BUSY_TIMEOUT_MS 1500
#define HUB_DB_BUSY_IDLE_MS 100
#define TOKEN_LENGTH 64
#define HOST_LENGTH 253
#define PASSWORD_LIMIT 256

typedef struct {
    char name[HOST_LENGTH + 1];
    char authority[HOST_LENGTH + 3];
    char fingerprint[TOKEN_LENGTH + 1];
    SSL_CTX *context;
    int64_t expires;
} HubIdentity;

struct sqlite3;

extern HubIdentity identity;
int64_t hub_now(void);
bool secure_file(const char *path);
bool hub_open_database(struct sqlite3 **out, int flags);
void hub_database_idle(uint64_t idle_ms);
bool create_issuer(void);
bool load_trust(void);
bool hub_renew(void);
void hex_encode(const unsigned char bytes[32], char hex[TOKEN_LENGTH + 1]);

const char *client_address(void);
const char *form_value(const char *name);
const char *cookie_value(bool login);
void set_cookie(bool login, const char *token, int64_t lifetime);
const char *csrf_token(void);
#endif
