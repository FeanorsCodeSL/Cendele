#include <curl/curl.h>
#include <openssl/ssl.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <time.h>

static CURL *connection;
static struct curl_slist *headers;
static unsigned char pin[32];
static time_t expires;
static unsigned char response[4096];
static size_t received;

static int verify_issuer(X509_STORE_CTX *chain, void *unused) {
    (void)unused;
    STACK_OF(X509) *offered = X509_STORE_CTX_get0_untrusted(chain);
    X509 *issuer = sk_X509_value(offered, sk_X509_num(offered) - 1);
    X509 *leaf = X509_STORE_CTX_get0_cert(chain);
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int length;
    struct tm end;
    if (!issuer || !leaf || !X509_digest(issuer, EVP_sha256(), digest, &length) ||
        length != sizeof pin || CRYPTO_memcmp(pin, digest, length) != 0 ||
        !X509_STORE_add_cert(X509_STORE_CTX_get0_store(chain), issuer) ||
        X509_verify_cert(chain) != 1 || sk_X509_num(X509_STORE_CTX_get0_chain(chain)) != 2 ||
        !ASN1_TIME_to_tm(X509_get0_notAfter(leaf), &end)) return 0;
    expires = timegm(&end);
    if (!ASN1_TIME_to_tm(X509_get0_notAfter(issuer), &end)) return 0;
    time_t issuer_expires = timegm(&end);
    if (issuer_expires < expires) expires = issuer_expires;
    return 1;
}

static CURLcode configure_tls(CURL *handle, void *context, void *unused) {
    (void)handle;
    (void)unused;
    X509_STORE *private_store = X509_STORE_new();
    if (!private_store) return CURLE_OUT_OF_MEMORY;
    SSL_CTX_set_cert_store(context, private_store);
    SSL_CTX_set_cert_verify_callback(context, verify_issuer, NULL);
    return CURLE_OK;
}

static size_t accept_response(char *bytes, size_t size, size_t count, void *unused) {
    (void)unused;
    size_t length = size * count;
    if (length > sizeof response - received) return 0;
    memcpy(response + received, bytes, length);
    received += length;
    return length;
}

static bool append_header(const char *header) {
    struct curl_slist *next = curl_slist_append(headers, header);
    if (!next) return false;
    headers = next;
    return true;
}

bool agent_connect(const char *fingerprint, size_t length, const char *token, size_t token_length) {
    char hex[65] = {0};
    size_t decoded;
    if (length != 64 || (token_length && token_length != 64)) return false;
    memcpy(hex, fingerprint, length);
    if (!OPENSSL_hexstr2buf_ex(pin, sizeof pin, &decoded, hex, 0) || decoded != sizeof pin ||
        curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) return false;
    const char *backend = curl_version_info(CURLVERSION_NOW)->ssl_version;
    if (!backend || strncmp(backend, "OpenSSL/", 8) != 0) return false;
    connection = curl_easy_init();
    if (!connection || !append_header("Content-Type: application/json") || !append_header("Expect:")) return false;
    if (token_length) {
        char auth[96];
        snprintf(auth, sizeof auth, "Authorization: Bearer %.*s", (int)token_length, token);
        if (!append_header(auth)) return false;
    }
    return curl_easy_setopt(connection, CURLOPT_PROTOCOLS_STR, "https") == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_PROXY, "") == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_FOLLOWLOCATION, 0L) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_DISALLOW_USERNAME_IN_URL, 1L) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_NOSIGNAL, 1L) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_SSL_VERIFYPEER, 1L) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_SSL_VERIFYHOST, 2L) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_SSL_SESSIONID_CACHE, 0L) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_CAINFO, NULL) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_CAPATH, NULL) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_SSL_CTX_FUNCTION, configure_tls) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_HTTPHEADER, headers) == CURLE_OK &&
           curl_easy_setopt(connection, CURLOPT_WRITEFUNCTION, accept_response) == CURLE_OK;
}

int32_t agent_post(const char *address, size_t length, const char *body, size_t size, uint64_t timeout_ms) {
    char url[384] = {0};
    received = 0;
    if (length >= sizeof url || size > 65536 || !timeout_ms || timeout_ms > 4000) return 0;
    memcpy(url, address, length);
    if (curl_easy_setopt(connection, CURLOPT_URL, url) != CURLE_OK ||
        curl_easy_setopt(connection, CURLOPT_FRESH_CONNECT, (long)(time(NULL) >= expires)) != CURLE_OK ||
        curl_easy_setopt(connection, CURLOPT_TIMEOUT_MS, (long)timeout_ms) != CURLE_OK ||
        curl_easy_setopt(connection, CURLOPT_POSTFIELDSIZE, (long)size) != CURLE_OK ||
        curl_easy_setopt(connection, CURLOPT_POSTFIELDS, body) != CURLE_OK) return 0;
    CURLcode outcome = curl_easy_perform(connection);
    if (outcome == CURLE_PEER_FAILED_VERIFICATION || outcome == CURLE_SSL_CONNECT_ERROR) return -1;
    long status;
    if (outcome != CURLE_OK || curl_easy_getinfo(connection, CURLINFO_RESPONSE_CODE, &status) != CURLE_OK) return 0;
    return (int32_t)status;
}

uint64_t agent_response(unsigned char *out, size_t capacity) {
    if (received > capacity) return 0;
    memcpy(out, response, received);
    return received;
}
