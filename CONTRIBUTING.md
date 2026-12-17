# Contributing

Please open an issue or a pull request with a small example of the behavior you want to change. Use synthetic tasks and a fresh temporary workspace. Omit personal identifiers, production addresses, tokens, database files and real screenshots.

Run `python -m unittest discover -v` from the checkout. For board changes, also run `node --check acp_core/static/app.js` and try the demo on both narrow and wide screens. Include a regression test when changing permissions, retries or transitions. Keep the standalone runtime free of external dependencies.

Report sensitive problems according to [SECURITY.md](SECURITY.md). Contributions are made under the [Apache License, Version 2.0](LICENSE).
