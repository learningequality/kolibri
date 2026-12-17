import { ref } from 'vue';
import { get } from '@vueuse/core';
import Lockr from 'lockr';
import useUser from 'kolibri/composables/useUser';
import { currentLanguage, languageIdToCode } from 'kolibri/utils/i18n';

const STORAGE_PREFIX = 'languagePreference_';

const preferences = {};

/**
 * `languagePreference` is a `base_languages` value: comma-joined language codes,
 * or `''` for all languages.
 * @returns {{
 *   languagePreference: import('vue').Ref<string>,
 *   storeLanguagePreference: (value: string) => void,
 * }}
 */
export default function useLanguagePreference() {
  const { isUserLoggedIn, currentUserId } = useUser();
  const storageKey = STORAGE_PREFIX + get(currentUserId);
  const seed = languageIdToCode(currentLanguage);

  if (!preferences[storageKey]) {
    preferences[storageKey] = ref(seed);
  }
  const languagePreference = preferences[storageKey];

  if (get(isUserLoggedIn)) {
    const stored = Lockr.get(storageKey);
    languagePreference.value = typeof stored === 'string' ? stored : seed;
  }

  function storeLanguagePreference(value) {
    languagePreference.value = value;
    if (get(isUserLoggedIn)) {
      Lockr.set(storageKey, value);
    }
  }

  return {
    languagePreference,
    storeLanguagePreference,
  };
}
