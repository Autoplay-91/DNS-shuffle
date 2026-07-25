DNS_SERVERS = {
    "Cloudflare": {
        "primary": "1.1.1.1",
        "secondary": "1.0.0.1",
        "region": "Global (Singapore PoP)",
        "priority": 1,
    },
    "Google DNS": {
        "primary": "8.8.8.8",
        "secondary": "8.8.4.4",
        "region": "Global (Singapore PoP)",
        "priority": 2,
    },
    "Quad9": {
        "primary": "9.9.9.9",
        "secondary": "149.112.112.112",
        "region": "Global (Singapore node)",
        "priority": 3,
    },
    "OpenDNS": {
        "primary": "208.67.222.222",
        "secondary": "208.67.220.220",
        "region": "Global (Singapore presence)",
        "priority": 4,
    },
    "AdGuard DNS": {
        "primary": "94.140.14.14",
        "secondary": "94.140.15.15",
        "region": "Global (Singapore)",
        "priority": 5,
    },
    "NextDNS": {
        "primary": "45.90.28.0",
        "secondary": "45.90.30.0",
        "region": "Global (Anycast)",
        "priority": 6,
    },
    "Comodo DNS": {
        "primary": "8.26.56.26",
        "secondary": "8.20.247.20",
        "region": "Global",
        "priority": 7,
    },
    "Level3": {
        "primary": "4.2.2.1",
        "secondary": "4.2.2.2",
        "region": "Global",
        "priority": 8,
    },
}

CHECK_INTERVAL = 30
AUTO_SWITCH = False
THRESHOLD_MS = 200
DNS_TEST_DOMAIN = "example.com"
DNS_TEST_TIMEOUT = 3
WEB_PORT = 3300
