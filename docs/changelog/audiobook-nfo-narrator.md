### Added

- For unclear usenet audiobook releases, Solarr reads the release's NFO (`t=getnfo`, falling back to `t=info`) to check explicitly labeled narrator, running time, abridgement, and ASIN metadata before grabbing. Requests are cached, rate-limited, skipped for indexers that do not support them, and never block searches when a lookup fails.
