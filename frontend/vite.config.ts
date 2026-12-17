import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    // Docker Desktop's Windows FUSE bind mounts deliver no inotify events, so
    // the dev container enables Chokidar polling via CHOKIDAR_USEPOLLING. The
    // 100 ms default poll over the watched tree idles the container at
    // 60-70 % CPU; both timers are explicit because Chokidar's binaryInterval
    // defaults to 300 ms independently of interval.
    watch: {
      interval: 1000,
      binaryInterval: 1000,
      // Test and build artifacts never require a dev-server reaction.
      // Configuration files and resources Vite serves stay watched.
      ignored: ['**/coverage/**', '**/dist/**', '**/.ai/**'],
    },
    proxy: {
      '/api': {
        target: 'http://app:8000',
        changeOrigin: true,
      },
    },
  },
  optimizeDeps: {
    include: ['plotly.js-dist-min'],
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id: string): string | undefined {
          // React core
          if (id.includes('node_modules/react') && !id.includes('react-router-dom')) {
            return 'react'
          }
          if (id.includes('node_modules/react-router-dom')) {
            return 'react'
          }
          // MUI UI library
          if (id.includes('node_modules/@mui') || id.includes('node_modules/@emotion')) {
            return 'mui'
          }
          // Data fetching and forms
          if (
            id.includes('node_modules/@tanstack') ||
            id.includes('node_modules/react-hook-form') ||
            id.includes('node_modules/axios') ||
            id.includes('node_modules/zod')
          ) {
            return 'vendor'
          }
          // Plotly for charts
          if (id.includes('node_modules/plotly.js') || id.includes('node_modules/react-plotly.js')) {
            return 'plotly'
          }
          return undefined
        },
      },
    },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    // Bound the fork worker pool. Vitest 4 defaults to `pool: 'forks'` with
    // `maxWorkers = availableParallelism - 1`; on a 16-CPU host that is 15
    // concurrent Node processes (each with its own jsdom + module graph, ~250 MB
    // at four workers), which exceeds the free RAM of memory-constrained hosts
    // and of hosts whose Docker VM is capped near 4 GB. Four keeps the full gate
    // well inside ~1-2 GB while the per-case timeouts (measured under parallel
    // contention, see below) stay safe. Override with VITEST_MAX_WORKERS when the
    // host has headroom. This bounds concurrency only: it changes no assertion,
    // no coverage threshold and no per-case timeout.
    maxWorkers: Number(process.env.VITEST_MAX_WORKERS) || 4,
    // No global testTimeout on purpose. The handful of cases that are slow do so
    // through CPU contention unique to the 73-file parallel gate, and each one
    // carries its own measured budget at the case site (see the *_TIMEOUT_MS
    // constants in the dashboards tests). A global default here would shadow
    // those per-case values and make the effective budget unreadable.
    coverage: {
      provider: 'v8',
      // Vitest 4.1.7 has no `coverage.all` (removed after v2); `include` is the
      // supported mechanism and makes unimported files part of the measure.
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/**/*.test.{ts,tsx}',
        'src/**/__tests__/**',
        'src/test/**',
        // Generated API contract types: produced by
        // frontend/scripts/generate-api-types.mjs, never hand-edited, and
        // type-only so they must not be part of the coverage measure.
        'src/shared/api/generated/**',
      ],
      reporter: ['text', 'json', 'html'],
      // Re-baselined 2026-10-24 for the full-tree measure (TC-3a, TEST-103).
      // Previous-previous (imported files only): 50/40/45/50 read over the
      // 37/66 imported files (540/732 statements = 73.77%). With `include` the
      // whole tree is measured: 1299 statements / 812 branches / 403 functions
      // / 1226 lines.
      // TC-3a baseline: statements 43.03% (559/1299), branches 47.29%
      // (384/812), functions 32.00% (129/403), lines 43.39% (532/1226).
      // Re-measured after TC-4's tests: statements 45.72% (594/1299), branches
      // 48.76% (396/812), functions 33.99% (137/403), lines 46.24% (567/1226).
      // Each floor sits just below its measured value so a real regression fails
      // the gate while ordinary churn does not.
      thresholds: {
        statements: 42,
        branches: 47,
        functions: 31,
        lines: 42,
      },
    },
  },
})
