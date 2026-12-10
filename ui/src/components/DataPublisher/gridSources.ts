import { createSelector } from '@reduxjs/toolkit';

import { TASK_UNCOLLECTED } from '../../constants';
import { type RootState } from '../../ts-store';
import { type GridRaster, gridRaster, gridSize } from '../Plot/gridRaster';
import { collectionKey } from './collection';

/**
 * Rasters of the 2D sources published by queued tasks on a grid, by grid
 * (shape) id, updated with the latest data. A grid collected several times
 * shows its latest collection (last in the queue). Tasks not collected yet
 * are ignored, so they never show an older source with the same key.
 * A source can also name its grid in `meta.shape`, e.g. the mesh scan of a
 * centring task; it then counts as later than the queued tasks.
 */
export const selectGridRasters = createSelector(
  [
    (state: RootState) => state.dataPublisher,
    (state: RootState) => state.sampleGrid.sampleList,
  ],
  ({ sources, data, runs }, sampleList): Record<string, GridRaster> => {
    const taskByCollection = new Map<string, { grid: string; order: number }>();
    Object.values(sampleList).forEach(({ tasks }) => {
      tasks.forEach(({ state, parameters }) => {
        const { shape, path, prefix, run_number } = parameters;
        if (
          state !== TASK_UNCOLLECTED &&
          typeof shape === 'string' &&
          typeof path === 'string'
        ) {
          const key = collectionKey(path, prefix, run_number as number);
          taskByCollection.set(key, {
            grid: shape,
            order: taskByCollection.size,
          });
        }
      });
    });

    const latest = new Map<string, { order: number; raster: GridRaster }>();
    Object.values(sources).forEach((desc, index) => {
      const { shape } = desc.meta;
      const task =
        taskByCollection.get(desc.collection) ??
        (typeof shape === 'string' && shape
          ? { grid: shape, order: taskByCollection.size + index }
          : undefined);
      const size = gridSize(desc);
      if (task && size && task.order >= (latest.get(task.grid)?.order ?? -1)) {
        const raster = gridRaster(desc.id, ...size);
        raster.update(data[desc.id], runs[desc.id] ?? 0);
        latest.set(task.grid, { order: task.order, raster });
      }
    });
    return Object.fromEntries(
      [...latest].map(([grid, { raster }]) => [grid, raster]),
    );
  },
);
