# web

The chat of stage 4: Next.js, the AI SDK (`useChat`), Tailwind and shadcn/ui. It sends
the questions to the API of `startup_interviews_rag/interfaces/api/` and shows the
answer, the sources and the YouTube player. `docs/answering.md` describes the API.

The UI text is Spanish and is in `lib/strings.ts`.

```bash
npm install
npm run dev      # http://localhost:3000; /api/* goes to API_URL (default http://localhost:8000)
npm test
npm run lint
npm run build
```

With Docker, `deploy/compose.yaml` builds this app from `Dockerfile` (`docs/deployment.md`).
