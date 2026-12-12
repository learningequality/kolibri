import { useEventListener, useResizeObserver } from '@vueuse/core';

/**
 * Calls `callback` whenever the target element or the window resizes.
 *
 * The observer catches an element resized without a window resize, such as a
 * container narrowed by a sibling; the window listener covers the browserslist
 * targets that predate ResizeObserver, where useResizeObserver no-ops. Both
 * auto-dispose on scope unmount, and a null target is ignored.
 * @param {import('vue').Ref<HTMLElement|null>} target - Ref to the element to observe
 * @param {() => void} callback - Called on every resize of the element or window
 */
export default function useElementResize(target, callback) {
  useResizeObserver(target, callback);
  useEventListener(window, 'resize', callback);
}
