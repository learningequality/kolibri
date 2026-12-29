import router from 'kolibri/router';

export async function navigate(location) {
  await router.push(location).catch(() => {});
  await flushNavigation();
}

export function flushNavigation() {
  return new Promise(resolve => setTimeout(resolve, 0));
}

export async function back() {
  await new Promise(resolve => {
    window.addEventListener('popstate', resolve, { once: true });
    window.history.back();
  });
  await flushNavigation();
}
