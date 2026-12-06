import { describe, it, expect } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Enforces the FSD layering rules that no lint rule covers:
 *
 * 1. files under `shared/` must never import from `features/` or `app/`;
 * 2. the dashboard feature may reach the upload feature only through upload's
 *    public entry (`features/upload`), with one documented exception — the
 *    standalone legacy dialog, which stays a lazy dynamic import so its chunk
 *    never pulls the managed dialog in;
 * 3. the upload feature must never import the dashboards feature.
 *
 * The rules were silently violated before this test existed (four shared/
 * production files, plus the dashboards ↔ upload reverse edge), and a rule with
 * no enforcement is a rule that regresses. The scan is textual on purpose: it
 * matches the import specifier a reader would see, so a reintroduced edge fails
 * here rather than in production. The classification helpers are pure so the
 * negative fixtures below prove a deep import is rejected without adding a
 * source file that violates layering.
 */

const SRC_ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..')

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (statSync(full).isDirectory()) {
      walk(full, out)
    } else if (/\.(ts|tsx)$/.test(entry)) {
      out.push(full)
    }
  }
  return out
}

/** Test sources are not production edges; the sibling-feature rules skip them. */
function isTestPath(fullPath: string): boolean {
  return /(?:^|[\\/])__tests__(?:[\\/]|$)/.test(fullPath) || /\.(?:test|spec)\.(?:ts|tsx)$/.test(fullPath)
}

function productionFilesUnder(dir: string): string[] {
  return walk(dir).filter((file) => !isTestPath(file))
}

/** True when a module specifier escapes `shared/` into a sibling layer. */
function crossesIntoFeatureOrApp(specifier: string): boolean {
  // Relative specifiers only; an alias would be caught by the same pattern.
  return /(?:^|\/)features(?:\/|$)/.test(specifier) || /(?:^|\/)app(?:\/|$)/.test(specifier)
}

/** True when the specifier reaches into the named sibling feature at any depth. */
function entersFeature(specifier: string, feature: string): boolean {
  return new RegExp(`(?:^|/)${feature}(?:/|$)`).test(specifier)
}

/** True when the specifier names the feature's public entry and nothing deeper. */
function namesFeatureEntry(specifier: string, feature: string): boolean {
  return new RegExp(`(?:^|/)${feature}(?:/index)?$`).test(specifier)
}

/**
 * The one sanctioned lazy boundary from dashboards into upload: the standalone
 * legacy dialog. It stays a dynamic import so the legacy chunk never pulls the
 * managed dialog, controller or capabilities into the browser bundle.
 */
const LAZY_STANDALONE_UPLOAD_MODAL = /(?:^|\/)upload\/ui\/UploadModal$/

/**
 * Dashboards may reach upload only through the public entry, plus the single
 * documented lazy import of the standalone legacy dialog. Any other specifier
 * that enters `upload/` is a deep import and a violation.
 */
function dashboardsUploadViolations(label: string, specifiers: string[]): string[] {
  const violations: string[] = []
  for (const specifier of specifiers) {
    if (!entersFeature(specifier, 'upload')) continue
    const allowed =
      namesFeatureEntry(specifier, 'upload') || LAZY_STANDALONE_UPLOAD_MODAL.test(specifier)
    if (!allowed) {
      violations.push(`${label} → ${specifier}`)
    }
  }
  return violations
}

/** Upload must not depend on the dashboards feature at all, in any import form. */
function uploadDashboardsViolations(label: string, specifiers: string[]): string[] {
  const violations: string[] = []
  for (const specifier of specifiers) {
    if (entersFeature(specifier, 'dashboards')) {
      violations.push(`${label} → ${specifier}`)
    }
  }
  return violations
}

function importSpecifiers(source: string): string[] {
  const specifiers: string[] = []
  // Three alternatives, all aware that a cross-layer edge can be reintroduced
  // through any of them:
  //   1. static `import ... from '...'` / `export ... from '...'` (incl.
  //      `export * from` and `export { x } from` re-exports);
  //   2. side-effect `import '...'`;
  //   3. dynamic `import('...')`, with optional whitespace or a comment before
  //      the specifier — the lazy-loading idiom `app/routes.tsx` already uses.
  const pattern =
    /(?:import|export)\s+[^'"]*?from\s*['"]([^'"]+)['"]|(?:^|[^\w$])import\s*['"]([^'"]+)['"]|(?:^|[^\w$])import\s*\(\s*\/\*[\s\S]*?\*\/\s*['"]([^'"]+)['"]|(?:^|[^\w$])import\s*\(\s*['"]([^'"]+)['"]/g
  let match: RegExpExecArray | null
  while ((match = pattern.exec(source)) !== null) {
    const specifier = match[1] ?? match[2] ?? match[3] ?? match[4]
    if (specifier !== undefined) {
      specifiers.push(specifier)
    }
  }
  return specifiers
}

function relativeLabel(file: string): string {
  return file.replace(SRC_ROOT, 'src')
}

describe('FSD layering — shared must not import features/app', () => {
  it('has no file under shared/ importing from features/ or app/', () => {
    const violations: string[] = []
    const sharedRoot = join(SRC_ROOT, 'shared')

    for (const file of walk(sharedRoot)) {
      const source = readFileSync(file, 'utf8')
      for (const specifier of importSpecifiers(source)) {
        if (crossesIntoFeatureOrApp(specifier)) {
          violations.push(`${file.replace(SRC_ROOT, 'src')} → ${specifier}`)
        }
      }
    }

    expect(violations).toEqual([])
  })
})

describe('FSD layering — dashboards ↔ upload boundary', () => {
  it('has no dashboards production file importing upload internals', () => {
    const violations: string[] = []
    for (const file of productionFilesUnder(join(SRC_ROOT, 'features', 'dashboards'))) {
      violations.push(
        ...dashboardsUploadViolations(relativeLabel(file), importSpecifiers(readFileSync(file, 'utf8'))),
      )
    }
    expect(violations).toEqual([])
  })

  it('has no upload production file importing dashboards', () => {
    const violations: string[] = []
    for (const file of productionFilesUnder(join(SRC_ROOT, 'features', 'upload'))) {
      violations.push(
        ...uploadDashboardsViolations(relativeLabel(file), importSpecifiers(readFileSync(file, 'utf8'))),
      )
    }
    expect(violations).toEqual([])
  })

  it('rejects a deep dashboards → upload import (fixture)', () => {
    const specifiers = importSpecifiers(
      "import { useManagedBatchLane } from '../../../upload/model/useManagedBatchController'",
    )
    expect(dashboardsUploadViolations('fixture', specifiers)).toEqual([
      'fixture → ../../../upload/model/useManagedBatchController',
    ])
  })

  it('rejects an upload → dashboards import (fixture)', () => {
    const specifiers = importSpecifiers(
      "import type { DataActionReason } from '../../dashboards/ui/managed/managedDataActionsState'",
    )
    expect(uploadDashboardsViolations('fixture', specifiers)).toEqual([
      'fixture → ../../dashboards/ui/managed/managedDataActionsState',
    ])
  })

  it('permits the public entry and the one lazy standalone dialog', () => {
    const specifiers = importSpecifiers(
      [
        "import { ManagedBatchUploadModal } from '../../../upload'",
        "const UploadModal = lazy(() => import('../../upload/ui/UploadModal').then((module) => ({ default: module.UploadModal })))",
      ].join('\n'),
    )
    expect(dashboardsUploadViolations('fixture', specifiers)).toEqual([])
  })
})
