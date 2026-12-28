import { useEventListener, useResizeObserver } from '@vueuse/core';

/**
 * Calls `callback` when `target` or the window is resized. Both listeners are
 * removed automatically when the current scope is disposed.
 *
 * useResizeObserver catches resizes of the element alone. The window listener
 * covers browserslist targets without ResizeObserver, such as Chrome 49-63 and
 * iOS 10-13.3.
 * @param {import('vue').Ref} target - ref to the element or component to observe
 * @param {Function} callback - called on each resize
 */
export default function useElementResize(target, callback) {
  useResizeObserver(target, callback);
  useEventListener(window, 'resize', callback);
}
