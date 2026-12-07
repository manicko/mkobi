import { formatDate } from '../../../../shared/utils/formatDate'
import { ABSENT_CELL_MARKER, NO_ROWS_MESSAGE, isAbsentValue } from './chartStates'

interface TableChartData {
  columns?: string[]
  rows: Record<string, unknown>[]
}

interface TableChartProps {
  data: TableChartData
  title?: string
}

function getDisplayValue(value: unknown): string {
  if (isAbsentValue(value)) {
    return ABSENT_CELL_MARKER
  }
  if (typeof value === 'object') {
    return JSON.stringify(value)
  }
  // Handle date strings with consistent formatting
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}/.test(value)) {
    return formatDate(value)
  }
  // At this point value is string | number | boolean | bigint | symbol
  // eslint-disable-next-line @typescript-eslint/no-base-to-string
  return String(value)
}

/**
 * The columns to show: the served union when the caller has one, otherwise the
 * row-zero key set.
 *
 * The row-zero fallback is the pre-contract behaviour and is kept only for
 * older payloads without served lists. A row-zero key set cannot see a column
 * that first appears on a later row, which is exactly what the served union
 * fixes.
 */
function tableColumns(data: TableChartData): string[] {
  if (data.columns !== undefined && data.columns.length > 0) return data.columns
  return Object.keys(data.rows[0] ?? {})
}

export function TableChart({ data, title }: TableChartProps) {
  const displayColumns = tableColumns(data)

  if (!data.rows || data.rows.length === 0) {
    return <p>{NO_ROWS_MESSAGE}</p>
  }

  return (
    <div>
      {title && <h3>{title}</h3>}
      <table
        role="grid"
        aria-label={`Data table: ${title || 'chart'}`}
        style={{ width: '100%', borderCollapse: 'collapse' }}
      >
        <caption
          style={{
            position: 'absolute',
            width: '1px',
            height: '1px',
            padding: 0,
            margin: '-1px',
            overflow: 'hidden',
            clip: 'rect(0, 0, 0, 0)',
            whiteSpace: 'nowrap',
            border: 0,
          }}
        >
          {title || 'Data table'}
        </caption>
        <thead>
          <tr>
            {displayColumns.map((col) => (
              <th key={col} scope="col" style={{ border: '1px solid #ddd', padding: '8px', textAlign: 'left' }}>
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((row, idx) => (
            <tr key={idx}>
              {displayColumns.map((col) => (
                <td key={col} style={{ border: '1px solid #ddd', padding: '8px' }}>
                  {getDisplayValue(row[col])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}