import { get } from '@vueuse/core';
import router from 'kolibri/router';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import { LIBRARY_PAGE_NAMES } from '../constants';
import { setSeedingBaseLanguages } from '../composables/useLanguageFilter';

function libraryBaseLanguages(route) {
  const value = route.query.base_languages;
  return LIBRARY_PAGE_NAMES.includes(route.name) && typeof value === 'string' ? value : null;
}

// vue-router 3.6.5 runs afterEach hooks after the new hash is pushed, so this
// replace overwrites only the bare entry and Back still returns to `from`.
// A replace that completes inside the hooks loop leaves every later hook,
// including `useRoute()`'s mirror, with the bare `to`; so it waits for the loop.
export default function seedBaseLanguages(to, from) {
  if (!LIBRARY_PAGE_NAMES.includes(to.name) || typeof to.query.base_languages === 'string') {
    return;
  }
  const base_languages =
    libraryBaseLanguages(from) ?? get(useLanguagePreference().languagePreference);
  setSeedingBaseLanguages(base_languages);
  Promise.resolve()
    .then(() =>
      router.replace({
        name: to.name,
        params: to.params,
        query: { ...to.query, base_languages },
        hash: to.hash,
      }),
    )
    .catch(() => {})
    .then(() => {
      setSeedingBaseLanguages(null);
    });
}
