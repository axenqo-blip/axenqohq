# Security policy

## Reporting a vulnerability

Please report security issues **privately**. Use GitHub's private vulnerability reporting: open the **Security** tab of this repository and choose **Report a vulnerability**. Do not open a public issue for a vulnerability, and do not test against other people's funds or data.

Include what you found, how to reproduce it, and the impact you expect. We will acknowledge the report, work on a fix, and credit you if you wish once it is resolved.

## Scope

- The escrow program (`devnet/assemble.py`, `devnet/axenqo.so`) and its deployed copies.
- The server (`server.py`, `axenqo/`, `accounts.py`) and the web client (`web/`).
- The deploy and verification tools in `devnet/`.

## Known status

- Security-first development: the escrow implementation has undergone automated testing, adversarial testing, and real-funds mainnet validation. Independent security review remains a priority before broader scaling. No independent audit has been completed to date. The program is hand-assembled. Findings from our own adversarial suite and the fixes are recorded in [docs/MAINNET-READINESS.md](docs/MAINNET-READINESS.md).
- Mainnet exposure is capped by configuration and new funding can be paused without a restart.
- Secrets (RPC keys, AI keys) live only in the server environment. If you find one in this repository, report it privately right away.

## Out of scope

Social engineering, denial of service through volume, and issues that need a compromised wallet or device.
