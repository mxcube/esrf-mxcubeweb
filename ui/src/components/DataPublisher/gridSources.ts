import { createSelector } from '@reduxjs/toolkit';

import { TASK_UNCOLLECTED } from '../../constants';
import { type RootState } from '../../ts-store';
import { type GridRaster, gridRaster, gridSize } from '../Plot/gridRaster';
import { collectedTasks, taskOfCollection } from './collection';

/**
 * Rasters of the 2D sources published by collected tasks on a grid, by grid
 * (shape) id, updated with the latest data. A grid collected several times
 * shows its latest collection (last in the queue). Tasks not collected yet
 * are ignored, so they never show an older source with the same key.
 * A source can also name its grid in `meta.shape`, e.g. the mesh scan of a
 * centring task; it is used when it belongs to a collected task (see
 * taskOfCollection). Only the current sample's tasks count, as shape ids
 * start again for every sample.
 */
export const selectGridRasters = createSelector(
  [
    (state: RootState) => state.dataPublisher,
    (state: RootState) => state.sampleGrid.sampleList,
    (state: RootState) => state.queue.current,
  ],
  (
    { sources, data, runs },
    sampleList,
    currentSample,
  ): Record<string, GridRaster> => {
    const tasks = collectedTasks(sampleList, currentSample, TASK_UNCOLLECTED);
    const latest = new Map<string, { order: number; raster: GridRaster }>();
    Object.values(sources).forEach((desc) => {
      const task = taskOfCollection(desc.collection, tasks);
      const { shape } = desc.meta;
      const grid =
        typeof shape === 'string' && shape
          ? shape
          : tasks.get(desc.collection)?.shape;
      const size = gridSize(desc);
      if (
        task &&
        typeof grid === 'string' &&
        size &&
        task.order >= (latest.get(grid)?.order ?? -1)
      ) {
        const raster = gridRaster(desc.id, ...size);
        raster.update(data[desc.id], runs[desc.id] ?? 0);
        latest.set(grid, { order: task.order, raster });
      }
    });
    return Object.fromEntries(
      [...latest].map(([grid, { raster }]) => [grid, raster]),
    );
  },
);
