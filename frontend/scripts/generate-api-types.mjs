#!/usr/bin/env node
// Generate the TypeScript modules for the backend OpenAPI contract.
//
// The backend document is exported deterministically from the live application
// by `.ai/tools/export_openapi.py` inside the pinned `test-app` image and
// committed at `.ai/context/openapi.json`. This script is the one host-side
// consumer. It produces two generated modules under `src/shared/api/generated/`:
//
//   api.ts          openapi-typescript's types-only view of the whole document
//   constraints.ts  an allow-listed projection of stable schema constraints the
//                   TypeScript type system cannot carry on its own (task 225)
//
//   node scripts/generate-api-types.mjs           # write the modules
//   node scripts/generate-api-types.mjs --check   # diff without touching the tree
//
// Both the OpenAPI document and the generated modules are generated artifacts;
// never hand-edit any of them. Each generated module carries a "do not make
// direct changes" header.
//
// The constraint projection is deliberately allow-listed: only the schema names
// and field names named below are read, so an unrelated server change never
// silently reshapes the client contract. Every value is validated first, so a
// missing or inconsistent server constraint fails generation instead of emitting
// a guessed default. Task 232 extends the same mechanism with the managed-query
// option-page and selection bounds, all derived from the published schema.

import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import openapiTS from 'openapi-typescript'

const scriptDir = dirname(fileURLToPath(import.meta.url))
const frontendDir = resolve(scriptDir, '..')
const repoRoot = resolve(frontendDir, '..')

const INPUT = join(repoRoot, '.ai', 'context', 'openapi.json')
const GENERATED_DIR = join(frontendDir, 'src', 'shared', 'api', 'generated')
const OUTPUT_API = join(GENERATED_DIR, 'api.ts')
const OUTPUT_CONSTRAINTS = join(GENERATED_DIR, 'constraints.ts')

// Allow-list of the schema/field pairs whose constraints are projected.
const DASHBOARD_DESCRIPTION_SCHEMAS = ['DashboardCreate', 'DashboardUpdate']
// The single published dashboard-name rule (QLT-001). All three write DTOs
// point at the same neutral annotation, so the projection rejects any divergence.
const DASHBOARD_NAME_FIELDS = [
  ['DashboardCreate', 'name'],
  ['DashboardUpdate', 'name'],
  ['DashboardPackageApplyRequest', 'name'],
]
const PASSWORD_POLICY_FIELDS = [
  ['RegisterRequest', 'password'],
  ['ChangePasswordRequest', 'new_password'],
  ['UserCreateRequest', 'password'],
]
const PASSWORD_POLICY_KEYS = [
  'minLength',
  'maxBytes',
  'requiresAsciiLetter',
  'requiresDecimalDigit',
]

// Managed-query option page (task 232). The page limit is a request field, so
// its minimum/maximum/default are normal OpenAPI schema keywords on
// ``QueryOptionControl.limit``. The selection-count and value-length bounds live
// on the request's selection arrays. Only published keywords are read here; a
// bound that is genuinely not expressed in the schema would need owner-side
// metadata instead (none of the consumed bounds are, so this projection stays
// entirely schema-derived).
const MANAGED_QUERY_OPTION_SCHEMA = 'QueryOptionControl'
const MANAGED_QUERY_REQUEST_SCHEMA = 'DashboardPackageQueryRequest'
const MANAGED_SELECTION_ARRAY_FIELDS = ['advertisers', 'display_brands']

function integerBound(value, where) {
  if (!Number.isInteger(value)) {
    throw new Error(`${where} is not an integer`)
  }
  return value
}

