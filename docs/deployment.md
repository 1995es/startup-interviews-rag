# Deployment

How to run the API, the web app and the index on one machine with Docker.

## What runs

`deploy/compose.yaml` starts four services in one private network:

| Service | What it does |
|---|---|
| `caddy` | Takes ports 80 and 443. Gets the HTTPS certificate for `SITE_DOMAIN`. Sends `/api/*` to the API and all other paths to the web app. |
| `api` | The FastAPI app of stage 4 ([`answering.md`](answering.md)), with BGE-M3. Image: `Dockerfile`. |
| `web` | The Next.js app in `web/`. Image: `web/Dockerfile`. |
| `qdrant` | The index. It publishes no port. |

The browser sees one origin, so the API needs no CORS. The API reads the client
address from `X-Forwarded-For` only when the request comes from the private network
(`TRUSTED_PROXIES`).

The volumes keep the data between restarts: `qdrant_data` (the index), `hf_cache`
(the BGE-M3 weights) and `caddy_data` (the certificates).

## Machine

- 4 GB of RAM at minimum, 8 GB recommended. The API holds BGE-M3 (about 2.2 GB)
  and torch. Measured with one episode on arm64: about 1.3 GB for the four services
  after the start, and a peak of about 3.3 GB while the API loads the model. The load
  reads `pytorch_model.bin` into memory before it builds the model, so the weights are
  in memory two times for some seconds. Use 8 GB for more API workers or many more
  episodes.
- 20 GB of disk, for the OS, the images and the build cache. The API image is about
  1.6 GB, and the BGE-M3 weights in the `hf_cache` volume are about 2.2 GB.
- Docker with the Compose plugin.
- For HTTPS: a domain name whose DNS record points to the machine, and ports 80
  and 443 open.

Compose builds the two images on the machine that runs them. An image built on an
Apple silicon Mac is arm64 and does not run on an x86-64 VPS.

The API image installs only the `main` and `api` groups of `poetry.lock`, with the CPU
wheels of torch, so it builds on x86-64 and on arm64. A VPS of either architecture
works.

## First start

```bash
git clone https://github.com/1995es/startup-interviews-rag.git
cd startup-interviews-rag
cp deploy/.env.example deploy/.env    # set SITE_DOMAIN and the LLM key
docker compose -f deploy/compose.yaml up -d --build
```

The first start downloads BGE-M3 to the `hf_cache` volume. Until the load ends,
`/api/health` returns 503 and a question gets a Spanish message that asks the user to
wait. A later start reads the volume and is ready in about 10 s.

If the load fails, the API tries again with a longer delay each time (5 s to 5 min).
`/api/health` returns 503 `{"status": "unavailable"}`, and each failure writes an
`ERROR` log line that starts with `the warm-up failed`. Look at the cause with
`docker compose -f deploy/compose.yaml logs api`.

The new Qdrant has no collection. Restore the index (next section) before the first
question.

## Move the index

The machine computes no embeddings for the chunks. The index moves as a Qdrant
snapshot. On the computer that ran stage 3:

```bash
deploy/make-snapshot.sh                       # -> deploy/itnig_chunks.snapshot
scp deploy/itnig_chunks.snapshot server:startup-interviews-rag/deploy/
```

On the machine:

```bash
deploy/restore-snapshot.sh
```

The script copies the file into the Qdrant container and recovers the collection from
it. The old points of the collection are removed. It prints the number of points.

After a new episode: run stages 1 to 3 on the local computer, then make and restore a
new snapshot.

## Check it

```bash
docker compose -f deploy/compose.yaml ps
curl https://<SITE_DOMAIN>/api/health          # {"status":"ok"}
docker compose -f deploy/compose.yaml logs -f api
```

The API writes one line for each question, with no IP address.

For a check on the local computer, set `SITE_DOMAIN=http://localhost` in
`deploy/.env`. Caddy then serves plain HTTP on port 80 (`HTTP_PORT` changes the
port). Stop the root `docker-compose.yml` first only when a port collides: the two
Qdrants have separate volumes.

## Update

```bash
git pull
docker compose -f deploy/compose.yaml up -d --build
```

The volumes stay, so the index and the model weights stay.
