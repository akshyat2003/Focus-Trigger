#pragma once

/**
 * Copy this file to `include/secrets.h` (which is git-ignored) and fill in
 * your site-specific values before flashing the ESP32.
 * NEVER commit `include/secrets.h` or real credentials to Git.
 */

#define WIFI_SSID "FocusTag-LAN"
#define WIFI_PASSWORD "CHANGE_ME_WIFI_PASSWORD"

// Unique reader ID and secret generated in the FocusTag Admin Dashboard / CLI
#ifdef TARGET_LIBRARY
#define READER_ID "reader-library-01"
#define READER_TOKEN "CHANGE_ME_LIBRARY_READER_SECRET"
#else
#define READER_ID "reader-classroom-01"
#define READER_TOKEN "CHANGE_ME_CLASSROOM_READER_SECRET"
#endif

// Raspberry Pi local HTTPS endpoint (must match the SAN in your site CA cert)
#define PI_BASE_URL "https://10.42.0.10:8443"

// Paste the contents of backend/data/tls/ca.pem here
static const char LOCAL_CA_CERT_PEM[] = R"EOF(
-----BEGIN CERTIFICATE-----
REPLACE_WITH_YOUR_LOCAL_SITE_CA_CERT
-----END CERTIFICATE-----
)EOF";
