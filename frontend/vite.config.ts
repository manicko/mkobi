import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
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
    // The gate runs 73 files across 15 forked workers, so a heavily contended
    // interaction case can reach ~20 s while its assertion work is well under a
    // second. Measured across full-gate runs: median case 5 ms, p99 ~2 s, worst
    // case 19.9 s (a 200-option list plus a full chart page under 15-way CPU
    // competition). 30 s is that worst case with 50% headroom; it is not a
    // relabelled assertion budget. A case that hangs on a real defect still
    // fails, only 6x later.
    testTimeout: 30_000,
    coverage: {
      provider: 'v8',
      // Vitest 4.1.7 has no `coverage.all` (removed after v2); `include` is the
      // supported mechanism and makes unimported files part of the measure.
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/**/*.test.{ts,tsx}',
        'src/**/__tests__/**',
        'src/test/**',
        // Declaration-only file with no executable statement; without excluding
        // it, the full-tree measure reports it as uncovered source.
        'src/react-plotly.d.ts',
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