function projectManagedQueryBounds(document) {
  const optionLimit = componentSchema(document, MANAGED_QUERY_OPTION_SCHEMA).properties?.limit
  if (!optionLimit) {
    throw new Error(`schema "${MANAGED_QUERY_OPTION_SCHEMA}" has no limit property`)
  }
  const minimum = integerBound(optionLimit.minimum, `${MANAGED_QUERY_OPTION_SCHEMA}.limit.minimum`)
  const maximum = integerBound(optionLimit.maximum, `${MANAGED_QUERY_OPTION_SCHEMA}.limit.maximum`)
  const defaultValue = integerBound(optionLimit.default, `${MANAGED_QUERY_OPTION_SCHEMA}.limit.default`)
  if (minimum < 1) {
    throw new Error('managed option page limit minimum must be >= 1')
  }
  if (maximum < minimum) {
    throw new Error('managed option page limit maximum must be >= minimum')
  }
  if (defaultValue < minimum || defaultValue > maximum) {
    throw new Error('managed option page limit default must fall within [minimum, maximum]')
  }

  const request = componentSchema(document, MANAGED_QUERY_REQUEST_SCHEMA)
  const selectionMaxima = MANAGED_SELECTION_ARRAY_FIELDS.map((name) => {
    const field = request.properties?.[name]
    if (!field) {
      throw new Error(`schema "${MANAGED_QUERY_REQUEST_SCHEMA}" has no ${name} property`)
    }
    return integerBound(field.maxItems, `${MANAGED_QUERY_REQUEST_SCHEMA}.${name}.maxItems`)
  })
  const valueLengths = MANAGED_SELECTION_ARRAY_FIELDS.map((name) => {
    const items = request.properties?.[name]?.items
    if (!items) {
      throw new Error(`schema "${MANAGED_QUERY_REQUEST_SCHEMA}".${name} has no items`)
    }
    return integerBound(items.maxLength, `${MANAGED_QUERY_REQUEST_SCHEMA}.${name}.items.maxLength`)
  })
  if (new Set(selectionMaxima).size !== 1) {
    throw new Error(
      `managed selection maxItems diverged across request arrays: ${selectionMaxima.join(', ')}`,
    )
  }
  if (new Set(valueLengths).size !== 1) {
    throw new Error(
      `managed selection value maxLength diverged across request arrays: ${valueLengths.join(', ')}`,
    )
  }

  return {
    optionPageLimitMin: minimum,
    optionPageLimitMax: maximum,
    optionPageLimitDefault: defaultValue,
    maxSelectionValues: selectionMaxima[0],
    maxValueLength: valueLengths[0],
  }
}

// Normalise line endings so a CRLF checkout does not report a false drift.
function normalise(text) {
  return text.replace(/\r\n/g, '\n')
}

function loadDocument() {
  try {
    return JSON.parse(readFileSync(INPUT, 'utf8'))
  } catch (error) {
    throw new Error(
      `Cannot read the OpenAPI document at ${INPUT}. ` +
        'Export it inside the test-app image with .ai/tools/export_openapi.py first.',
      { cause: error },
    )
  }
}

async function renderApi(document) {
  return normalise(await openapiTS(document))
}

function componentSchema(document, name) {
  const schema = document?.components?.schemas?.[name]
  if (!schema || typeof schema !== 'object') {
    throw new Error(`OpenAPI component schema "${name}" is missing`)
  }
  return schema
}

// A nullable field wraps its string branch in an anyOf; a required field is the
// string branch itself. Resolve either shape without assuming the field is
// optional.
function stringBranch(schema, where) {
  if (Array.isArray(schema.anyOf)) {
    const branch = schema.anyOf.find((candidate) => candidate?.type === 'string')
    if (!branch) {
      throw new Error(`${where} has no string branch`)
    }
    return branch
  }
  if (schema.type !== 'string') {
    throw new Error(`${where} is not a string field`)
  }
  return schema
}

function projectDashboardDescriptionMaxLength(document) {
  const values = DASHBOARD_DESCRIPTION_SCHEMAS.map((name) => {
    const field = componentSchema(document, name).properties?.description
    if (!field) {
      throw new Error(`schema "${name}" has no description property`)
    }
    const { maxLength } = stringBranch(field, `${name}.description`)
    if (!Number.isInteger(maxLength) || maxLength < 1) {
      throw new Error(`schema "${name}".description has no integer maxLength`)
    }
    return maxLength
  })

  const unique = [...new Set(values)]
  if (unique.length !== 1) {
    throw new Error(
      `dashboard description maxLength diverged across DTOs: ${values.join(', ')}`,
    )
  }
  return unique[0]
}

