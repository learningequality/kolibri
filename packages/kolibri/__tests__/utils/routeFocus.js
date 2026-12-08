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

export function settle() {
  return new Promise(resolve => setTimeout(resolve));
}

export async function renderAt(
  vueRouter,
  path,
  root = { name: 'App', render: h => h('router-view') },
) {
  window.location.hash = `#${path}`;
  render(root, { router: vueRouter });
  await settle();
}
