import { useMemo, useRef } from 'react';
import { type default as UPlot } from 'uplot';

import {
  type DataPoints,
  type SourceDescription,
} from '../../reducers/dataPublisher';
import ColorBar from './ColorBar';
import { colorPointsPaths, extent } from './colorScale';
import { nearestPoint, pointTooltipPlugin } from './pointTooltip';
import UPlotChart, { type ChartOptions } from './UPlotChart';

const COLOR = '#0d6efd';

type GetZ = () => number[] | null | undefined;

function chartOptions(
  desc: SourceDescription,
  getZ: GetZ | null,
): ChartOptions {
  const [xLabel = 'x', yLabel = 'y'] = desc.axis_labels;
  const [min, max] = desc.range;
  const scatter = desc.plot_type === 'scatter';

  let points: UPlot.Series.Points = { show: scatter, size: 4, fill: COLOR };
  let paths: UPlot.Series.PathBuilder | undefined = scatter
    ? () => null
    : undefined;
  if (getZ) {
    points = { show: false };
    paths = colorPointsPaths(getZ);
  }

  return {
    legend: { show: false },
    // Hover marker on the point nearest in x and y, not only in x
    cursor: {
      dataIdx: (u, _seriesIdx, closestIdx) => {
        const { left, top } = u.cursor;
        if (left === undefined || top === undefined) {
          return closestIdx;
        }
        return nearestPoint(u, left, top)?.idx ?? closestIdx;
      },
    },
    plugins: [pointTooltipPlugin(desc.axis_labels, getZ)],
    scales: {
      x: { time: false },
      ...(Number.isFinite(min) &&
        Number.isFinite(max) && { y: { range: [min, max] } }),
    },
    axes: [{ label: xLabel }, { label: yLabel }],
    series: [
      { label: xLabel },
      { label: yLabel, stroke: COLOR, points, paths },
    ],
  };
}

interface PointsPlotProps {
  desc: SourceDescription;
  data: DataPoints;
  height: number;
}

/**
 * The points ordered by x, each z kept with its point. uPlot needs ascending x:
 * it finds the x extent and the range of points to draw by binary search.
 * Producers may publish out of order (e.g. images processed in parallel).
 */
export function sortByX(data: DataPoints): DataPoints {
  const { x, y, z } = data;
  let sorted = true;
  for (let i = 1; i < x.length && sorted; i++) {
    sorted = x[i - 1] <= x[i];
  }
  if (sorted) {
    return data;
  }
  const order = x.map((_, i) => i).sort((a, b) => x[a] - x[b] || a - b);
  return {
    x: order.map((i) => x[i]),
    y: order.map((i) => y[i]),
    ...(z && { z: order.map((i) => z[i]) }),
  };
}

/** Points of a 1D source, coloured by z if published. */
export default function PointsPlot({
  desc,
  data: rawData,
  height,
}: PointsPlotProps) {
  const data = useMemo(() => sortByX(rawData), [rawData]);
  // The paths function reads z through a ref, so new points don't rebuild the chart
  const zRef = useRef(data.z);
  zRef.current = data.z;
  const colorByZ = (data.z?.length ?? 0) > 0;

  const options = useMemo(
    () => chartOptions(desc, colorByZ ? () => zRef.current : null),
    [desc, colorByZ],
  );
  const chartData = useMemo<UPlot.AlignedData>(() => [data.x, data.y], [data]);
  const [zMin, zMax] = useMemo(
    () => (colorByZ && data.z ? extent(data.z) : [Number.NaN, Number.NaN]),
    [colorByZ, data],
  );

  return (
    <>
      <UPlotChart options={options} data={chartData} height={height} />
      {colorByZ && (
        <ColorBar label={desc.axis_labels[2]} min={zMin} max={zMax} />
      )}
    </>
  );
}