function projectDashboardNameBounds(document) {
  const minima = []
  const maxima = []
  for (const [schemaName, fieldName] of DASHBOARD_NAME_FIELDS) {
    const field = componentSchema(document, schemaName).properties?.[fieldName]
    if (!field) {
      throw new Error(`schema "${schemaName}" has no ${fieldName} property`)
    }
    const { minLength, maxLength } = stringBranch(field, `${schemaName}.${fieldName}`)
    if (!Number.isInteger(minLength) || minLength < 1) {
      throw new Error(`schema "${schemaName}".${fieldName} has no integer minLength`)
    }
    if (!Number.isInteger(maxLength) || maxLength < minLength) {
      throw new Error(`schema "${schemaName}".${fieldName} has an invalid maxLength`)
    }
    minima.push(minLength)
    maxima.push(maxLength)
  }

  const uniqueMinima = [...new Set(minima)]
  if (uniqueMinima.length !== 1) {
    throw new Error(
      `dashboard name minLength diverged across DTOs: ${minima.join(', ')}`,
    )
  }
  const uniqueMaxima = [...new Set(maxima)]
  if (uniqueMaxima.length !== 1) {
    throw new Error(
      `dashboard name maxLength diverged across DTOs: ${maxima.join(', ')}`,
    )
  }
  return { minLength: uniqueMinima[0], maxLength: uniqueMaxima[0] }
}

function projectPasswordPolicy(document) {
  const policies = PASSWORD_POLICY_FIELDS.map(([schemaName, fieldName]) => {
    const field = componentSchema(document, schemaName).properties?.[fieldName]
    if (!field) {
      throw new Error(`schema "${schemaName}" has no ${fieldName} property`)
    }
    const policy = field['x-password-policy']
    if (!policy || typeof policy !== 'object') {
      throw new Error(
        `schema "${schemaName}".${fieldName} has no x-password-policy metadata`,
      )
    }
    const missing = PASSWORD_POLICY_KEYS.filter((key) => !(key in policy))
    if (missing.length > 0) {
      throw new Error(
        `schema "${schemaName}".${fieldName} password policy is missing: ${missing.join(', ')}`,
      )
    }
    if (!Number.isInteger(policy.minLength) || policy.minLength < 1) {
      throw new Error(`schema "${schemaName}".${fieldName} has an invalid minLength`)
    }
    if (!Number.isInteger(policy.maxBytes) || policy.maxBytes < 1) {
      throw new Error(`schema "${schemaName}".${fieldName} has an invalid maxBytes`)
    }
    for (const flag of ['requiresAsciiLetter', 'requiresDecimalDigit']) {
      if (typeof policy[flag] !== 'boolean') {
        throw new Error(
          `schema "${schemaName}".${fieldName} has a non-boolean ${flag}`,
        )
      }
    }
    return policy
  })

  const canonical = JSON.stringify(policies[0])
  if (policies.some((policy) => JSON.stringify(policy) !== canonical)) {
    throw new Error('password policy metadata diverged across DTOs')
  }
  return policies[0]
}

