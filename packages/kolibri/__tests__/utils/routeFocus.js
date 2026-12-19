import { render } from '@testing-library/vue';
import usePageTitle from 'kolibri/composables/usePageTitle';
import ImmersivePage from 'kolibri/components/pages/ImmersivePage';

export function titledPage(title, content = () => []) {
  return {
    name: 'TestPage',
    setup() {
      usePageTitle(title);
    },
    render: h => h(ImmersivePage, content(h)),
  };
}

export async function renderAt(
  vueRouter,
  path,
  root = { name: 'App', render: h => h('router-view') },
) {
  window.location.hash = `#${path}`;
  render(root, { router: vueRouter });
  await global.flushPromises();
}

export function disableWhileFocused(control) {
  control.focus();
  // Chromium moves focus off a disabled control at its next rendering update. jsdom neither does
  // that nor blurs a disabled control, so the same end state is reached in the other order.
  control.blur();
  control.disabled = true;
}
