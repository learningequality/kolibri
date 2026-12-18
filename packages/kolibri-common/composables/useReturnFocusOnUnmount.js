import { onBeforeMount, onUnmounted } from 'vue';
import { focusPageHeading } from 'kolibri/composables/usePageTitle';

/**
 * A composable that saves the currently focused element on mount and, on unmount,
 * if focus has dropped to `<body>`, returns focus to that element, or to the page
 * H1 when it can no longer take focus. Does nothing if `<body>` was focused at mount.
 */
export default function useReturnFocusOnUnmount() {
  let lastFocus = null;

  onBeforeMount(() => {
    lastFocus = document.activeElement;
  });

  onUnmounted(() => {
    setTimeout(() => {
      if (document.activeElement !== document.body || lastFocus === document.body) {
        return;
      }
      lastFocus?.focus?.();
      if (document.activeElement === document.body) {
        focusPageHeading();
      }
    });
  });
}
