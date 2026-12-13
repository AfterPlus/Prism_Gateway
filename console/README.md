# Prism Console

React + TypeScript + Vite admin console for the Prism gateway. It shows spend, request logs, cache hit rate and provider health by polling the gateway's `/admin/*` API.

```bash
npm install
npm run dev      # http://localhost:5173, sign in with ADMIN_TOKEN from ../.env
npm run build    # type-checks and writes the static site to dist/
```

The gateway must be running on `http://localhost:8080` (see the main [README](../README.md)).
