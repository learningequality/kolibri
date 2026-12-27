// Chrome < 90 and Safari < 15 ignore addEventListener's `signal` option, and Chrome < 66 and
// Safari < 12.1 lack AbortController; browserslist-config-kolibri supports both.
function ignoreHeldEnter(button) {
  function preventRepeat(event) {
    if (event.key === 'Enter' && event.repeat) {
      event.preventDefault();
    }
  }
  function release(event) {
    if (event.type === 'blur' || event.key === 'Enter') {
      button.removeEventListener('keydown', preventRepeat);
      button.removeEventListener('keyup', release);
      button.removeEventListener('blur', release);
    }
  }
  button.addEventListener('keydown', preventRepeat);
  button.addEventListener('keyup', release);
  button.addEventListener('blur', release);
}

// Call from an Options-API watcher: Vue 2.7 runs those before the re-render that disables
// the used button, so `document.activeElement` is still that button.
export default function handOffQuestionNavigationFocus(vm) {
  const focused = document.activeElement;
  vm.$nextTick(() => {
    const buttons = [vm.$refs.previousButton?.$el, vm.$refs.nextButton?.$el];
    if (focused?.disabled && buttons.includes(focused)) {
      const receiver = buttons.find(button => !button.disabled);
      if (receiver) {
        receiver.focus();
        ignoreHeldEnter(receiver);
      }
    }
  });
}
