import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],

  /*
   * The dashboard is served by Vite on 5173, but peat-room-node's HTTP server is on
   * 8080. A bare fetch('/api/room') from the page therefore asks Vite for a route it
   * does not have. This forwards anything starting with /api to the node instead.
   *
   * Doing it here rather than fetching http://127.0.0.1:8080/api/room directly keeps the
   * request same-origin, so the node needs no CORS header, and the production build works
   * unchanged when one process serves both the assets and the API.
   *
   * 127.0.0.1 rather than localhost: on Windows, localhost can resolve to ::1 first while
   * the node binds IPv4. The node runs inside WSL2, which forwards this port to Windows.
   */
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8080',
    },
  },
})
