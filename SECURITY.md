# Security

## Reporting a vulnerability

Please report security problems privately, using **Security → Report a vulnerability** on this repository's GitHub page. Do not open a public issue for something that could harm users.

Include what you did, what happened, the version, and, if a file is involved, a small made-up file that shows it. Never send real data.

I will acknowledge a report as soon as I can and tell you what I plan to do. This is a small project run by one person, so please be patient.

## What matters here

Metricroot opens files you give it, so the likeliest problems are in reading them:

- a crafted CSV, Parquet or `.xlsx` file that crashes the app, hangs it, uses unbounded memory or disk, or reads or writes files it should not
- a report or export that runs code or loads something from the network when opened (reports are a single HTML file with no scripts and no external requests)
- anything that makes the app send data off the computer. It is not meant to make any network requests

## Supported versions

Only the latest release is supported. Metricroot 0.1.0 (Alpha 1) is the first.

## Known limits

- The Mac app is signed ad hoc, not with a Developer ID, and is not notarised. Check a download against `SHA256SUMS`.
- Files are copied, unencrypted, into the app's data folder (`~/Library/Application Support/Metricroot`, or the folder in `METRICROOT_HOME`) so results can be reproduced. Delete a comparison in the app to remove its copies.
- The Windows build has never been run, so nothing is claimed about it.