function renderConstraints(document) {
  const descriptionMaxLength = projectDashboardDescriptionMaxLength(document)
  const name = projectDashboardNameBounds(document)
  const password = projectPasswordPolicy(document)
  const managed = projectManagedQueryBounds(document)

  return [
    '/**',
    ' * This file was generated by frontend/scripts/generate-api-types.mjs from',
    ' * .ai/context/openapi.json.',
    ' * Do not make direct changes to the file.',
    ' */',
    '',
    '/**',
    ' * Maximum length, in Unicode code points, of a dashboard description.',
    ' *',
    ' * Published by the backend `DashboardCreate` and `DashboardUpdate` DTOs. The',
    ' * server validator measures Unicode code points, so a client check must count',
    ' * the same unit rather than UTF-16 code units.',
    ' */',
    `export const DASHBOARD_DESCRIPTION_MAX_LENGTH = ${descriptionMaxLength};`,
    '',
    '/**',
    ' * The single published dashboard-name length rule, in Unicode code points.',
    ' *',
    ' * Published by `DashboardCreate`, `DashboardUpdate` and',
    ' * `DashboardPackageApplyRequest` from one backend annotation. The server',
    ' * measures code points, so a client check must count the same unit, never',
    ' * UTF-16 code units. Text is kept verbatim; only the length is bounded.',
    ' */',
    `export const DASHBOARD_NAME_MIN_LENGTH = ${name.minLength};`,
    `export const DASHBOARD_NAME_MAX_LENGTH = ${name.maxLength};`,
    '',
    '/**',
    ' * The public password policy owned by the backend validator',
    ' * (`mkobi.utils.validators.validate_password_or_raise`).',
    ' *',
    ' * `minLength` is measured in Unicode code points and `maxBytes` in UTF-8',
    ' * bytes. The two `requires*` flags describe literal-character rules that JSON',
    ' * Schema cannot express.',
    ' */',
    'export interface PasswordPolicy {',
    '  readonly minLength: number;',
    '  readonly maxBytes: number;',
    '  readonly requiresAsciiLetter: boolean;',
    '  readonly requiresDecimalDigit: boolean;',
    '}',
    '',
    'export const PASSWORD_POLICY: PasswordPolicy = {',
    `  minLength: ${password.minLength},`,
    `  maxBytes: ${password.maxBytes},`,
    `  requiresAsciiLetter: ${password.requiresAsciiLetter},`,
    `  requiresDecimalDigit: ${password.requiresDecimalDigit},`,
    '};',
    '',
    '/**',
    ' * Managed-query option-page bounds, published by the `QueryOptionControl.limit`',
    ' * field. `clampPageLimit` and the complete-enumeration reader source these',
    ' * instead of re-typing the server bound.',
    ' */',
    `export const MANAGED_OPTION_PAGE_LIMIT_MIN = ${managed.optionPageLimitMin};`,
    `export const MANAGED_OPTION_PAGE_LIMIT_MAX = ${managed.optionPageLimitMax};`,
    `export const MANAGED_OPTION_PAGE_LIMIT_DEFAULT = ${managed.optionPageLimitDefault};`,
    '',
    '/**',
    ' * Managed-query request bounds published by `DashboardPackageQueryRequest`.',
    ' * `MANAGED_MAX_SELECTION_VALUES` is the shared `maxItems` on every selection',
    ' * array and `MANAGED_MAX_VALUE_LENGTH` the `maxLength` on each selected value.',
    ' */',
    `export const MANAGED_MAX_SELECTION_VALUES = ${managed.maxSelectionValues};`,
    `export const MANAGED_MAX_VALUE_LENGTH = ${managed.maxValueLength};`,
    '',
  ].join('\n')
}

async function renderAll() {
  const document = loadDocument()
  return [
    { path: OUTPUT_API, content: await renderApi(document) },
    { path: OUTPUT_CONSTRAINTS, content: renderConstraints(document) },
  ]
}

async function main() {
  const check = process.argv.includes('--check')
  const generated = await renderAll()

  if (!check) {
    mkdirSync(GENERATED_DIR, { recursive: true })
    for (const file of generated) {
      writeFileSync(file.path, file.content, 'utf8')
      process.stdout.write(`Wrote generated API contract to ${file.path}\n`)
    }
    return
  }

  // Compare in memory: the check never writes anywhere inside the repository.
  let failed = false
  for (const file of generated) {
    const fresh = normalise(file.content)

    let committed = null
    if (existsSync(file.path)) {
      committed = normalise(readFileSync(file.path, 'utf8'))
    }

    if (committed === null) {
      process.stderr.write(
        `Generated API contract is missing: ${file.path}\n` +
          'Run `npm --prefix frontend run generate` and commit the result.\n',
      )
      failed = true
      continue
    }
    if (fresh !== committed) {
      process.stderr.write(
        `Generated API contract is out of date: ${file.path}\n` +
          'Run `npm --prefix frontend run generate` and commit the result.\n',
      )
      failed = true
      continue
    }
    process.stdout.write(`Generated API contract is current: ${file.path}\n`)
  }
  if (failed) {
    process.exitCode = 1
  }
}

main().catch((error) => {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
  process.exitCode = 1
})
