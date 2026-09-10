import { useEffect, useRef, useState } from "react";

/* The charts are hand-written SVG with a fixed 320-unit viewBox and
 * `width: 100%`, which means the browser scales the drawing to fit its card --
 * ink and all. At 680px that is a 2.1x magnification: 9px axis labels land at
 * 19px and the 2px trend line at 4.3px. The chart does not get more detailed,
 * only bigger, which is exactly what a wide chart should not do.
 *
 * So the viewBox is measured rather than fixed. Drawing at the card's own pixel
 * width keeps every stroke and label at the size it was chosen to be, on a
 * phone and on a monitor, and spends the extra desktop width on resolution --
 * more days per chart, further apart -- instead of on scale. */

/** Measures the element it is attached to. `fallback` is used for the first
 *  paint, before the observer has reported, and on the server. */
export function useChartWidth(fallback: number) {
  const ref = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(fallback);

  useEffect(() => {
    const el = ref.current;
    if (el === null) return;

    // ResizeObserver, not a window resize listener: the desktop rail appearing
    // at 900px changes this card's width without the window changing size, and
    // so does the goal editor swapping in a narrower column.
    const ro = new ResizeObserver((entries) => {
      const w = Math.round(entries[0].contentRect.width);
      if (w > 0) setWidth(w);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  return [ref, width] as const;
}

/** Chart height from its measured width.
 *
 *  `ratio` is deliberately below each chart's own aspect, so at phone widths the
 *  `min` floor always wins and the chart is pixel-for-pixel what it is today.
 *  Past that the chart grows, but slower than its aspect would, until `max`
 *  stops it -- so a wide card gets a flatter chart rather than a taller one,
 *  which is the shape a time series wants anyway. */
export function chartHeight(
  width: number,
  min: number,
  max: number,
  ratio: number,
) {
  return Math.min(max, Math.max(min, Math.round(width * ratio)));
}
