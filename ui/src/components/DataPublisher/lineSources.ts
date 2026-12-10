import { createSelector } from '@reduxjs/toolkit';

import { type RootState } from '../../ts-store';
import { extent } from '../Plot/colorScale';

/** Values of a 1D source along a line shape: values[i] is point i + 1. */
export interface LineProfile {
  sourceId: string;
  points: number;
  values: (number | undefined)[];
  min: number;
  max: number;
}

/**
 * Profiles of the 1D sources published on a line shape, by line (shape) id.
 * A source is linked to a line by `meta.shape`; x is the point number along
 * the line, from 1 at the first end, and y the value. The number of points
 * is `meta.points` if published, else the largest x so far. A line with
 * several sources shows the last one registered.
 */
export const selectLineProfiles = createSelector(
  [(state: RootState) => state.dataPublisher],
  ({ sources, data }): Record<string, LineProfile> => {
    const profiles: Record<string, LineProfile> = {};
    Object.values(sources).forEach((desc) => {
      const { shape } = desc.meta;
      if (desc.data_dim !== 1 || typeof shape !== 'string' || !shape) {
        return;
      }
      const { x = [], y = [] } = data[desc.id] ?? {};
      const metaPoints = Number(desc.meta.points);
      const points =
        Number.isInteger(metaPoints) && metaPoints > 0
          ? metaPoints
          : Math.max(0, ...x.map((v) => Math.round(v)));
      if (points < 1) {
        return;
      }
      const values: (number | undefined)[] = Array.from({ length: points });
      x.forEach((xv, i) => {
        const index = Math.round(xv) - 1;
        if (index >= 0 && index < points && Number.isFinite(y[i])) {
          values[index] = y[i];
        }
      });
      const [min, max] = extent(values.filter((v) => v !== undefined));
      profiles[shape] = { sourceId: desc.id, points, values, min, max };
    });
    return profiles;
  },
);
