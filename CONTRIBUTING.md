# Contributing

Issues and pull requests are welcome. By contributing you agree that your work is released under the [MIT license](LICENSE).

- Keep changes small and focused, with a test for behaviour you change (`python -B test_accounts.py`).
- Never commit secrets: no `.env`, RPC URLs with keys, API keys, keypairs or seed phrases. Use the templates in `.env.example` and `.env.mainnet.example`.
- Anything that touches money (escrow program, payment verification, network gates) needs a note on what was tested and how.
- Security issues: do not open a public issue; follow [SECURITY.md](SECURITY.md).
