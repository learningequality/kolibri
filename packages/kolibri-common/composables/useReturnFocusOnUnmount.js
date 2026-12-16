import { onBeforeMount, onBeforeUnmount, onUnmounted, unref } from 'vue';
import { focusPageHeading } from 'kolibri/composables/usePageTitle';

/**
 * A composable that saves the currently focused element on mount and, on unmount,
 * if focus has dropped to `<body>` or is left inside `container`, returns focus to that
 * element, or to the page H1 when it can no longer take focus. Does nothing if `<body>`
 * was focused at mount, unless focus was last inside `container`.
 * @param {import('vue').Ref<Element>} [container] - an element a leave transition may keep
 * in the document
 */
export default function useReturnFocusOnUnmount(container) {
  let lastFocus = null;
  let containerEl = null;
  let heldFocus = false;

  function trackFocus(event) {
    heldFocus = Boolean(unref(container)?.contains(event.target));
  }

  function focusIsLost() {
    const active = document.activeElement;
    return active === document.body || Boolean(containerEl?.contains(active));
  }

  onBeforeMount(() => {
    lastFocus = document.activeElement;
    if (container) {
      document.addEventListener('focusin', trackFocus);
    }
  });

  onBeforeUnmount(() => {
    document.removeEventListener('focusin', trackFocus);
    containerEl = unref(container);
  });

  onUnmounted(() => {
    // Wait for events to finish propagating before changing the focus.
    // Otherwise the `lastFocus` item receives events such as 'enter'.
    // (setTimeout(fn, 0) will execute the next event cycle, as soon as the main thread stack
    // is empty, not immediately. See note in
    // https://developer.mozilla.org/en-US/docs/Learn/JavaScript/Asynchronous/Timeouts_and_intervals#settimeout)
    setTimeout(() => {
      if (!focusIsLost() || (lastFocus === document.body && !heldFocus)) {
        return;
      }
      lastFocus?.focus?.();
      if (focusIsLost()) {
        focusPageHeading();
      }
    });
  });
}
