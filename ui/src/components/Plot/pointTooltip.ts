import { type default as UPlot } from 'uplot';

import styles from './PointTooltip.module.css';

// Largest cursor distance to a point that shows its values (px)
const MAX_DISTANCE = 15;

/**
 * Index of the point nearest to (left, top), in plot pixels.
 * @returns index and distance (px), or null without points.
 */
export function nearestPoint(
  u: UPlot,
  left: number,
  top: number,
): { idx: number; distance: number } | null {
  const [xs, ys] = u.data as [number[], (number | null)[]];
  let best: { idx: number; distance: number } | null = null;
  for (const [i, y] of ys.entries()) {
    if (y !== null) {
      const distance = Math.hypot(
        u.valToPos(xs[i], 'x') - left,
        u.valToPos(y, 'y') - top,
      );
      if (!best || distance < best.distance) {
        best = { idx: i, distance };
      }
    }
  }
  return best;
}

/** Value with 4 significant digits, without trailing zeros. */
export function formatValue(value: number): string {
  return String(Number.parseFloat(value.toPrecision(4)));
}

/**
 * uPlot plugin: the values of the point under the cursor in an overlay.
 * @param labels x, y and z axis labels.
 * @param getZ z of each point, or null.
 * @returns the plugin.
 */
export function pointTooltipPlugin(
  labels: string[],
  getZ: (() => number[] | null | undefined) | null,
): UPlot.Plugin {
  let tip: HTMLDivElement | null = null;

  function hide() {
    if (tip) {
      tip.style.display = 'none';
    }
  }

  return {
    hooks: {
      init: (u) => {
        tip = document.createElement('div');
        tip.className = styles.tooltip;
        hide();
        u.over.append(tip);
        u.over.addEventListener('mouseleave', hide);
      },
      setCursor: (u) => {
        const { left, top } = u.cursor;
        if (!tip || left === undefined || top === undefined || left < 0) {
          hide();
          return;
        }
        const point = nearestPoint(u, left, top);
        if (!point || point.distance > MAX_DISTANCE) {
          hide();
          return;
        }
        const { idx } = point;
        const x = u.data[0][idx];
        const y = u.data[1][idx] ?? Number.NaN;
        const z = getZ?.()?.[idx];
        const values = [x, y, ...(z === undefined ? [] : [z])];
        tip.replaceChildren(
          ...values.map((value, i) => {
            const line = document.createElement('div');
            line.textContent = `${labels[i] ?? 'xyz'[i]}: ${formatValue(
              value,
            )}`;
            return line;
          }),
        );
        const px = u.valToPos(x, 'x');
        const py = u.valToPos(y, 'y');
        // Left of the point when near the right edge
        const flip = px > u.over.clientWidth / 2;
        tip.style.left = `${px}px`;
        tip.style.top = `${py}px`;
        tip.style.transform = flip
          ? 'translate(calc(-100% - 8px), -50%)'
          : 'translate(8px, -50%)';
        tip.style.display = 'block';
      },
    },
  };
}
