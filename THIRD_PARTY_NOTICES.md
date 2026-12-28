# Third-Party Notices

This project's own code is MIT-licensed (see [LICENSE](LICENSE)); its task
text, documentation and synthetic data are CC BY 4.0 (see
[LICENSE-DOCS](LICENSE-DOCS) and [PROVENANCE.md](PROVENANCE.md)). The components
below keep their own licenses. Full license texts copied from the installed
packages live under `docs/licenses/python/` and `docs/licenses/node/`; the
CC BY 4.0 legal code is `docs/licenses/CC-BY-4.0.txt`.

## Python runtime and test stack (pinned in starter/backend/requirements*.txt and verifier/requirements.txt)

| Component | Version | SPDX / license | License text in repo | Project |
| --- | --- | --- | --- | --- |
| FastAPI | 0.115.6 | MIT | docs/licenses/python/fastapi-0.115.6.dist-info | https://github.com/fastapi/fastapi |
| Starlette | 0.41.3 | BSD-3-Clause | docs/licenses/python/starlette-0.41.3.dist-info | https://github.com/encode/starlette |
| Uvicorn | 0.34.0 | BSD-3-Clause | docs/licenses/python/uvicorn-0.34.0.dist-info | https://github.com/encode/uvicorn |
| Pydantic | 2.10.4 | MIT | docs/licenses/python/pydantic-2.10.4.dist-info | https://github.com/pydantic/pydantic |
| pydantic-core | 2.27.2 | MIT | docs/licenses/python/pydantic_core-2.27.2.dist-info | https://github.com/pydantic/pydantic-core |
| psycopg (binary) | 3.2.3 | LGPL-3.0-only | docs/licenses/python/psycopg-3.2.3.dist-info | https://github.com/psycopg/psycopg |
| psycopg-pool | 3.2.3 | LGPL-3.0-only | docs/licenses/python/psycopg_pool-3.2.3.dist-info | https://github.com/psycopg/psycopg-pool |
| pytest | 8.3.4 | MIT | docs/licenses/python/pytest-8.3.4.dist-info | https://github.com/pytest-dev/pytest |
| httpx | 0.28.1 | BSD-3-Clause | docs/licenses/python/httpx-0.28.1.dist-info | https://github.com/encode/httpx |
| Playwright for Python | 1.49.1 | Apache-2.0 | docs/licenses/python/playwright-1.49.1.dist-info | https://github.com/microsoft/playwright-python |
| anyio, h11, httpcore, idna, certifi, click, colorama, packaging, pluggy, iniconfig, greenlet, pyee, annotated-types, typing-extensions, tzdata | transitive | MIT / BSD-3-Clause / MPL-2.0 / Apache-2.0 / PSF-2.0 | docs/licenses/python/<dist-info> | respective projects |

psycopg and its pool/binary packages are distributed under the GNU Lesser
General Public License v3; their license texts are included unmodified in
`docs/licenses/python/`.

## Node.js frontend and build stack (pinned in starter/frontend/package-lock.json)

| Component | Version | SPDX / license | License text in repo | Project |
| --- | --- | --- | --- | --- |
| react | 18.3.1 | MIT | docs/licenses/node/react | https://github.com/facebook/react |
| react-dom | 18.3.1 | MIT | docs/licenses/node/react-dom | https://github.com/facebook/react |
| react-router-dom / react-router | 6.30.6 | MIT | docs/licenses/node/react-router-dom, docs/licenses/node/react-router | https://github.com/remix-run/react-router |
| vite | 5.4.21 | MIT | docs/licenses/node/vite | https://github.com/vitejs/vite |
| @vitejs/plugin-react | 4.7.0 | MIT | docs/licenses/node/@vitejs__plugin-react | https://github.com/vitejs/vite-plugin-react |
| typescript | 5.9.3 | Apache-2.0 | docs/licenses/node/typescript | https://github.com/microsoft/TypeScript |
| @types/react / @types/react-dom | 18.3.x | MIT | package metadata; see docs/licenses/node | https://github.com/DefinitelyTyped/DefinitelyTyped |
| esbuild, rollup, postcss, scheduler, react-refresh, @remix-run/router and other transitive packages | lockfile-pinned | MIT / Apache-2.0 / ISC / CC-BY-4.0 | docs/licenses/node/<sanitized-package-name> | respective projects |

The npm lockfile pins every transitive package; `docs/licenses/node/` contains
the LICENSE files found in the installed dependency trees. Platform-specific
optional packages (for example rollup and esbuild binaries) carry the same
licenses as their parent packages.

## Platform services

| Component | Version used for evidence | License | Notes |
| --- | --- | --- | --- |
| PostgreSQL | 16.16 | PostgreSQL License | official postgres:16 container image; not bundled in this repository |
| Python | 3.12.14 | PSF-2.0 | runtime used for evidence |
| Node.js | 22.22.2 | MIT | build-time runtime |
| Chromium (Playwright build) | matched to playwright 1.49.1 | Apache-2.0 and BSD-style | headless browser used by UI checks |
| Docker / Compose | Docker 29.10.1 / Compose v5.8.1 | Apache-2.0 | environment tooling, not redistributed |

## Source-code attribution

All application code, the reference patch, the alternate patch, the six
mutants, the verifier and the scripts are original works created for this
engagement. No third-party source files were copied into the application
source beyond normal dependency usage declared above.
