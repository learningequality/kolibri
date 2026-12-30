import { get } from '@vueuse/core';
import omit from 'lodash/omit';
import router from 'kolibri/router';
import useLanguagePreference from 'kolibri-common/composables/useLanguagePreference';
import { LIBRARY_PAGE_NAMES } from '../constants';
import {
  recordSeededBaseLanguages,
  setSeedingBaseLanguages,
  wasSeededBaseLanguages,
} from '../composables/useLanguageFilter';

function libraryBaseLanguages(route) {
  const value = route.query.base_languages;
  return LIBRARY_PAGE_NAMES.includes(route.name) && typeof value === 'string' ? value : null;
}

// Switching the interface language reloads the current URL, fragment included.
export function dropSeededBaseLanguages(to, from, next) {
  // Learn's bundle has its own copy of vue-router, so the core router's `from` is never
  // its START_LOCATION.
  const isPageLoad = from.matched.length === 0;
  const { languagePreference, isLanguagePreferenceChosen } = useLanguagePreference();
  const isOverridden =
    get(isLanguagePreferenceChosen) && to.query.base_languages !== get(languagePreference);
  if (!(isPageLoad || isOverridden) || !wasSeededBaseLanguages(to.query.base_languages)) {
    next();
    return;
  }
  const query = omit(to.query, 'base_languages');
  if (isOverridden) {
    query.base_languages = get(languagePreference);
  }
  next({ path: to.path, query, hash: to.hash, replace: true });
}

// vue-router 3.6.5 runs afterEach hooks after the new hash is pushed, so this
// replace overwrites only the bare entry and Back still returns to `from`.
// A replace that completes inside the hooks loop leaves every later hook,
// including `useRoute()`'s mirror, with the bare `to`; so it waits for the loop.
export default function seedBaseLanguages(to, from) {
  if (!LIBRARY_PAGE_NAMES.includes(to.name) || typeof to.query.base_languages === 'string') {
    return;
  }
  const { languagePreference, isLanguagePreferenceChosen } = useLanguagePreference();
  const carried = libraryBaseLanguages(from);
  const base_languages = carried ?? get(languagePreference);
  if (carried === null && !get(isLanguagePreferenceChosen)) {
    recordSeededBaseLanguages(base_languages);
  }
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
