import * as React from 'react';
import { FormControl, InputLabel, MenuItem, Select } from '@mui/material';
import type { SelectChangeEvent } from '@mui/material/Select';
import {
  CHART_PALETTES, DEFAULT_PALETTE, PALETTE_IDS,
  type ChartPaletteId,
} from './chartPalettes';

const STORAGE_KEY = 'mkobi.dashboard.chart_palette.v2';
const isPalette = (value: unknown): value is ChartPaletteId =>
  typeof value === 'string' && PALETTE_IDS.some(id => id === value);

export function useChartPalette() {
  const [palette, setPalette] = React.useState<ChartPaletteId>(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      return isPalette(saved) ? saved : DEFAULT_PALETTE;
    } catch { return DEFAULT_PALETTE; }
  });
  const changePalette = React.useCallback((next: ChartPaletteId) => {
    setPalette(next);
    try { window.localStorage.setItem(STORAGE_KEY, next); } catch { /* storage optional */ }
  }, []);
  return { palette, changePalette };
}

/** Place only in DashboardView toolbar, after the six analytics filters.
 * DO NOT modify app Header, MUI ThemeProvider or global palette.
 */
export function ChartPaletteSelector({
  palette, onChange,
}: { palette: ChartPaletteId; onChange: (id: ChartPaletteId) => void }) {
  const handleChange = (e: SelectChangeEvent<ChartPaletteId>) => {
    const value = e.target.value;
    if (isPalette(value)) onChange(value);
  };
  return (
    <FormControl size="small" sx={{ minWidth: 208 }}>
      <InputLabel id="mkobi-chart-palette-label">Палитра графиков</InputLabel>
      <Select
        labelId="mkobi-chart-palette-label"
        id="mkobi-chart-palette-select"
        aria-label="Палитра графиков"
        value={palette}
        label="Палитра графиков"
        onChange={handleChange}
      >
        {PALETTE_IDS.map(id => (
          <MenuItem key={id} value={id}>{id} — {CHART_PALETTES[id].name}</MenuItem>
        ))}
      </Select>
    </FormControl>
  );
}
