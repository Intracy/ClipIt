import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Im Dev-Modus leitet Vite API, Medien und WebSocket an den Director auf dem Mac Mini weiter.
const target = process.env.CLIPIT_URL ?? 'http://127.0.0.1:8080';

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    proxy: {
      '/api': target,
      '/media': target,
      '/ws': { target: target.replace('http', 'ws'), ws: true },
    },
  },
});
