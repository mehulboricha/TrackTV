# Security Policy

## Reporting a Vulnerability
If you discover a security vulnerability in TrackTV, please **do not** open a public issue. Instead, report it privately via GitHub Security Advisories on `https://github.com/mehulboricha/TrackTV/security/advisories/new`.

## Local HTTPS & Private Key Hygiene
- TrackTV generates an ECDSA P-256 **Local Root CA** (`ca.key` / `ca.crt`) and 395-day leaf server certificate (`server.key` / `server.crt`) inside `/data/config/certs/` with `0600` permissions on private keys.
- Private keys are **never** exposed over HTTP/HTTPS APIs or logged.
- Only `ca.crt` (and the Apple `.mobileconfig` containing the public CA certificate) are downloadable so household devices can trust your LAN HTTPS endpoint on port `4568`.
- When exposing TrackTV beyond your LAN, place it behind a hardened reverse proxy or Tailscale/WireGuard tunnel and keep `ADMIN_INITIAL_PASSWORD` / strong passwords enabled.
