#include "hub.h"
#include <arpa/inet.h>
#include <ctype.h>
#include <fcntl.h>
#include <openssl/err.h>
#include <openssl/pem.h>
#include <openssl/rand.h>
#include <openssl/x509v3.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

HubIdentity identity;

static const char renewal_warning[] = "/data/renewal.failed";
static ino_t active_inode;
static struct timespec active_change;

static bool extension(X509 *cert, X509 *issuer, int nid, const char *value) {
    X509V3_CTX context;
    X509V3_set_ctx(&context, issuer, cert, NULL, NULL, 0);
    X509_EXTENSION *field = X509V3_EXT_conf_nid(NULL, &context, nid, value);
    bool ok = field && X509_add_ext(cert, field, -1) == 1;
    X509_EXTENSION_free(field);
    return ok;
}

static bool ip_address(const char *name) {
    struct in6_addr address;
    return inet_pton(AF_INET, name, &address) == 1 || inet_pton(AF_INET6, name, &address) == 1;
}

static bool configure_extensions(X509 *cert, X509 *issuer) {
    bool root = cert == issuer;
    if (!extension(cert, issuer, NID_basic_constraints, root ? "critical,CA:TRUE,pathlen:0" : "critical,CA:FALSE") ||
        !extension(cert, issuer, NID_key_usage, root ? "critical,keyCertSign,cRLSign" : "critical,digitalSignature") ||
        !extension(cert, issuer, NID_subject_key_identifier, "hash")) return false;
    if (root) return true;
    char san[HOST_LENGTH + 5];
    snprintf(san, sizeof san, "%s:%s", ip_address(identity.name) ? "IP" : "DNS", identity.name);
    return extension(cert, issuer, NID_authority_key_identifier, "keyid:always") &&
           extension(cert, issuer, NID_subject_alt_name, san) &&
           extension(cert, issuer, NID_ext_key_usage, "serverAuth");
}

static X509 *issue(EVP_PKEY *subject, X509 *issuer, EVP_PKEY *signer, int days) {
    X509 *cert = X509_new();
    BIGNUM *serial = BN_new();
    X509_NAME *name = cert ? X509_get_subject_name(cert) : NULL;
    const char *cn = issuer ? "Cendele Hub" : "Cendele Private Issuer";
    time_t now = hub_now();
    if (!issuer) issuer = cert;
    bool ok = subject && signer && serial && name && BN_rand(serial, 128, BN_RAND_TOP_ONE, BN_RAND_BOTTOM_ANY) &&
              BN_to_ASN1_INTEGER(serial, X509_get_serialNumber(cert)) &&
              X509_set_version(cert, 2) && X509_set_pubkey(cert, subject) &&
              ASN1_TIME_adj(X509_getm_notBefore(cert), now, 0, 0) &&
              ASN1_TIME_adj(X509_getm_notAfter(cert), now, days, 0) &&
              X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC, (const unsigned char *)cn, -1, -1, 0) &&
              X509_set_issuer_name(cert, X509_get_subject_name(issuer)) &&
              configure_extensions(cert, issuer) && X509_sign(cert, signer, EVP_sha256()) > 0;
    BN_free(serial);
    if (ok) return cert;
    X509_free(cert);
    return NULL;
}

static bool persist(FILE *file, X509 *cert, EVP_PKEY *key) {
    if (!file) return false;
    bool ok = (!cert || PEM_write_X509(file, cert)) &&
              (!key || PEM_write_PrivateKey(file, key, NULL, NULL, 0, NULL, NULL)) &&
              fflush(file) == 0 && fsync(fileno(file)) == 0;
    return fclose(file) == 0 && ok;
}

static bool fingerprint(X509 *cert, char out[TOKEN_LENGTH + 1]) {
    unsigned char hash[32];
    unsigned int length;
    if (!cert || !X509_digest(cert, EVP_sha256(), hash, &length) || length != sizeof hash) return false;
    hex_encode(hash, out);
    return true;
}

bool create_issuer(void) {
    EVP_PKEY *key = EVP_PKEY_Q_keygen(NULL, NULL, "EC", "prime256v1");
    X509 *cert = issue(key, NULL, key, 3650);
    bool ok = fingerprint(cert, identity.fingerprint) &&
              persist(fopen(ISSUER_KEY, "wx"), NULL, key) &&
              persist(fopen(ISSUER_CERT, "wx"), cert, NULL);
    X509_free(cert);
    EVP_PKEY_free(key);
    return ok;
}

static bool end_of_pem(FILE *file) {
    int byte;
    while ((byte = fgetc(file)) != EOF) {
        if (!isspace(byte)) return false;
    }
    return !ferror(file);
}

static X509 *read_issuer(EVP_PKEY **signer) {
    if (!secure_file(ISSUER_CERT) || !secure_file(ISSUER_KEY)) return NULL;
    FILE *file = fopen(ISSUER_CERT, "r");
    X509 *cert = file ? PEM_read_X509(file, NULL, NULL, NULL) : NULL;
    bool single_certificate = cert && end_of_pem(file);
    if (file) fclose(file);
    char digest[TOKEN_LENGTH + 1];
    time_t now = hub_now();
    if (!single_certificate || !fingerprint(cert, digest) || strcmp(identity.fingerprint, digest) ||
        X509_cmp_time(X509_get0_notBefore(cert), &now) != -1 ||
        X509_cmp_time(X509_get0_notAfter(cert), &now) != 1) {
        X509_free(cert);
        return NULL;
    }
    file = fopen(ISSUER_KEY, "r");
    EVP_PKEY *key = file ? PEM_read_PrivateKey(file, NULL, NULL, "") : NULL;
    bool single_key = key && end_of_pem(file);
    if (file) fclose(file);
    if (!single_key || !X509_check_private_key(cert, key) || X509_verify(cert, key) != 1) {
        EVP_PKEY_free(key);
        X509_free(cert);
        return NULL;
    }
    *signer = key;
    return cert;
}

