import { defineConfig } from 'vite';

export default defineConfig({
  root: 'frontend',
  server: {
    port: 3000,
    proxy: {
      '/api': 'http://localhost:8000',
      '/sample_scenes': 'http://localhost:8000',
    },
  },
  build: {
    outDir: '../dist',
    emptyOutDir: true,
  },
});
