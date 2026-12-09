import { useEventListener, useResizeObserver } from '@vueuse/core';

/**
 * Calls `callback` when `target` resizes (via `ResizeObserver`) or when the
 * window resizes (covering browserslist targets without `ResizeObserver`).
 * Both listeners auto-dispose on scope unmount.
 *
 * @param {import('vue').Ref<HTMLElement|null>} target - Element ref to observe
 * @param {Function} callback - Invoked on target or window resize
 */
export default function useElementResize(target, callback) {
  useResizeObserver(target, callback);
  useEventListener(window, 'resize', callback);
}
