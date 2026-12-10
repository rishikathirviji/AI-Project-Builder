import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const localEnv = loadEnv(mode, '.', '');
  const envDir = Object.keys(localEnv).some((k) => k.startsWith('VITE_'))
    ? '.'
    : '..';
  const env = envDir === '.' ? localEnv : loadEnv(mode, envDir, '');
  const apiTarget = env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8012';

  return {
    envDir,
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        },
      },
    },
  };
});
