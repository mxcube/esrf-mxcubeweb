/** Same key as mxcubecore.model.data_publisher.collection_key. */
export function collectionKey(
  directory: string,
  prefix: string,
  runNumber: number | string,
): string {
  let dir = directory;
  while (dir.endsWith('/')) {
    dir = dir.slice(0, -1);
  }
  return `${dir}/${prefix}_${runNumber}`;
}

/** Collected task: its queue order (later is higher) and shape. */
export interface CollectedTask {
  order: number;
  shape: unknown;
}

interface TaskLike {
  state: number;
  parameters: Record<string, unknown>;
}

/**
 * Collected tasks by collection key, with their order in the queue. Only the
 * tasks of `currentSample` are used when it is set: shape ids (G1, L1, ...)
 * start again for every sample, so a source of another sample would land on
 * the wrong shape.
 */
export function collectedTasks(
  sampleList: Record<string, { sampleID?: string; tasks: TaskLike[] }>,
  currentSample: string,
  uncollected: number,
): Map<string, CollectedTask> {
  const tasks = new Map<string, CollectedTask>();
  Object.entries(sampleList).forEach(([sampleID, sample]) => {
    if (currentSample && sampleID !== currentSample) {
      return;
    }
    sample.tasks.forEach(({ state, parameters }) => {
      const { shape, path, prefix, run_number } = parameters;
      if (
        state !== uncollected &&
        typeof path === 'string' &&
        typeof prefix === 'string'
      ) {
        const key = collectionKey(path, prefix, run_number as number | string);
        tasks.set(key, { order: tasks.size, shape });
      }
    });
  });
  return tasks;
}

/**
 * The task a collection belongs to: the task's own collection, or one it
 * collects on the way, in the same directory with a name prefix, e.g.
 * `mesh_<prefix>_<run>` of a centring task `<prefix>_<run>`.
 */
export function taskOfCollection(
  collection: string,
  tasks: Map<string, CollectedTask>,
): CollectedTask | undefined {
  const own = tasks.get(collection);
  if (own) {
    return own;
  }
  const slash = collection.lastIndexOf('/');
  const directory = collection.slice(0, slash + 1);
  const name = collection.slice(slash + 1);
  let found: CollectedTask | undefined;
  tasks.forEach((task, key) => {
    if (
      key.startsWith(directory) &&
      !key.slice(directory.length).includes('/') &&
      name.endsWith(`_${key.slice(directory.length)}`) &&
      (!found || task.order > found.order)
    ) {
      found = task;
    }
  });
  return found;
}
