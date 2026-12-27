# Link the agent with an HTTP-only libcurl build

Both Hub uploads and local metrics use libcurl. The general system library loads protocol implementations that these requests never need. Build an HTTP-only archive from Ubuntu’s patched source package for the native agent and keep OpenSSL dynamically linked. This trades a larger executable and longer build for fewer resident libraries. It preserves libcurl’s supported HTTP client and the agent’s certificate checks. Retain the package revision and copyright notice beside the exported binary. Rebuild and redeploy agents for libcurl security updates. Updating the host’s shared libcurl alone cannot update this copy.

Governs [Discovery](../specification/discovery/README.md), [local requests](../specification/discovery/models.md), [the compiler stages](../../deploy/hub/Dockerfile) and [role assembly](../../scripts/build.py).
