import { createSelector } from '@reduxjs/toolkit';

import { TASK_UNCOLLECTED } from '../../constants';
import { type RootState } from '../../ts-store';
import { extent } from '../Plot/colorScale';
import { collectedTasks, taskOfCollection } from './collection';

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
 * is `meta.points` if published, else the largest x so far. Only sources
 * of the current sample's collected tasks are used (see taskOfCollection),
 * as shape ids start again for every sample; a line with several sources
 * shows the one of the latest task.
 */
export const selectLineProfiles = createSelector(
  [
    (state: RootState) => state.dataPublisher,
    (state: RootState) => state.sampleGrid.sampleList,
    (state: RootState) => state.queue.current,
  ],
  (
    { sources, data },
    sampleList,
    currentSample,
  ): Record<string, LineProfile> => {
    const tasks = collectedTasks(sampleList, currentSample, TASK_UNCOLLECTED);
    const profiles: Record<string, LineProfile> = {};
    const orders: Record<string, number> = {};
    Object.values(sources).forEach((desc) => {
      const { shape } = desc.meta;
      if (desc.data_dim !== 1 || typeof shape !== 'string' || !shape) {
        return;
      }
      const task = taskOfCollection(desc.collection, tasks);
      if (!task || task.order < (orders[shape] ?? -1)) {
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
      orders[shape] = task.order;
    });
    return profiles;
  },
);
