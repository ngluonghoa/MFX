# P296 — HOT first-seen causal bounds

Each first_seen_utc must lie within the overlay creation/update interval and cannot decrease across the chronologically ordered M5 bars. The existing bar-close grace remains required; equal observation times within a poll are valid. Synthetic tests cover a re-sealed pre-creation timestamp, decreasing observation clocks and valid append. This checks internal causal consistency, not vendor-signed historical availability. No provider, archive, schedule, numeric signal or order change.
