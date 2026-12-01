import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: Number(process.env.PORT || 5173),
    strictPort: true,
    allowedHosts: ['terminal.local'],
    proxy: {
      '/api': { target: process.env.CONTROL_PLANE_URL || 'http://127.0.0.1:8080', changeOrigin: true },
    },
  },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true, allowedHosts: ['terminal.local'] },
});
