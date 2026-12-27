# Free-tier deployment notes

This configuration is for hosting services that support Docker builds.

Run these commands from the repository root to start the app locally.

```sh
docker build -f deploy/Dockerfile -t verified-treasury-tables .
docker run --rm -p 8000:8000 verified-treasury-tables
```

- If the host provides `PORT`, the app listens on that port. Use `GET /docs` to check that the app is running.
- The HTTP server runs with a single worker. The `POST /tables` response includes HTML and a processing log. Restarting the app or switching instances clears the in-memory cache used by subsequent GET requests.
- The size limit applies to the PDF file itself. Check the hosting provider's settings for the limit on the entire form.
- The bundled PDFs and API snapshots are for evaluation. The runtime image excludes them. For the demo, upload a local PDF.
- The image was built and started with Docker on an Apple silicon Mac on 26 December 2026. The web pages, the altered-copy demo and one PDF upload responded as expected. Other hosts have not been tested.