static bool verify_leaf(X509 *cert, X509 *issuer, bool staged, int64_t *expiry) {
    struct tm end;
    time_t now = hub_now();
    if (!cert || !ASN1_TIME_to_tm(X509_get0_notAfter(cert), &end) ||
        X509_cmp_time(X509_get0_notBefore(cert), &now) != -1) return false;
    *expiry = timegm(&end);
    if (*expiry <= now) {
        if (staged) return false;
        now = *expiry - 1;
    }
    int matches = ip_address(identity.name) ? X509_check_ip_asc(cert, identity.name, 0) :
        X509_check_host(cert, identity.name, 0, X509_CHECK_FLAG_NEVER_CHECK_SUBJECT | X509_CHECK_FLAG_NO_WILDCARDS, NULL);
    X509_STORE *store = X509_STORE_new();
    X509_STORE_CTX *chain = X509_STORE_CTX_new();
    bool valid = matches == 1 && store && chain && X509_STORE_add_cert(store, issuer) &&
                 X509_STORE_CTX_init(chain, store, cert, NULL) &&
                 X509_STORE_CTX_set_purpose(chain, X509_PURPOSE_SSL_SERVER);
    if (valid) {
        X509_STORE_CTX_set_time(chain, 0, now);
        valid = X509_verify_cert(chain) == 1;
    }
    X509_STORE_CTX_free(chain);
    X509_STORE_free(store);
    return valid;
}

static bool activate(const char *path, X509 *issuer, bool staged) {
    struct stat status;
    if (!secure_file(path)) return false;
    FILE *file = fopen(path, "r");
    if (!file) return false;
    X509 *leaf = PEM_read_X509(file, NULL, NULL, NULL);
    EVP_PKEY *key = leaf ? PEM_read_PrivateKey(file, NULL, NULL, "") : NULL;
    SSL_CTX *candidate = SSL_CTX_new(TLS_server_method());
    int64_t expiry;
    bool valid = key && end_of_pem(file) && fstat(fileno(file), &status) == 0 &&
                 candidate && SSL_CTX_set_min_proto_version(candidate, TLS1_2_VERSION) &&
                 SSL_CTX_use_certificate(candidate, leaf) && SSL_CTX_use_PrivateKey(candidate, key) &&
                 SSL_CTX_check_private_key(candidate) && SSL_CTX_add1_chain_cert(candidate, issuer) &&
                 verify_leaf(leaf, issuer, staged, &expiry);
    fclose(file);
    EVP_PKEY_free(key);
    X509_free(leaf);
    if (!valid || (staged && rename(path, ACTIVE_CERT) != 0)) {
        SSL_CTX_free(candidate);
        return false;
    }
    SSL_CTX_free(identity.context);
    identity.context = candidate;
    identity.expires = expiry;
    active_inode = status.st_ino;
    active_change = status.st_ctim;
    return true;
}

bool load_trust(void) {
    EVP_PKEY *key = NULL;
    X509 *issuer = read_issuer(&key);
    bool ok = issuer && activate(ACTIVE_CERT, issuer, false);
    EVP_PKEY_free(key);
    X509_free(issuer);
    return ok;
}

bool hub_reload(void) {
    struct stat status;
    if (stat(ACTIVE_CERT, &status) != 0) return false;
    if (status.st_ino == active_inode && status.st_ctim.tv_sec == active_change.tv_sec &&
        status.st_ctim.tv_nsec == active_change.tv_nsec) return true;
    return load_trust();
}

int64_t hub_expires(void) {
    return identity.expires;
}

static bool publish_certificate(void) {
#ifdef CENDELE_TESTING
    if (getenv("CENDELE_TEST_FAIL_RENEW") || access("/tmp/cendele-fail-renew", F_OK) == 0) return false;
#endif
    int lock = open("/data", O_DIRECTORY | O_RDONLY);
    if (lock < 0) return false;
    EVP_PKEY *signer = NULL;
    X509 *issuer = flock(lock, LOCK_EX) == 0 ? read_issuer(&signer) : NULL;
    EVP_PKEY *key = issuer ? EVP_PKEY_Q_keygen(NULL, NULL, "EC", "prime256v1") : NULL;
    X509 *cert = key ? issue(key, issuer, signer, 90) : NULL;
    char stage[] = "/data/.certificate-XXXXXX";
    int fd = cert ? mkstemp(stage) : -1;
    FILE *output = fd >= 0 ? fdopen(fd, "w") : NULL;
    if (fd >= 0 && !output) close(fd);
    bool ok = persist(output, cert, key) && activate(stage, issuer, true);
    if (!ok && fd >= 0) unlink(stage);
    if (ok) fsync(lock);
    close(lock);
    X509_free(cert);
    X509_free(issuer);
    EVP_PKEY_free(signer);
    EVP_PKEY_free(key);
    ERR_clear_error();
    return ok;
}

bool hub_renewal_failed(void) {
    return access(renewal_warning, F_OK) == 0;
}

bool hub_renew(void) {
    bool ok = publish_certificate();
    if (ok) {
        unlink(renewal_warning);
    } else {
        int notice = open(renewal_warning, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
        if (notice >= 0) close(notice);
    }
    return ok;
}
