import router from 'kolibri/router';

export async function navigate(location) {
  await router.push(location).catch(() => {});
  await flushNavigation();
}

export function flushNavigation() {
  return new Promise(resolve => setTimeout(resolve, 0));
}
