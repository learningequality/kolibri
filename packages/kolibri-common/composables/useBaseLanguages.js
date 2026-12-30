import { computed } from 'vue';
import { get } from '@vueuse/core';
import uniq from 'lodash/uniq';
import pluginData from 'kolibri-plugin-data';
import { localeCompare } from 'kolibri/utils/i18n';

function autonym(code) {
  const label = pluginData.baseLanguageLabels.find(({ id }) => id === code);
  return label ? label.lang_name : code;
}

// le-utils gives some languages a three-letter code ('hau') where HTML needs the two-letter one.
function htmlLang(code) {
  try {
    return Intl.getCanonicalLocales(code)[0];
  } catch (e) {
    return undefined;
  }
}

/**
 * Names the languages of the library and of a `base_languages` value. The plugin that uses it
 * needs `baseLanguageLabels` in its plugin data.
 * @param {import('vue').Ref<{id: string, lang_name: string}[]>} libraryLanguages - As
 * the content API's `labels.base_languages`
 * @param {import('vue').Ref<string>} value - Comma-joined codes, or `''` for all languages
 * @returns {{
 *   languages: import('vue').ComputedRef<{id: string, lang_name: string, lang?: string}[]>,
 *   selectedLanguages: import('vue').ComputedRef<{id: string, lang_name: string, lang?: string}[]>,
 * }} `languages` holds the library's languages and any in `value` that it lacks, sorted by name.
 * `lang` is the value for an HTML `lang` attribute, missing when `id` is not a valid code.
 */
export default function useBaseLanguages(libraryLanguages, value) {
  const selectedCodes = computed(() => uniq(get(value).split(',').filter(Boolean)));

  const languages = computed(() => {
    const available = get(libraryLanguages);
    const unavailable = get(selectedCodes)
      .filter(code => !available.some(({ id }) => id === code))
      .map(code => ({ id: code, lang_name: autonym(code) }));
    return [...available, ...unavailable]
      .map(language => ({ ...language, lang: htmlLang(language.id) }))
      .sort((a, b) => localeCompare(a.lang_name, b.lang_name));
  });

  const selectedLanguages = computed(() =>
    get(languages).filter(({ id }) => get(selectedCodes).includes(id)),
  );

  return { languages, selectedLanguages };
}
